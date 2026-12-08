CREATE TABLE github_installations (
    id UUID PRIMARY KEY,
    github_installation_id BIGINT NOT NULL UNIQUE CHECK (github_installation_id > 0),
    account_login VARCHAR(100) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE repositories (
    id UUID PRIMARY KEY,
    github_repo_id BIGINT NOT NULL UNIQUE CHECK (github_repo_id > 0),
    installation_id UUID NOT NULL REFERENCES github_installations(id),
    full_name VARCHAR(201) NOT NULL,
    default_branch VARCHAR(255) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE pull_requests (
    id UUID PRIMARY KEY,
    repository_id UUID NOT NULL REFERENCES repositories(id),
    pr_number INTEGER NOT NULL CHECK (pr_number > 0),
    title VARCHAR(512) NOT NULL,
    state VARCHAR(20) NOT NULL CHECK (state IN ('open', 'closed')),
    latest_head_sha VARCHAR(40) NOT NULL CHECK (latest_head_sha ~ '^[0-9a-f]{40}$'),
    latest_base_sha VARCHAR(40) NOT NULL CHECK (latest_base_sha ~ '^[0-9a-f]{40}$'),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (repository_id, pr_number)
);
CREATE TABLE webhook_deliveries (
    id UUID PRIMARY KEY,
    github_delivery_id UUID NOT NULL UNIQUE,
    event_type VARCHAR(40) NOT NULL,
    action VARCHAR(40) NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    processing_status VARCHAR(20) NOT NULL CHECK (processing_status = 'ACCEPTED'),
    error_code VARCHAR(100)
);
CREATE TABLE analysis_runs (
    id UUID PRIMARY KEY,
    pull_request_id UUID NOT NULL REFERENCES pull_requests(id),
    base_sha VARCHAR(40) NOT NULL CHECK (base_sha ~ '^[0-9a-f]{40}$'),
    head_sha VARCHAR(40) NOT NULL CHECK (head_sha ~ '^[0-9a-f]{40}$'),
    analyzer_config_hash VARCHAR(64) NOT NULL CHECK (analyzer_config_hash ~ '^[0-9a-f]{64}$'),
    status VARCHAR(20) NOT NULL CHECK (status IN ('QUEUED','RUNNING','COMPLETED','PARTIAL','FAILED','SUPERSEDED')),
    execution_mode VARCHAR(10) NOT NULL CHECK (execution_mode = 'STUB'),
    risk_score SMALLINT CHECK (risk_score BETWEEN 0 AND 100),
    risk_level VARCHAR(20),
    scoring_version VARCHAR(40) NOT NULL,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    error_code VARCHAR(100),
    error_message_sanitized VARCHAR(512),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (risk_score IS NULL AND risk_level IS NULL),
    UNIQUE (pull_request_id, base_sha, head_sha, analyzer_config_hash)
);
CREATE INDEX analysis_runs_pr_created ON analysis_runs(pull_request_id, created_at DESC);
CREATE TABLE outbox_events (
    id UUID PRIMARY KEY,
    aggregate_type VARCHAR(40) NOT NULL CHECK (aggregate_type = 'ANALYSIS_RUN'),
    aggregate_id UUID NOT NULL REFERENCES analysis_runs(id),
    event_type VARCHAR(60) NOT NULL CHECK (event_type = 'AnalysisRequestedV1'),
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (aggregate_id, event_type)
);
CREATE INDEX outbox_unpublished ON outbox_events(next_attempt_at, created_at) WHERE published_at IS NULL;
