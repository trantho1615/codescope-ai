-- ADR 0009: executed tests record the base-commit result of a test that failed on the head commit.
-- Additive and nullable, so the previous release keeps working against this schema (expand/contract).
ALTER TABLE test_executions ADD COLUMN baseline_status VARCHAR(12)
    CHECK (baseline_status IN ('PASS', 'FAIL', 'ERROR', 'TIMEOUT', 'SKIPPED', 'NOT_PRESENT'));
