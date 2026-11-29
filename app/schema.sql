CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS logs (
    id          BIGSERIAL PRIMARY KEY,
    ts          TIMESTAMPTZ NOT NULL,
    level       TEXT        NOT NULL CHECK (level IN ('DEBUG','INFO','WARNING','ERROR','CRITICAL')),
    level_rank  SMALLINT    NOT NULL,
    source      TEXT        NOT NULL,
    message     TEXT        NOT NULL,
    attributes  JSONB       NOT NULL DEFAULT '{}'::jsonb,
    raw         TEXT,
    fingerprint CHAR(64)    NOT NULL UNIQUE,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS logs_ts_idx      ON logs (ts DESC);
CREATE INDEX IF NOT EXISTS logs_source_idx  ON logs (source, ts DESC);
CREATE INDEX IF NOT EXISTS logs_level_idx   ON logs (level_rank, ts DESC);
CREATE INDEX IF NOT EXISTS logs_message_trgm ON logs USING gin (message gin_trgm_ops);
