-- Phase 2-6: real static analysis results, retries, supersession, findings, feedback and audit.
-- Phase 1 STUB rows stay valid history; new runs use execution_mode STATIC.

ALTER TABLE analysis_runs DROP CONSTRAINT analysis_runs_execution_mode_check;
ALTER TABLE analysis_runs ADD CONSTRAINT analysis_runs_execution_mode_check
    CHECK (execution_mode IN ('STUB', 'STATIC'));
ALTER TABLE analysis_runs DROP CONSTRAINT analysis_runs_check;
ALTER TABLE analysis_runs ADD CONSTRAINT analysis_runs_risk_pair_check
    CHECK ((risk_score IS NULL) = (risk_level IS NULL));
ALTER TABLE analysis_runs ADD CONSTRAINT analysis_runs_risk_level_check
    CHECK (risk_level IS NULL OR risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL'));
ALTER TABLE analysis_runs ADD CONSTRAINT analysis_runs_stub_unscored_check
    CHECK (execution_mode <> 'STUB' OR risk_score IS NULL);
ALTER TABLE analysis_runs
    ADD COLUMN attempt INTEGER NOT NULL DEFAULT 1 CHECK (attempt BETWEEN 1 AND 100),
    ADD COLUMN current_event_id UUID,
    ADD COLUMN analysis_version VARCHAR(60),
    ADD COLUMN risk_complete BOOLEAN,
    ADD COLUMN risk_components JSONB,
    ADD COLUMN risk_missing JSONB,
    ADD COLUMN summary JSONB,
    ADD COLUMN warnings JSONB,
    ADD COLUMN updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_event_type_check;
ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_event_type_check
    CHECK (event_type IN ('AnalysisRequestedV1', 'AnalysisRequestedV2', 'CheckRunRequestedV1'));
-- Retries create a new event per attempt; at most one unpublished event per run and type.
ALTER TABLE outbox_events DROP CONSTRAINT outbox_events_aggregate_id_event_type_key;
CREATE UNIQUE INDEX outbox_one_pending_per_aggregate ON outbox_events(aggregate_id, event_type)
    WHERE published_at IS NULL;
ALTER TABLE outbox_events ADD COLUMN last_error VARCHAR(100);

ALTER TABLE pull_requests ADD COLUMN latest_run_id UUID REFERENCES analysis_runs(id);

CREATE TABLE users (
    id UUID PRIMARY KEY,
    github_user_id BIGINT UNIQUE CHECK (github_user_id > 0),
    login VARCHAR(100) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- The single development principal used by bearer-token access (see ADR 0002 / 0005).
INSERT INTO users(id, login) VALUES ('00000000-0000-4000-8000-00000000d001', 'local-dev');

CREATE TABLE code_changes (
    id UUID PRIMARY KEY,
    analysis_run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    file_path VARCHAR(1000) NOT NULL,
    change_type VARCHAR(10) NOT NULL CHECK (change_type IN ('ADD', 'MODIFY', 'DELETE', 'RENAME')),
    symbol_key VARCHAR(2000),
    symbol_type VARCHAR(20) CHECK (symbol_type IN ('CLASS', 'METHOD', 'CONSTRUCTOR')),
    old_signature VARCHAR(4000),
    new_signature VARCHAR(4000),
    start_line INTEGER CHECK (start_line > 0),
    end_line INTEGER CHECK (end_line > 0),
    resolution_status VARCHAR(20) NOT NULL CHECK (resolution_status IN ('RESOLVED', 'UNRESOLVED', 'UNPARSED'))
);
CREATE INDEX code_changes_run_file ON code_changes(analysis_run_id, file_path);

CREATE TABLE graph_nodes (
    id UUID PRIMARY KEY,
    analysis_run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    symbol_key VARCHAR(2000) NOT NULL,
    node_type VARCHAR(20) NOT NULL CHECK (node_type IN ('METHOD', 'CLASS', 'ENTRYPOINT', 'TEST')),
    file_path VARCHAR(1000) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (analysis_run_id, symbol_key),
    UNIQUE (analysis_run_id, id)
);

-- Composite foreign keys guarantee both endpoints belong to the edge's run.
CREATE TABLE graph_edges (
    id UUID PRIMARY KEY,
    analysis_run_id UUID NOT NULL,
    source_node_id UUID NOT NULL,
    target_node_id UUID NOT NULL,
    edge_type VARCHAR(20) NOT NULL CHECK (edge_type IN ('CALLS', 'CONTAINS', 'TESTS', 'DEPENDS_ON')),
    resolution_status VARCHAR(20) NOT NULL CHECK (resolution_status IN ('RESOLVED', 'POSSIBLE')),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    FOREIGN KEY (analysis_run_id, source_node_id) REFERENCES graph_nodes(analysis_run_id, id) ON DELETE CASCADE,
    FOREIGN KEY (analysis_run_id, target_node_id) REFERENCES graph_nodes(analysis_run_id, id) ON DELETE CASCADE,
    CHECK (source_node_id <> target_node_id)
);
CREATE INDEX graph_edges_run_source ON graph_edges(analysis_run_id, source_node_id);
CREATE INDEX graph_edges_run_target ON graph_edges(analysis_run_id, target_node_id);

CREATE TABLE findings (
    id UUID PRIMARY KEY,
    analysis_run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    rule_id VARCHAR(60),
    title VARCHAR(300) NOT NULL,
    description VARCHAR(4000) NOT NULL,
    severity VARCHAR(10) NOT NULL CHECK (severity IN ('INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    confidence_label VARCHAR(10) NOT NULL CHECK (confidence_label IN ('LOW', 'MEDIUM', 'HIGH')),
    verification_status VARCHAR(20) NOT NULL
        CHECK (verification_status IN ('HYPOTHESIS', 'STATIC_SUPPORTED', 'TEST_SUPPORTED', 'DISPROVED', 'UNKNOWN')),
    file_path VARCHAR(1000),
    line_start INTEGER CHECK (line_start > 0),
    line_end INTEGER CHECK (line_end > 0),
    source VARCHAR(10) NOT NULL CHECK (source IN ('RULE', 'LLM', 'COMBINED')),
    ordinal INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- An LLM can never claim verification on its own.
    CHECK (source <> 'LLM' OR verification_status IN ('HYPOTHESIS', 'UNKNOWN'))
);
CREATE INDEX findings_run_severity ON findings(analysis_run_id, severity);

CREATE TABLE evidence (
    id UUID PRIMARY KEY,
    finding_id UUID NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
    evidence_type VARCHAR(20) NOT NULL
        CHECK (evidence_type IN ('DIFF', 'GRAPH_PATH', 'STATIC_RULE', 'TEST_RESULT', 'LLM_RATIONALE')),
    source_ref VARCHAR(2000) NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX evidence_finding ON evidence(finding_id);

CREATE TABLE test_executions (
    id UUID PRIMARY KEY,
    analysis_run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    test_identifier VARCHAR(2000) NOT NULL,
    status VARCHAR(10) NOT NULL CHECK (status IN ('PASS', 'FAIL', 'ERROR', 'TIMEOUT', 'SKIPPED')),
    reason VARCHAR(300),
    selected_because JSONB NOT NULL DEFAULT '[]'::jsonb,
    duration_ms INTEGER CHECK (duration_ms >= 0),
    exit_code INTEGER,
    log_excerpt_sanitized VARCHAR(4000),
    runner_image_digest VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Executed results must name the runner image; skipped ones carry no runtime data.
    CHECK (status = 'SKIPPED' OR runner_image_digest IS NOT NULL),
    UNIQUE (analysis_run_id, test_identifier)
);

CREATE TABLE finding_feedback (
    id UUID PRIMARY KEY,
    finding_id UUID NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id),
    decision VARCHAR(20) NOT NULL CHECK (decision IN ('TRUE_POSITIVE', 'FALSE_POSITIVE', 'NEEDS_REVIEW')),
    comment VARCHAR(1000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX finding_feedback_finding ON finding_feedback(finding_id, created_at DESC);

CREATE TABLE llm_invocations (
    id UUID PRIMARY KEY,
    analysis_run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    provider VARCHAR(40) NOT NULL,
    model_id VARCHAR(100) NOT NULL,
    prompt_version VARCHAR(40) NOT NULL,
    input_tokens INTEGER CHECK (input_tokens >= 0),
    output_tokens INTEGER CHECK (output_tokens >= 0),
    latency_ms INTEGER NOT NULL CHECK (latency_ms >= 0),
    status VARCHAR(20) NOT NULL CHECK (status IN ('SUCCEEDED', 'FAILED', 'REJECTED_OUTPUT', 'SKIPPED')),
    estimated_cost_usd NUMERIC(12, 6) CHECK (estimated_cost_usd >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Audit trail of run state transitions (who/what moved a run and why).
CREATE TABLE run_transitions (
    id UUID PRIMARY KEY,
    analysis_run_id UUID NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    from_status VARCHAR(20),
    to_status VARCHAR(20) NOT NULL,
    actor VARCHAR(40) NOT NULL,
    reason VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX run_transitions_run ON run_transitions(analysis_run_id, created_at);

-- Phase 1 STUB work has no consumer any more: retire it explicitly instead of dead-lettering silently.
UPDATE outbox_events SET published_at = now(), last_error = 'RETIRED_V1'
    WHERE event_type = 'AnalysisRequestedV1' AND published_at IS NULL;
UPDATE analysis_runs SET status = 'FAILED', error_code = 'STUB_RETIRED', completed_at = now()
    WHERE execution_mode = 'STUB' AND status IN ('QUEUED', 'RUNNING');
