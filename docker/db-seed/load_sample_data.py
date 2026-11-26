#!/usr/bin/env python3
"""Load the Livestock Registry's sample vets and animals (db-seed, LOAD_SAMPLE_DATA=true).

Vets: the country pack's ``packs/<country>/samples/veterinarians.json`` in
openg2p-data (the db-seed image carries openg2p-data at /openg2p-data). The
pack is the one whose sample vets' areas Master Data knows: the country Master
Data was installed with. Master Data does not load this file.

Animals: derived from Master Data's sample people (read through its API), by
the convention the Farmer and Crop Sown Registries share: sample person
``ETH-IND-0007`` is farmer ``FR-0007``, with the person's national ID. Every
adult gets one to three animals, kept in the person's area, with fixed Animal
IDs: ``9``, the person's number in seven digits and a two-digit sequence
(``9000000701``), the shape of the generator's ten-digit IDs. A person's last
animal, when they have more than one, is a young one born in the herd, its
mother the first.

Each becomes an approved record, inserted straight into its register table as
if it had been registered and approved — the way the other registries load
their samples. Idempotent: ON CONFLICT DO NOTHING on the record ids, which are
derived from the Vet and Animal IDs.

geo_code_hierarchy_json is the area's ancestry read from Master Data through its
API (the platform's /seed/mds_client.py and the MDS_* env the chart passes), in
the shape registry-core's G2PGeoHierarchyService produces.

There is no fallback. Without Master Data, with no pack for the country it holds,
with no sample people, or with a record on an area it does not know, the loader
stops with the reason: sample data that is not the country's is worse than none.

Sample events are not loaded here: they go through the activity APIs (the
platform's sample task), not straight into tables.
"""

import json
import os
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

import psycopg2
from psycopg2.extras import Json

SEEDER = "seeder"
CREATED_AT = "2026-11-26 00:00:00"
NAMESPACE = uuid.UUID("15d00000-0000-4000-8000-0000000d5eed")
DATA_DIR = Path(os.environ.get("OPENG2P_DATA_DIR", "/openg2p-data"))

# By (person number + animal sequence): the species of a sample animal.
SPECIES = ["LSTK_CATTLE", "LSTK_GOAT", "LSTK_SHEEP", "LSTK_CATTLE", "LSTK_CHICKEN", "LSTK_DONKEY"]
COLOURS = ["Brown", "Black and white", "Red", "Grey", "White", "Fawn"]
SPECIES_TAG = {"LSTK_CATTLE": "Cattle", "LSTK_GOAT": "Goat", "LSTK_SHEEP": "Sheep", "LSTK_CHICKEN": "Chicken",
               "LSTK_DONKEY": "Donkey", "LSTK_CAMEL": "Camel", "LSTK_HORSE": "Horse", "LSTK_MULE": "Mule"}
FIRST_BIRTH = date(2017, 2, 1)
YOUNG_BIRTH = date(2025, 10, 1)


def log(message: str) -> None:
    print(f"[load-sample-data] {message}", flush=True)


class SampleDataError(Exception):
    """The samples cannot be loaded as the country's: db-seed stops with the reason."""


def env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        print(f"[load-sample-data] Missing env var: {name}", file=sys.stderr)
        sys.exit(1)
    return value


def master_data():
    """The platform's Master Data API client."""
    try:
        from mds_client import MdsClient  # /seed/mds_client.py, from the RP db-seed base image
    except ImportError:
        raise SampleDataError("mds_client.py is not in this image (it ships in the registry-platform "
                              "db-seed image)") from None
    client = MdsClient.from_env()
    if client is None:
        raise SampleDataError("MDS_API_URL is not set: the samples are chosen and placed by Master Data's "
                              "geography and sample people, so Master Data is needed")
    return client


def hierarchy(client, unit_id: str):
    """The unit's ancestry, top level first, or None when Master Data does not know it."""
    if not unit_id:
        return None
    from mds_client import MdsError

    try:
        return client.geo_hierarchy_json(unit_id)
    except MdsError as exc:
        raise SampleDataError(f"area {unit_id} could not be read from Master Data ({exc})") from None


def sample_files() -> list[Path]:
    return sorted(DATA_DIR.glob("packs/*/samples/veterinarians.json"))


def choose_vets(client) -> tuple[Path, list[dict]]:
    """The pack whose sample vets serve areas Master Data knows: the country it was installed with."""
    files = sample_files()
    for path in files:
        vets = json.loads(path.read_text())
        if vets and hierarchy(client, vets[0].get("geo_pcode")):
            return path, vets
    found = ", ".join(str(p.relative_to(DATA_DIR)) for p in files) or "none"
    raise SampleDataError(
        f"no sample vets for the country Master Data holds (sample vets in this image: {found}). "
        "Add packs/<country>/samples/veterinarians.json to openg2p-data, or turn Load Sample Data off")


def person_number(individual_id: str) -> int:
    """ETH-IND-0007 -> 7 (the Farmer Registry's rule: the person is farmer FR-0007)."""
    digits = "".join(ch for ch in str(individual_id).rsplit("-", 1)[-1] if ch.isdigit())
    if not digits:
        raise SampleDataError(f"sample person {individual_id!r} has no number")
    return int(digits)


def sample_animals(people: list[dict]) -> list[dict]:
    """The sample animals of Master Data's adult sample people (see the module docstring)."""
    animals = []
    for person in sorted(people, key=lambda p: p["individual_id"]):
        if (person.get("age") or 0) < 18 or not person.get("geo_pcode"):
            continue
        n = person_number(person["individual_id"])
        count = 1 + n % 3
        for k in range(1, count + 1):
            young = count > 1 and k == count
            # A young animal is of its mother's (the person's first animal's) species.
            species = SPECIES[(n + 1) % len(SPECIES)] if young else SPECIES[(n + k) % len(SPECIES)]
            born = YOUNG_BIRTH + timedelta(days=(n * 13) % 40) if young else \
                FIRST_BIRTH + timedelta(days=(n * 97 + k * 211) % 2200)
            sex = "LSEX_FEMALE" if k == 1 else (
                "LSEX_CASTRATED" if species in ("LSTK_CATTLE", "LSTK_DONKEY") and k % 2 == 0 else "LSEX_MALE")
            animal_id = f"9{n:07d}{k:02d}"
            animals.append({
                "k": k, "owner_number": n, "animal_id": animal_id, "species": species, "sex": sex,
                "breed": "BREED_HYBRID" if species == "LSTK_CATTLE" and n % 4 == 0 else "BREED_LOCAL",
                "date_of_birth": born.isoformat(), "birth_date_estimated": not young,
                "colour_markings": COLOURS[(n + k) % len(COLOURS)],
                "ear_tag_number": f"TAG-{n:04d}-{k}",
                "dam_id": f"9{n:07d}01" if young else None,
                "acquisition": "LACQ_BORN_IN_HERD" if young else "LACQ_PURCHASED",
                "acquired_on": born.isoformat() if young else (born + timedelta(days=365)).isoformat(),
                "owner_farmer_id": f"FR-{n:04d}", "owner_national_id": person.get("national_id"),
                "geo_pcode": person["geo_pcode"],
            })
    return animals


def record_id(*parts: str) -> str:
    return str(uuid.uuid5(NAMESPACE, ":".join(parts)))


def insert(cur, table: str, row: dict) -> int:
    columns = list(row)
    cur.execute(
        f'INSERT INTO "public"."{table}" (' + ", ".join(f'"{c}"' for c in columns) + ") VALUES ("
        + ", ".join(["%s"] * len(columns)) + ") ON CONFLICT DO NOTHING",
        [row[c] for c in columns],
    )
    return cur.rowcount


def audit(name: str) -> dict:
    return {"record_name": name, "created_by": SEEDER, "created_at": CREATED_AT, "last_approved_at": CREATED_AT,
            "last_approved_by": SEEDER, "record_status": "ACTIVE"}


def main() -> None:
    mds = master_data()
    path, vets = choose_vets(mds)
    people = mds.sample_individuals()
    animals = sample_animals(people)
    if not animals:
        raise SampleDataError("no adult sample people in Master Data: load its samples "
                              "(masterData.geoSeed.load.samples), or turn Load Sample Data off")
    log(f"Loading {len(vets)} sample vets from {path.relative_to(DATA_DIR)} and {len(animals)} sample animals "
        f"for {len({a['owner_number'] for a in animals})} of Master Data's sample people")

    trees: dict[str, dict] = {}

    def tree(unit: str, what: str) -> dict:
        if unit not in trees:
            found = hierarchy(mds, unit)
            if not found:
                raise SampleDataError(f"{what}: area {unit!r} is not in Master Data's geography")
            trees[unit] = found
        return trees[unit]

    conn = psycopg2.connect(
        host=env("PGHOST"), port=os.environ.get("PGPORT", "5432"), dbname=env("PGDATABASE"),
        user=env("PGUSER"), password=env("PGPASSWORD"),
    )
    counts = {"veterinarians": 0, "animals": 0}
    try:
        with conn, conn.cursor() as cur:
            for vet in vets:
                vet_id = vet["vet_id"]
                counts["veterinarians"] += insert(cur, "g2p_register_veterinarians", {
                    "internal_record_id": record_id("veterinarian", vet_id), "functional_record_id": vet_id,
                    **audit(vet.get("full_name") or vet_id),
                    "search_text": " ".join(str(v) for v in (vet_id, vet.get("full_name"), vet.get("national_id"),
                                                              vet.get("license_number"), vet.get("phone"),
                                                              vet.get("cadre"), vet.get("service_point_name"),
                                                              vet.get("geo_pcode")) if v),
                    "first_name": vet.get("given_name"), "middle_name": vet.get("fathers_name"),
                    "last_name": vet.get("grandfathers_name"), "gender": vet.get("gender"),
                    "birth_date": vet.get("birth_date"), "foundational_id": vet.get("national_id"),
                    "cadre": vet.get("cadre"), "license_number": vet.get("license_number"),
                    "employer_type": vet.get("employer_type"), "employer_name": vet.get("employer_name"),
                    "service_point_name": vet.get("service_point_name"), "mobile_number": vet.get("phone"),
                    "email": vet.get("email"), "geo_lowest_level_value_id": vet.get("geo_pcode"),
                    "geo_code_hierarchy_json": Json(tree(vet.get("geo_pcode"), f"vet {vet_id}")),
                })
            for a in animals:
                name = f"{SPECIES_TAG.get(a['species'], 'Animal')} {a['ear_tag_number']}"
                counts["animals"] += insert(cur, "g2p_register_animals", {
                    "internal_record_id": record_id("animal", a["animal_id"]),
                    "functional_record_id": a["animal_id"], **audit(name),
                    "search_text": " ".join(str(v) for v in (a["animal_id"], a["ear_tag_number"], a["owner_farmer_id"],
                                                              a["owner_national_id"], a["species"],
                                                              a["colour_markings"], a["dam_id"], a["geo_pcode"]) if v),
                    **{field: a[field] for field in ("ear_tag_number", "species", "breed", "sex", "date_of_birth",
                                                     "birth_date_estimated", "colour_markings", "dam_id",
                                                     "acquisition", "acquired_on", "owner_farmer_id",
                                                     "owner_national_id")},
                    "geo_lowest_level_value_id": a["geo_pcode"],
                    "geo_code_hierarchy_json": Json(tree(a["geo_pcode"], f"animal {a['animal_id']}")),
                })
        for table, inserted in counts.items():
            log(f"  -> {table}: {inserted} inserted")
        log("Done.")
    except Exception as exc:
        print(f"[load-sample-data] FAILED: {exc}", file=sys.stderr)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        main()
    except SampleDataError as exc:
        print(f"[load-sample-data] ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
