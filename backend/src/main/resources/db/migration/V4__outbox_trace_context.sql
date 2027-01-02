-- ADR 0011: the trace that caused an event, so the relay can continue it after the transaction (W3C traceparent).
-- Additive and nullable, so the previous release keeps working against this schema (expand/contract).
ALTER TABLE outbox_events ADD COLUMN traceparent VARCHAR(55);
