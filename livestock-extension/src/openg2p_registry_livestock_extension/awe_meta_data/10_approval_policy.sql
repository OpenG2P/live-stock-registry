-- Animal and Veterinarian approval policies, seeded into the shared AWE database
-- (db-seed, when global.aweEnabled). Bound to the registers by
-- meta_data/awe-integration/g2p_registry_awe_policy_configurations.sql.
-- Untargeted DO NOTHING: approval_policy also carries uq_policy_key_version, and
-- the AWE database is shared, so another release of this registry may already
-- hold these keys.
INSERT INTO "public"."approval_policy" (
    "id",
    "policy_key",
    "version",
    "name",
    "description",
    "status",
    "artifact_type",
    "created_by",
    "forbid_self_approval",
    "forbid_repeat_approvers",
    "created_at",
    "updated_at"
) VALUES
    ('15d00000-0000-4000-8000-0000000d0041', 'registry.change_request.animal', 1, 'Policy for Animal Change Request', NULL, 'active', 'registry.change_request', 'seed', 'FALSE', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0042', 'registry.intake_form.animal', 1, 'Policy for Animal Intake Form', NULL, 'active', 'registry.intake_form', 'seed', 'FALSE', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0043', 'registry.change_request.veterinarian', 1, 'Policy for Veterinarian Change Request', NULL, 'active', 'registry.change_request', 'seed', 'FALSE', 'FALSE', NOW(), NOW()),
    ('15d00000-0000-4000-8000-0000000d0044', 'registry.intake_form.veterinarian', 1, 'Policy for Veterinarian Intake Form', NULL, 'active', 'registry.intake_form', 'seed', 'FALSE', 'FALSE', NOW(), NOW())
ON CONFLICT DO NOTHING;
