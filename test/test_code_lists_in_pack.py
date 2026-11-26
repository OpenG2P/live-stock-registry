"""Every Master Data list and code the Livestock Registry uses is in every country pack.

The forms' dropdowns and the event checks read the LIVESTOCK_* lists live from
Master Data, and the sample animals and events use fixed codes of them. A list
or code missing from a pack would show as an empty dropdown or a rejected event
on a live install; here it fails the build. Codes are the same in every pack (a
country changes labels, not codes), so the check covers each pack.
"""

import ast
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import livestock_definitions as d  # noqa: E402
from master_data_pack import PACKS, codes, load_lists, pack_dir  # noqa: E402

SAMPLES = (REPO / "livestock-extension/src/openg2p_registry_livestock_extension/register_domain/services"
           / "livestock_event_samples.py")
LOADER = REPO / "docker/db-seed/load_sample_data.py"


def _constants(path: Path) -> dict:
    """A module's literal constants, read as source: CI runs these checks without the platform installed."""
    values = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return values


def _literal_codes(path: Path, prefix: str) -> set[str]:
    """Every string literal of the module that starts with ``prefix`` (e.g. a list's code prefix)."""
    return {node.value for node in ast.walk(ast.parse(path.read_text()))
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(prefix)
            and node.value != prefix}


def _lists_in_forms() -> set[str]:
    found = set()

    def walk(node):
        if isinstance(node, dict):
            source = node.get("widget-data-source") or {}
            if source.get("service") == "attributes":
                found.add(source["params"]["attribute_id"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for register in d.ENTITY_REGISTERS:
        for section in register["sections"]:
            walk(section["section_ui_schema"])
    return found


def _lists_in_activities() -> set[str]:
    return {rule["attribute"] for t in d.ACTIVITY_TYPES for rule in t["reference_rules"].values()
            if rule["kind"] == "ATTRIBUTE"}


@pytest.fixture(params=PACKS)
def pack(request):
    found = pack_dir(request.param)
    if found is None:
        pytest.skip("openg2p-data is not checked out beside this repo (set OPENG2P_DATA_DIR)")
    return load_lists(found)


def test_every_list_is_in_the_pack(pack):
    used = _lists_in_forms() | _lists_in_activities() | set(d.RECORD_LISTS.values()) | set(d.ACTIVITY_LISTS.values())
    assert used, "no lists found in the definitions"
    assert sorted(used - set(pack)) == []


def test_every_list_is_declared():
    # RECORD_LISTS and ACTIVITY_LISTS are the documented lists of the coded fields: keep them complete.
    assert _lists_in_forms() <= set(d.RECORD_LISTS.values())
    assert _lists_in_activities() <= set(d.ACTIVITY_LISTS.values())


def test_sample_codes_are_in_the_pack(pack):
    samples, loader = _constants(SAMPLES), _constants(LOADER)
    assert set(samples["VACCINES"]) | set(loader["SPECIES_TAG"]) <= codes(pack["LIVESTOCK_TYPE"])
    assert set(samples["VACCINES"].values()) | {samples["DEFAULT_VACCINE"]} <= codes(pack["LIVESTOCK_VACCINE"])
    for path in (SAMPLES, LOADER):
        for prefix, list_code in (("LVAC_", "LIVESTOCK_VACCINE"), ("LDIS_", "LIVESTOCK_DISEASE"),
                                  ("LTRT_", "LIVESTOCK_TREATMENT"), ("LBUY_", "LIVESTOCK_BUYER_TYPE"),
                                  ("LDTH_", "LIVESTOCK_DEATH_CAUSE"), ("LSEX_", "LIVESTOCK_SEX"),
                                  ("LACQ_", "LIVESTOCK_ACQUISITION"), ("BREED_", "LIVESTOCK_BREED"),
                                  ("LSTK_", "LIVESTOCK_TYPE")):
            assert _literal_codes(path, prefix) <= codes(pack[list_code]), (path.name, prefix)


def test_lists_have_the_same_codes_in_every_pack():
    packs = {country: pack_dir(country) for country in PACKS}
    if not all(packs.values()):
        pytest.skip("openg2p-data is not checked out beside this repo (set OPENG2P_DATA_DIR)")
    loaded = {country: load_lists(path) for country, path in packs.items()}
    for code in sorted(set(d.RECORD_LISTS.values()) | set(d.ACTIVITY_LISTS.values())):
        if code == "GENDER":
            continue
        assert len({frozenset(codes(lists[code])) for lists in loaded.values()}) == 1, code


def test_eth_sample_vets_use_the_packs_codes():
    found = pack_dir("ETH")
    if found is None:
        pytest.skip("openg2p-data is not checked out beside this repo (set OPENG2P_DATA_DIR)")
    lists = load_lists(found)
    vets = json.loads((found / "samples" / "veterinarians.json").read_text())
    assert len(vets) >= 6
    for vet in vets:
        for field, code in d.RECORD_LISTS.items():
            if vet.get(field) is not None:
                assert vet[field] in codes(lists[code]), (vet["vet_id"], field)
        assert len(vet["vet_id"]) == 8 and vet["vet_id"].isdigit()
    # Every sample person's area has a vet, so every sample animal can be vaccinated by a local one.
    people = json.loads((found / "samples" / "individuals.json").read_text())
    assert {p["geo_pcode"] for p in people} <= {v["geo_pcode"] for v in vets}


def test_sample_animals_are_well_formed():
    """The ETH pack's sample animals (samples/animals.json), as the loader makes them: IDs, mothers and owners."""
    found = pack_dir("ETH")
    if found is None:
        pytest.skip("openg2p-data is not checked out beside this repo (set OPENG2P_DATA_DIR)")
    import importlib.util

    pytest.importorskip("psycopg2", reason="the loader imports psycopg2 (pip install psycopg2-binary)")
    spec = importlib.util.spec_from_file_location("lsr_load_sample_data", LOADER)
    loader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loader)
    people = json.loads((found / "samples" / "individuals.json").read_text())
    animals = loader.sample_animals(people, json.loads((found / "samples" / "animals.json").read_text()))
    ids = [a["animal_id"] for a in animals]
    assert len(ids) == len(set(ids)) >= 15
    assert all(len(i) == 10 and i.isdigit() for i in ids)
    by_id = {a["animal_id"]: a for a in animals}
    for animal in animals:
        if animal["dam_id"]:
            dam = by_id[animal["dam_id"]]
            assert dam["sex"] == "LSEX_FEMALE" and dam["species"] == animal["species"]
            assert dam["owner_farmer_id"] == animal["owner_farmer_id"]
            assert dam["date_of_birth"] < animal["date_of_birth"]
            assert animal["acquisition"] == "LACQ_BORN_IN_HERD"
    adults = {p["individual_id"] for p in people if p["age"] >= 18}
    assert {a["owner_farmer_id"] for a in animals} == {f"FR-{i[-4:]}" for i in adults}
    # Every coded field is a value of the list the Animal form reads.
    lists = load_lists(found)
    for animal in animals:
        for field, code in d.RECORD_LISTS.items():
            if animal.get(field) is not None:
                assert animal[field] in codes(lists[code]), (animal["animal_id"], field)
