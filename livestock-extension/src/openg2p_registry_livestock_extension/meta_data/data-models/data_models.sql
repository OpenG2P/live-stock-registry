-- The DCI data model: the response envelope every DCI answer is rendered with.
INSERT INTO "public"."data_models" ("data_model_id","data_model_mnemonic","pattern_for_data_model","response_template_document_id","is_active") VALUES
('15d00000-0000-4000-8000-0000000d03d1','DCI','*','15d00000-0000-4000-8000-0000000d03a1','TRUE')
ON CONFLICT DO NOTHING;
