BEGIN;
SELECT pg_advisory_xact_lock(610018);
DROP INDEX IF EXISTS documents_one_active_type;
CREATE INDEX IF NOT EXISTS documents_active_type
    ON documents(case_id,document_type) WHERE superseded_at IS NULL;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS type_confirmed boolean NOT NULL DEFAULT false;
INSERT INTO schema_versions(version) VALUES (6) ON CONFLICT DO NOTHING;
COMMIT;
