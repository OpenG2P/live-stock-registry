-- The DCI templates (templates/, uploaded to the object store's templates bucket by db-seed).
INSERT INTO "public"."g2p_registry_documents" ("document_id","document_store_id","bucket","source_filename","created_by","created_at") VALUES
('15d00000-0000-4000-8000-0000000d03a1','dci_commons_response.json.j2','templates','dci_commons_response.json.j2','seeder','2026-11-26 00:00:00'),
('15d00000-0000-4000-8000-0000000d03a2','animal_to_dci.json.j2','templates','animal_to_dci.json.j2','seeder','2026-11-26 00:00:00'),
('15d00000-0000-4000-8000-0000000d03a3','livestock_event_to_dci.json.j2','templates','livestock_event_to_dci.json.j2','seeder','2026-11-26 00:00:00')
ON CONFLICT DO NOTHING;
