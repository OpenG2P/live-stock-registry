"""The Animal and Veterinarian registers: their seeded metadata, records round-tripping
through their tables, their checks, and the registry's theme."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_livestock_extension.register_domain.models import G2PRegisterAnimal, G2PRegisterVeterinarian
from openg2p_registry_livestock_extension.register_domain.services import (
    G2PRegisterDomainServiceAnimal,
    G2PRegisterDomainServiceVeterinarian,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

ANIMAL = "15d00000-0000-4000-8000-0000000d0001"
VETERINARIAN = "15d00000-0000-4000-8000-0000000d0002"
EVENTS = "15d00000-0000-4000-8000-0000000d0010"
MODELS = {ANIMAL: G2PRegisterAnimal, VETERINARIAN: G2PRegisterVeterinarian}
STAMP = dict(created_by="test", created_at=datetime(2026, 11, 26), last_approved_at=datetime(2026, 11, 26),
             last_approved_by="test")


def _widgets(node):
    if isinstance(node, dict):
        if "widget-id" in node or "column-key" in node:
            yield node
        for value in node.values():
            yield from _widgets(value)
    elif isinstance(node, list):
        for item in node:
            yield from _widgets(item)


async def test_registers_are_seeded(database):
    async with database.connect() as conn:
        rows = {r.register_mnemonic: r for r in (await conn.execute(text(
            "SELECT register_id, register_mnemonic, register_purpose, functional_id_generation_required, "
            "dedup_is_enabled, requires_registrant_authentication FROM g2p_register_definitions"))).all()}
    assert set(rows) == {"Animal", "Veterinarian", "LivestockEvent"}
    for mnemonic in ("Animal", "Veterinarian"):
        assert rows[mnemonic].register_purpose == "REGISTER" and rows[mnemonic].functional_id_generation_required
        assert rows[mnemonic].dedup_is_enabled and not rows[mnemonic].requires_registrant_authentication
    assert rows["LivestockEvent"].register_purpose == "ACTIVITY"


@pytest.mark.parametrize("register_id", [ANIMAL, VETERINARIAN])
async def test_every_widget_writes_a_real_column(database, register_id):
    async with database.connect() as conn:
        sections = (await conn.execute(text(
            "SELECT section_id, section_register_id, is_list, section_ui_schema FROM g2p_register_sections "
            "WHERE register_id = :r"), {"r": register_id})).all()
        tab_sections = set((await conn.execute(text(
            "SELECT ts.section_id FROM g2p_register_ui_tab_sections ts JOIN g2p_register_ui_tabs t "
            "ON t.tab_id = ts.tab_id WHERE t.register_id = :r"), {"r": register_id})).scalars())
        intake_sections = set((await conn.execute(text(
            "SELECT ts.section_id FROM g2p_intake_form_ui_tab_sections ts JOIN g2p_intake_form_ui_tabs t "
            "ON t.tab_id = ts.tab_id JOIN g2p_intake_form_definitions f ON f.form_id = t.form_id "
            "WHERE f.register_id = :r"), {"r": register_id})).scalars())
        attributes = set((await conn.execute(text("SELECT attribute_id FROM g2p_attributes"))).scalars())

    by_id = {s.section_id: s for s in sections}
    assert sections and tab_sections == set(by_id)  # every section is shown, and every tab section exists
    assert intake_sections <= set(by_id) and not any(s.endswith("_header_section") for s in intake_sections)

    bound = {}
    for section in sections:
        columns = set(MODELS[section.section_register_id].__table__.columns.keys())
        for widget in _widgets(section.section_ui_schema):
            source = widget.get("widget-data-source") or {}
            if source.get("service") == "attributes":
                assert source["params"]["attribute_id"] in attributes, (section.section_id, widget)
            if widget.get("widget") == "header-section":
                continue
            paths = widget.get("widget-data-path")
            for path in paths.values() if isinstance(paths, dict) else [paths]:
                owner, field = path.split(".", 1)
                assert owner == section.section_register_id, path
                if field.startswith("documents."):
                    continue
                assert field in columns, path
                bound[field] = widget
    # A generated ID is shown read-only: staff never type it.
    assert bound["functional_record_id"]["widget-readonly"]
    assert bound["geo_lowest_level_value_id"]["widget"] == "geo-hierarchy"
    if register_id == ANIMAL:
        assert {"species", "breed", "sex", "date_of_birth", "ear_tag_number", "dam_id", "acquisition",
                "owner_farmer_id", "owner_national_id"} <= set(bound)
        assert bound["owner_farmer_id"]["widget-required"] and bound["owner_national_id"]["widget-required"]
    else:
        assert {"first_name", "last_name", "gender", "foundational_id", "cadre", "license_number",
                "mobile_number"} <= set(bound)


async def test_change_requests_and_intake_go_to_awe(database):
    async with database.connect() as conn:
        policies = {(r, s): k for r, s, k in (await conn.execute(text(
            "SELECT register_id, policy_scope, policy_key FROM g2p_registry_awe_policy_configurations"))).all()}
    assert policies == {
        (ANIMAL, "REGISTER"): "registry.change_request.animal",
        (ANIMAL, "INTAKE_FORM"): "registry.intake_form.animal",
        (VETERINARIAN, "REGISTER"): "registry.change_request.veterinarian",
        (VETERINARIAN, "INTAKE_FORM"): "registry.intake_form.veterinarian",
    }


async def test_the_registry_has_its_own_theme(database):
    async with database.connect() as conn:
        name, theme = (await conn.execute(text(
            "SELECT c.registry_name, t.theme_mnemonic FROM g2p_registry_configuration c "
            "JOIN registry_themes t ON t.theme_id = c.registry_theme_id"))).one()
        values = dict((await conn.execute(text(
            "SELECT v.attribute_name, v.attribute_value FROM registry_theme_values v "
            "JOIN registry_themes t ON t.theme_id = v.theme_id WHERE t.theme_mnemonic = 'Livestock Registry Theme'"
        ))).all())
    assert (name, theme) == ("Livestock Registry", "Livestock Registry Theme")
    assert values["primary_color_1"] == "#F4A261"
    assert values["dashboard_image"].startswith("data:image/svg+xml;base64,")


async def test_animal_round_trips_into_the_view(database):
    sessions = async_sessionmaker(database, expire_on_commit=False)
    async with sessions() as session:
        session.add(G2PRegisterAnimal(
            functional_record_id="9900000001", ear_tag_number="TAG-T-1", species="LSTK_CATTLE",
            breed="BREED_LOCAL", sex="LSEX_FEMALE", date_of_birth=date(2021, 4, 2), acquisition="LACQ_PURCHASED",
            acquired_on=date(2022, 4, 2), owner_farmer_id="FR-0042", owner_national_id="123456789012",
            geo_lowest_level_value_id="ET040611", **STAMP))
        await session.commit()
    try:
        async with sessions() as session:
            stored = (await session.execute(select(G2PRegisterAnimal).where(
                G2PRegisterAnimal.functional_record_id == "9900000001"))).scalar_one()
            assert stored.record_name == "Cattle TAG-T-1"
            assert "FR-0042" in stored.search_text and "123456789012" in stored.search_text
        async with database.connect() as conn:
            view = (await conn.execute(text(
                "SELECT animal_name, area_code, animal_status, is_alive, vaccination_count, owner_farmer_id "
                "FROM lsr_rpt_animal WHERE animal_id = '9900000001'"))).one()
        assert tuple(view) == ("Cattle TAG-T-1", "ET040611", "ACTIVE", True, 0, "FR-0042")
    finally:
        async with database.begin() as conn:
            await conn.execute(text("DELETE FROM g2p_register_animals WHERE functional_record_id = '9900000001'"))


async def _refused(service, records):
    with pytest.raises(G2PRegistryException) as info:
        await service.validate_domain_attributes(records)
    return info.value.message


async def test_animal_checks():
    service = G2PRegisterDomainServiceAnimal()
    good = {"date_of_birth": "2021-04-02", "acquired_on": "2022-01-10", "ear_tag_number": "TAG-0007-1",
            "owner_farmer_id": "FR-0007", "owner_national_id": "946053125409", "functional_record_id": "9000000701"}
    await service.validate_domain_attributes([good])
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert "future" in await _refused(service, [{**good, "date_of_birth": tomorrow}])
    assert "before date_of_birth" in await _refused(service, [{**good, "acquired_on": "2020-01-01"}])
    assert "own mother" in await _refused(service, [{**good, "dam_id": "9000000701"}])
    assert "letters, digits" in await _refused(service, [{**good, "owner_farmer_id": "FR 0007!"}])
    # Without an ear tag the name says what the animal is.
    assert service.construct_record_name({"species": "LSTK_GOAT", "sex": "LSEX_MALE",
                                          "date_of_birth": "2024-01-05"}) == "Goat, male, born 2024-01-05"


async def test_veterinarian_checks():
    service = G2PRegisterDomainServiceVeterinarian()
    good = {"birth_date": "1985-06-14", "email": "a.b@example.org", "mobile_number": "+251 914 230 151"}
    await service.validate_domain_attributes([good])
    assert "past" in await _refused(service, [{**good, "birth_date": date.today().isoformat()}])
    assert "email" in await _refused(service, [{**good, "email": "not-an-email"}])
    assert "mobile_number" in await _refused(service, [{**good, "mobile_number": "call me"}])
