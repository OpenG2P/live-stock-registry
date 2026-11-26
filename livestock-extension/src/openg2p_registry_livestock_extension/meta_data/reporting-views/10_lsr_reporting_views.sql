-- Livestock Registry reporting views, for Superset / G2P Insights and SQL users.
--
-- Plain views, always up to date: they read the Animal and Veterinarian
-- registers and the LivestockEvent activity register (its per-animal projection,
-- each animal's current state, is kept current by the platform in the same
-- transaction as every event).
--
-- Geography is generic: where an animal is kept is a Master Data unit at any
-- level, stored with its ancestry (geo_code_hierarchy_json, top level first).
-- Levels are exposed by position, area_level_1 being the top (the country), each
-- with its code, name and the level's name (e.g. region, zone, woreda), so the
-- views work for any country's geography.
--
-- An animal counts as alive unless a death is recorded; it stays with the owner
-- the Animal register holds (a sale changes the owner through a change request).
--
-- Re-run on every install/upgrade by db-seed (CREATE OR REPLACE). Hand-written,
-- not generated. Add new columns at the end: CREATE OR REPLACE VIEW only allows that.

-- One row per animal, with its current state.
CREATE OR REPLACE VIEW lsr_rpt_animal AS
SELECT
    a.internal_record_id,
    a.functional_record_id                                                    AS animal_id,
    a.record_name                                                             AS animal_name,
    a.record_status,
    a.ear_tag_number,
    a.species,
    a.breed,
    a.sex,
    a.date_of_birth,
    (date_part('year', age(a.date_of_birth)) * 12 + date_part('month', age(a.date_of_birth)))::int
                                                                              AS age_months,
    a.dam_id,
    a.acquisition,
    a.acquired_on,
    a.owner_farmer_id,
    a.geo_lowest_level_value_id                                               AS area_code,
    a.geo_code_hierarchy_json -> 'hierarchy' -> -1 ->> 'level_value_mnemonic' AS area_name,
    a.geo_code_hierarchy_json -> 'hierarchy' -> -1 ->> 'level_mnemonic'       AS area_level,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 0 ->> 'level_value_id'        AS area_level_1_code,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 0 ->> 'level_value_mnemonic'  AS area_level_1_name,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 1 ->> 'level_value_id'        AS area_level_2_code,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 1 ->> 'level_value_mnemonic'  AS area_level_2_name,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 1 ->> 'level_mnemonic'        AS area_level_2_type,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 2 ->> 'level_value_id'        AS area_level_3_code,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 2 ->> 'level_value_mnemonic'  AS area_level_3_name,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 2 ->> 'level_mnemonic'        AS area_level_3_type,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 3 ->> 'level_value_id'        AS area_level_4_code,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 3 ->> 'level_value_mnemonic'  AS area_level_4_name,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 3 ->> 'level_mnemonic'        AS area_level_4_type,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 4 ->> 'level_value_id'        AS area_level_5_code,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 4 ->> 'level_value_mnemonic'  AS area_level_5_name,
    a.geo_code_hierarchy_json -> 'hierarchy' -> 4 ->> 'level_mnemonic'        AS area_level_5_type,
    coalesce(s.animal_status, 'ACTIVE')                                       AS animal_status,
    coalesce(s.animal_status, 'ACTIVE') <> 'DIED'                             AS is_alive,
    coalesce(s.vaccination_count, 0)                                          AS vaccination_count,
    s.last_vaccine,
    s.last_vaccinated_on,
    coalesce(s.last_vaccinated_on >= current_date - 365, FALSE)               AS vaccinated_last_12_months,
    s.next_vaccination_due,
    coalesce(s.next_vaccination_due < current_date AND coalesce(s.animal_status, 'ACTIVE') <> 'DIED', FALSE)
                                                                              AS vaccination_overdue,
    coalesce(s.treatment_count, 0)                                            AS treatment_count,
    s.last_treatment,
    s.last_treated_on,
    s.withdrawal_until,
    coalesce(s.sale_count, 0)                                                 AS sale_count,
    s.last_sold_on,
    s.died_on,
    s.death_cause
FROM g2p_register_animals a
LEFT JOIN g2p_activity_projection_livestock_event s ON s.animal_id = a.functional_record_id;

-- Animals per area, species and sex: alive, female, vaccinated in the last 12
-- months, overdue for vaccination, sold and died.
CREATE OR REPLACE VIEW lsr_rpt_animals_by_area AS
SELECT
    area_code, area_name, area_level,
    area_level_2_code, area_level_2_name,
    species, sex,
    count(*) FILTER (WHERE is_alive)                                   AS animals,
    count(*) FILTER (WHERE is_alive AND sex = 'LSEX_FEMALE')           AS female_animals,
    count(*) FILTER (WHERE is_alive AND vaccinated_last_12_months)     AS vaccinated_animals,
    count(*) FILTER (WHERE vaccination_overdue)                        AS overdue_animals,
    count(DISTINCT owner_farmer_id) FILTER (WHERE is_alive)            AS owners,
    count(*) FILTER (WHERE sale_count > 0)                             AS sold_animals,
    count(*) FILTER (WHERE NOT is_alive)                               AS died_animals
FROM lsr_rpt_animal
WHERE record_status = 'ACTIVE'
GROUP BY area_code, area_name, area_level, area_level_2_code, area_level_2_name, species, sex;

-- One row per current event (birth, vaccination, treatment, sale, death), with
-- the animal and its area, and the vet who gave a vaccination or treatment.
CREATE OR REPLACE VIEW lsr_rpt_event AS
SELECT
    e.activity_id,
    e.activity_type,
    e.occurred_at::date                                       AS occurred_on,
    e.animal_id,
    a.species,
    a.sex,
    e.farmer_id,
    a.area_code,
    a.area_name,
    a.area_level_2_code,
    a.area_level_2_name,
    e.vaccine,
    e.payload ->> 'batch'                                     AS batch,
    (e.payload ->> 'dose_number')::int                        AS dose_number,
    e.treatment,
    e.condition,
    e.payload ->> 'medicine'                                  AS medicine,
    e.buyer_type,
    e.price,
    e.cause,
    coalesce(e.vet_id, e.vet_external_id)                     AS vet,
    v.record_name                                             AS vet_name,
    v.cadre                                                   AS vet_cadre,
    e.channel,
    e.verification_status,
    to_char(e.occurred_at, 'YYYY-MM')                         AS occurred_month
FROM g2p_activity_livestock_event e
LEFT JOIN lsr_rpt_animal a ON a.animal_id = e.animal_id
LEFT JOIN g2p_register_veterinarians v ON v.functional_record_id = e.vet_id
WHERE e.status = 'ACTIVE';

-- Vaccination coverage in the last 12 months, per area, species and vaccine:
-- living animals of the species, and those of them vaccinated with it.
CREATE OR REPLACE VIEW lsr_rpt_vaccination_coverage AS
WITH herd AS (
    SELECT area_code, area_name, area_level_2_code, area_level_2_name, species, count(*) AS animals
    FROM lsr_rpt_animal
    WHERE record_status = 'ACTIVE' AND is_alive
    GROUP BY area_code, area_name, area_level_2_code, area_level_2_name, species
),
vaccinated AS (
    SELECT a.area_code, a.species, e.vaccine, count(DISTINCT e.animal_id) AS vaccinated_animals,
           count(*) AS doses
    FROM g2p_activity_livestock_event e
    JOIN lsr_rpt_animal a ON a.animal_id = e.animal_id
    WHERE e.status = 'ACTIVE' AND e.activity_type = 'VACCINATED'
      AND e.verification_status <> 'REJECTED' AND e.occurred_at >= current_date - 365
      AND a.record_status = 'ACTIVE' AND a.is_alive
    GROUP BY a.area_code, a.species, e.vaccine
)
SELECT
    h.area_code, h.area_name, h.area_level_2_code, h.area_level_2_name, h.species, v.vaccine,
    h.animals,
    coalesce(v.vaccinated_animals, 0)                                         AS vaccinated_animals,
    coalesce(v.doses, 0)                                                      AS doses,
    round(100.0 * coalesce(v.vaccinated_animals, 0) / nullif(h.animals, 0), 1) AS coverage_percent
FROM herd h
LEFT JOIN vaccinated v ON v.area_code IS NOT DISTINCT FROM h.area_code AND v.species = h.species;
