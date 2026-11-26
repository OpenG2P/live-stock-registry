-- Sample data: approvers are the platform chart's demo staff users
-- (alex.carter, nina.patel), which db-seed creates with Load Sample Data, the
-- only time it applies these policies.
INSERT INTO "public"."approver_rule" (
    "id",
    "stage_id",
    "rule_type",
    "rule_value",
    "kind",
    "required",
    "created_at",
    "updated_at"
)
SELECT v."id", v."stage_id", v."rule_type", v."rule_value"::json, v."kind",
       v."required"::boolean, v."created_at"::timestamptz, v."updated_at"::timestamptz
FROM (VALUES
    ('15d00000-0000-4000-8000-0000000d0061', '15d00000-0000-4000-8000-0000000d0051', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0062', '15d00000-0000-4000-8000-0000000d0052', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0063', '15d00000-0000-4000-8000-0000000d0053', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0064', '15d00000-0000-4000-8000-0000000d0054', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0065', '15d00000-0000-4000-8000-0000000d0055', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0066', '15d00000-0000-4000-8000-0000000d0056', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0067', '15d00000-0000-4000-8000-0000000d0057', 'user', '{"user_id": "alex.carter"}', 'approver', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0068', '15d00000-0000-4000-8000-0000000d0058', 'user', '{"user_id": "nina.patel"}', 'approver', 'FALSE', NOW(), NOW())
) AS v("id","stage_id","rule_type","rule_value","kind","required","created_at","updated_at")
WHERE EXISTS (SELECT 1 FROM "public"."approval_stage" s WHERE s.id = v."stage_id")
ON CONFLICT DO NOTHING;
