-- DCI search renders an Animal record with animal_to_dci.json.j2, and a LivestockEvent
-- activity with livestock_event_to_dci.json.j2. An animal's current state (record type
-- ...:Animal on LivestockEvent) is shaped by activity-config/templates/livestock_dci_state.json.j2.
-- The Veterinarian register has no DCI output: it is not shared.
INSERT INTO "public"."outgoing_templates" ("template_id","data_model_id","register_id","template_document_id","created_at","updated_at") VALUES
('15d00000-0000-4000-8000-0000000d03e1','15d00000-0000-4000-8000-0000000d03d1','15d00000-0000-4000-8000-0000000d0001','15d00000-0000-4000-8000-0000000d03a2','2026-11-26 00:00:00',NULL),
('15d00000-0000-4000-8000-0000000d03e2','15d00000-0000-4000-8000-0000000d03d1','15d00000-0000-4000-8000-0000000d0010','15d00000-0000-4000-8000-0000000d03a3','2026-11-26 00:00:00',NULL)
ON CONFLICT DO NOTHING;
