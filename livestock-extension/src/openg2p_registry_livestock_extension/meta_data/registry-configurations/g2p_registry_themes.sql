-- The factory theme (read-only in Configuration → Registry), kept as shipped.
INSERT INTO "public"."registry_themes" ("theme_id","theme_mnemonic","is_factory_shipped") VALUES
('68721343-ea47-4675-94da-0437d688e9fe','OpenG2P-Theme','TRUE')
ON CONFLICT ("theme_id") DO UPDATE SET "theme_mnemonic" = EXCLUDED."theme_mnemonic", "is_factory_shipped" = EXCLUDED."is_factory_shipped";

-- This registry's own theme. Inserted only when missing, so an administrator's
-- edits to it in Configuration → Registry survive upgrades.
INSERT INTO "public"."registry_themes" ("theme_id","theme_mnemonic","is_factory_shipped") VALUES
('6f1c2b7e-3a4d-4e8f-9b51-1d7c0a2e9f44','Livestock Registry Theme','FALSE')
ON CONFLICT ("theme_id") DO NOTHING;
