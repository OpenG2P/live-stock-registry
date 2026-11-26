"""Sample data: the ETH pack's sample vets and animals for Master Data's sample people, then their sample events."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from openg2p_registry_core.errors import G2PRegistryException

pytestmark = pytest.mark.asyncio(loop_scope="session")

REPO = Path(__file__).resolve().parents[2]
LOADER = REPO / "docker/db-seed/load_sample_data.py"


def _mds_client(levels, units, people):
    """The platform's seed MDS client (registry-platform docker/db-seed/mds_client.py) over the catalogue stand-in."""
    import httpx
    from openg2p_registry_core.testing.master_data_stub import BASE_URL, TOKEN_URL, stub_from_tables

    seed_dir = Path(os.environ.get("RP_DB_SEED_DIR", REPO.parent / "registry-platform/docker/db-seed"))
    if str(seed_dir) not in sys.path:
        sys.path.insert(0, str(seed_dir))
    mds_client = pytest.importorskip("mds_client", reason="registry-platform's docker/db-seed/mds_client.py "
                                                          "not found (set RP_DB_SEED_DIR)")
    stub = stub_from_tables(levels=levels, level_values=units, individuals=people)

    def send(method, url, headers, body):
        response = stub._handle(httpx.Request(method, url, headers=headers, content=body or b""))
        return response.status_code, response.content

    return mds_client.MdsClient(BASE_URL, token_url=TOKEN_URL, client_id="registry-staff-portal",
                                client_secret="secret", transport=send)


def _loader():
    pytest.importorskip("psycopg2", reason="the db-seed loader needs psycopg2 (pip install psycopg2-binary)")
    spec = importlib.util.spec_from_file_location("lsr_load_sample_data", LOADER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_sample_vets_and_animals_then_their_events(service, clean, database, monkeypatch):
    from openg2p_registry_core.services import G2PActivitySampleService

    from conftest import DB_URL, MASTER_DATA

    loader = _loader()
    async with database.connect() as conn:
        levels = [dict(r._mapping) for r in (await conn.execute(text(
            "SELECT level_id, level_mnemonic, parent_level_id FROM g2p_geo_levels"))).all()]
        units = [dict(r._mapping) for r in (await conn.execute(text(
            "SELECT level_value_id, level_id, level_value_mnemonic, parent_level_value_id FROM g2p_geo_level_values"
        ))).all()]
        people = [dict(r._mapping) for r in (await conn.execute(text(
            "SELECT individual_id, age, national_id, geo_pcode FROM g2p_sample_individuals"))).all()]
    mds = _mds_client(levels, units, people)
    monkeypatch.setattr(loader, "master_data", lambda: mds)
    data = os.environ.get("OPENG2P_DATA_DIR") or str(REPO.parent / "openg2p-data")
    monkeypatch.setattr(loader, "DATA_DIR", Path(data))
    from sqlalchemy.engine import make_url

    parsed = make_url(DB_URL.replace("postgresql+asyncpg://", "postgresql://"))
    for key, value in {"PGHOST": parsed.host, "PGPORT": str(parsed.port or 5432), "PGDATABASE": parsed.database,
                       "PGUSER": parsed.username, "PGPASSWORD": parsed.password or "trust"}.items():
        monkeypatch.setenv(key, value)

    samples = G2PActivitySampleService()
    try:
        # No sample animals yet: an error naming the missing source, not a silent "nothing loaded".
        with pytest.raises(G2PRegistryException, match="No sample animals"):
            await samples.load("LivestockEvent")

        loader.main()
        loader.main()  # idempotent
        async with database.connect() as conn:
            vets = (await conn.execute(text(
                "SELECT functional_record_id, record_name, geo_code_hierarchy_json FROM g2p_register_veterinarians "
                "WHERE created_by = 'seeder' ORDER BY 1"))).all()
            animals = (await conn.execute(text(
                "SELECT functional_record_id, record_name, owner_farmer_id, owner_national_id, dam_id "
                "FROM g2p_register_animals WHERE created_by = 'seeder' ORDER BY 1"))).all()
        assert len(vets) == 6 and vets[0].functional_record_id == "01010151"
        assert vets[0].record_name == "Tsegay Gebru Kidane"
        hierarchy = [level["level_value_mnemonic"] for level in vets[0].geo_code_hierarchy_json["hierarchy"]]
        assert hierarchy == ["Ethiopia", "Tigray", "North Western", "Tahtay Adiyabo"]
        assert len(animals) >= 15 and all(len(a.functional_record_id) == 10 for a in animals)
        # Sample person ETH-IND-0007 is farmer FR-0007, with the person's national ID.
        seventh = [a for a in animals if a.owner_farmer_id == "FR-0007"]
        person = next(p for p in MASTER_DATA["people"] if p["individual_id"] == "ETH-IND-0007")
        assert seventh and {a.owner_national_id for a in seventh} == {person["national_id"]}
        assert seventh[0].functional_record_id == "9000000701"

        loaded = await samples.load("LivestockEvent")
        assert loaded > len(animals)
        assert await samples.load("LivestockEvent") == 0  # idempotent
        async with database.connect() as conn:
            by_status = dict((await conn.execute(text(
                "SELECT animal_status, count(*) FROM g2p_activity_projection_livestock_event GROUP BY 1"))).all())
            kinds = dict((await conn.execute(text(
                "SELECT activity_type, count(*) FROM g2p_activity_livestock_event WHERE status = 'ACTIVE' "
                "GROUP BY 1"))).all())
            superseded = (await conn.execute(text(
                "SELECT count(*) FROM g2p_activity_livestock_event WHERE status = 'SUPERSEDED'"))).scalar()
            pending = (await conn.execute(text(
                "SELECT count(*) FROM g2p_activity_livestock_event WHERE status = 'ACTIVE' "
                "AND verification_status = 'SUBMITTED'"))).scalar()
            alive = (await conn.execute(text("SELECT sum(animals) FROM lsr_rpt_animals_by_area"))).scalar()
        # Every sample animal has events; one is sold and one died.
        assert sum(by_status.values()) == len(animals)
        assert by_status.get("SOLD") == 1 and by_status.get("DIED") == 1
        assert kinds["VACCINATED"] >= len(animals) and kinds["BORN"] >= 1 and kinds["TREATED"] >= 1
        assert superseded == 1 and pending >= 1
        assert alive == len(animals) - 1
    finally:
        async with database.begin() as conn:
            for table in ("g2p_register_animals", "g2p_register_veterinarians"):
                await conn.execute(text(f"DELETE FROM {table} WHERE created_by = 'seeder'"))
