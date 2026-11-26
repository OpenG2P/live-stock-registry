#!/usr/bin/env python3
"""Load the Livestock Registry's sample vets and animals (db-seed, LOAD_SAMPLE_DATA=true).

Vets: the country pack's ``packs/<country>/samples/veterinarians.json`` in
openg2p-data (the db-seed image carries openg2p-data at /openg2p-data). The
pack is the one whose sample vets' areas Master Data knows: the country Master
Data was installed with. Master Data does not load this file.

Animals: the same pack's ``samples/animals.json``, each owned by one of Master
Data's sample people (read through its API). The Farmer Registry reads the same
file for its sample herds, so both registries show the same animals for the
same farmer. By the convention the Farmer and Crop Sown Registries share,
sample person ``ETH-IND-0007`` is farmer ``FR-0007``, with the person's national
ID; the animal is kept in the person's area. Animal IDs are fixed: ``9``, the
person's number in seven digits and the animal's two-digit sequence in the file
(``9000000701``), the shape of the generator's ten-digit IDs.

Each becomes an approved record, inserted straight into its register table as
if it had been registered and approved — the way the other registries load
their samples. Idempotent: ON CONFLICT DO NOTHING on the record ids, which are
derived from the Vet and Animal IDs.

geo_code_hierarchy_json is the area's ancestry read from Master Data through its
API (the platform's /seed/mds_client.py and the MDS_* env the chart passes), in
the shape registry-core's G2PGeoHierarchyService produces.

There is no fallback. Without Master Data, with no pack for the country it holds,
with no sample animals in it, with an animal whose owner is not one of Master
Data's sample people, or with a record on an area it does not know, the loader
stops with the reason: sample data that is not the country's is worse than none.

Sample events are not loaded here: they go through the activity APIs (the
platform's sample task), not straight into tables.
"""

import json
import os
import sys
import uuid
from pathlib import Path

import psycopg2
from psycopg2.extras import Json

SEEDER = "seeder"
CREATED_AT = "2026-11-26 00:00:00"
NAMESPACE = uuid.UUID("15d00000-0000-4000-8000-0000000d5eed")
DATA_DIR = Path(os.environ.get("OPENG2P_DATA_DIR", "/openg2p-data"))

SPECIES_TAG = {"LSTK_CATTLE": "Cattle", "LSTK_GOAT": "Goat", "LSTK_SHEEP": "Sheep", "LSTK_CHICKEN": "Chicken",
               "LSTK_DONKEY": "Donkey", "LSTK_CAMEL": "Camel", "LSTK_HORSE": "Horse", "LSTK_MULE": "Mule"}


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


def sample_animals(people: list[dict], records: list[dict]) -> list[dict]:
    """The pack's sample animals (``samples/animals.json``) as Animal records of their owners."""
    by_id = {p["individual_id"]: p for p in people}
    animals = []
    for rec in sorted(records, key=lambda r: (r["owner_individual_id"], r["seq"])):
        owner = rec["owner_individual_id"]
        person = by_id.get(owner)
        if person is None:
            raise SampleDataError(f"sample animal {owner}/{rec['seq']}: {owner} is not one of Master Data's "
                                  "sample people (Master Data and this image hold different packs?)")
        if not person.get("geo_pcode"):
            raise SampleDataError(f"sample animal {owner}/{rec['seq']}: {owner} has no area in Master Data")
        n, k = person_number(owner), int(rec["seq"])
        dam_seq = rec.get("dam_seq")
        animals.append({
            "k": k, "owner_number": n, "animal_id": f"9{n:07d}{k:02d}",
            **{field: rec.get(field) for field in ("species", "breed", "sex", "date_of_birth", "birth_date_estimated",
                                                   "colour_markings", "ear_tag_number", "acquisition",
                                                   "acquired_on")},
            "dam_id": f"9{n:07d}{int(dam_seq):02d}" if dam_seq else None,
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
    animals_path = path.parent / "animals.json"
    if not animals_path.is_file():
        raise SampleDataError(f"no sample animals in this image's pack ({animals_path.relative_to(DATA_DIR)}): "
                              "add them to openg2p-data, or turn Load Sample Data off")
    people = mds.sample_individuals()
    if not people:
        raise SampleDataError("no sample people in Master Data: load its samples "
                              "(masterData.geoSeed.load.samples), or turn Load Sample Data off")
    animals = sample_animals(people, json.loads(animals_path.read_text()))
    log(f"Loading {len(vets)} sample vets from {path.relative_to(DATA_DIR)} and {len(animals)} sample animals "
        f"from {animals_path.relative_to(DATA_DIR)}, owned by {len({a['owner_number'] for a in animals})} "
        "of Master Data's sample people")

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
