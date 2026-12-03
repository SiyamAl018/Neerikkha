BEGIN;
CREATE TABLE daily_usage_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    usage_day date NOT NULL,
    case_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('case','document'))
);
CREATE INDEX daily_usage_user_day ON daily_usage_events(user_id, usage_day);
-- Keep usage independent of case/document deletion. Include today's existing activity.
INSERT INTO daily_usage_events(user_id,usage_day,case_id,kind)
SELECT owner_id,(created_at AT TIME ZONE 'Asia/Dhaka')::date,id,'case' FROM cases
WHERE (created_at AT TIME ZONE 'Asia/Dhaka')::date = (now() AT TIME ZONE 'Asia/Dhaka')::date;
INSERT INTO daily_usage_events(user_id,usage_day,case_id,kind)
SELECT actor_id,(created_at AT TIME ZONE 'Asia/Dhaka')::date,target_id,'document'
FROM audit_logs WHERE action='document_uploaded' AND actor_id IS NOT NULL
AND target_id IS NOT NULL
AND (created_at AT TIME ZONE 'Asia/Dhaka')::date = (now() AT TIME ZONE 'Asia/Dhaka')::date;
INSERT INTO schema_versions(version) VALUES (7);
COMMIT;
