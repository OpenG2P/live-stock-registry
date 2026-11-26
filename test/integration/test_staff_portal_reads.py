"""The platform's own services read the Animal and Veterinarian registers the way the
staff portal does: their tabs and sections, and a record's data tab by tab."""

from datetime import date, datetime

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from openg2p_registry_livestock_extension.register_domain.models import G2PRegisterAnimal

pytestmark = pytest.mark.asyncio(loop_scope="session")

ANIMAL = "15d00000-0000-4000-8000-0000000d0001"
VETERINARIAN = "15d00000-0000-4000-8000-0000000d0002"


@pytest_asyncio.fixture(loop_scope="session")
async def animal_record(database):
    from fastapi_cache import FastAPICache
    from fastapi_cache.backends.inmemory import InMemoryBackend

    FastAPICache.init(InMemoryBackend(), prefix="test")
    # The read path also touches platform tables the other tests do not need
    # (completion scores, change requests, ...): create every declared table.
    import openg2p_registry_core.models  # noqa: F401
    from openg2p_fastapi_common.models import BaseORMModel

    async with database.begin() as conn:
        await conn.run_sync(lambda sync: BaseORMModel.metadata.create_all(sync, checkfirst=True))
    from openg2p_registry_core.services.g2p_document_service import G2PDocumentService

    if G2PDocumentService.get_component() is None:
        G2PDocumentService()  # resolves record images; there are none here
    stamp = dict(created_by="portal-test", created_at=datetime(2026, 11, 26), last_approved_at=datetime(2026, 11, 26),
                 last_approved_by="portal-test")
    sessions = async_sessionmaker(database, expire_on_commit=False)
    async with sessions() as session:
        animal = G2PRegisterAnimal(functional_record_id="9900000200", ear_tag_number="TAG-P-1", species="LSTK_GOAT",
                                   sex="LSEX_FEMALE", date_of_birth=date(2023, 5, 1), owner_farmer_id="FR-0042",
                                   owner_national_id="123456789012", geo_lowest_level_value_id="ET040611", **stamp)
        session.add(animal)
        await session.commit()
    yield animal.internal_record_id
    async with database.begin() as conn:
        await conn.execute(text("DELETE FROM g2p_register_animals WHERE created_by = 'portal-test'"))


async def test_tabs_and_sections(animal_record):
    from openg2p_registry_core.services import G2PRegisterMetadataService

    service = G2PRegisterMetadataService.get_component() or G2PRegisterMetadataService()
    tabs, _, _ = await service.get_all_tabs(ANIMAL)
    assert [t.tab_id for t in tabs] == ["animal_profile_tab", "animal_owner_tab", "animal_documents_tab"]
    sections = await service.get_tab_sections("animal_profile_tab", 1, 50)
    assert [s.section_id for s in sections] == ["animal_header_section", "animal_identity_section",
                                                "animal_origin_section"]
    tabs, _, _ = await service.get_all_tabs(VETERINARIAN)
    assert [t.tab_id for t in tabs] == ["vet_profile_tab", "vet_practice_tab"]


async def test_an_animals_records_by_tab(animal_record):
    from openg2p_registry_core.services import G2PRegisterHierarchicalService

    service = G2PRegisterHierarchicalService.get_component() or G2PRegisterHierarchicalService()
    owner = await service.get_tab_records(ANIMAL, animal_record, "animal_owner_tab")
    flat = str([g.model_dump() if hasattr(g, "model_dump") else dict(g) for g in owner])
    assert "FR-0042" in flat and "123456789012" in flat
    profile = await service.get_tab_records(ANIMAL, animal_record, "animal_profile_tab")
    flat = str([g.model_dump() if hasattr(g, "model_dump") else dict(g) for g in profile])
    assert "9900000200" in flat and "LSTK_GOAT" in flat
