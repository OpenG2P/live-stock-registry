"""What a partner gets, with the farmer's consent: the data scope catalogue, a farmer's
animals from the Animal register by owner, each animal's current state and its events,
filtered to the consented scopes and rendered as DCI records."""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from openg2p_registry_core.config import Settings
from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_core.helpers.template_helper import template_environment
from openg2p_registry_core.models import G2PDataScope, G2PDataScopeVersion
from openg2p_registry_core.schemas.activity import ActivityInput
from openg2p_registry_core.services import DataScopeCatalogueError, G2PDataScopeService
from openg2p_registry_livestock_extension.register_domain.models import G2PRegisterAnimal, G2PRegisterVeterinarian

pytestmark = pytest.mark.asyncio(loop_scope="session")

CONTROLLER = "livestock-registry"
EXTENSION = Path(__file__).resolve().parents[2] / "livestock-extension/src/openg2p_registry_livestock_extension"
FAN, FARMER, OTHER_FAN = "123456789012", "FR-0042", "222222222222"
COW, GOAT, NEIGHBOURS = "9900000301", "9900000302", "9900000303"
VET = "99000301"
STAMP = dict(created_by="share-test", created_at=datetime(2026, 11, 26), last_approved_at=datetime(2026, 11, 26),
             last_approved_by="share-test")
# The partner API settings the chart sets for this registry (helm values, registry.partnerApi.envVars).
DCI_SETTINGS = {
    "dci_id_type_columns": {"UIN": "owner_national_id", "FARMER_ID": "owner_farmer_id", "FID": "functional_record_id"},
    "dci_allowed_search_fields": ["functional_record_id", "record_status", "search_text", "ear_tag_number", "species",
                                  "breed", "sex", "date_of_birth", "dam_id", "owner_farmer_id", "owner_national_id",
                                  "geo_lowest_level_value_id"],
    "dci_consent_subject_fields": {"Animal": ["owner_national_id", "owner_farmer_id"]},
}


def scope(*names):
    return [f"{CONTROLLER}.{name}" for name in names]


@pytest_asyncio.fixture(loop_scope="session")
async def scopes(database):
    for model in (G2PDataScope, G2PDataScopeVersion):
        await model.create_migrate()
    service = G2PDataScopeService.get_component() or G2PDataScopeService()
    await service.ensure_guards()
    async with database.begin() as conn:
        await conn.execute(text("TRUNCATE g2p_data_scopes, g2p_data_scope_versions"))
    config = Settings.get_config(strict=False)
    saved = (config.consent_data_controller, config.data_scopes_catalogue_path)
    config.consent_data_controller = CONTROLLER
    config.data_scopes_catalogue_path = ""  # the extension's own meta_data/data-scopes
    try:
        outcome = await service.sync()
        yield service, outcome
    finally:
        config.consent_data_controller, config.data_scopes_catalogue_path = saved


@pytest.fixture
def dci(monkeypatch):
    """The partner API's DCI service, set as this registry's chart sets it."""
    pytest.importorskip("openg2p_registry_partner_api")
    from openg2p_registry_partner_api.search.dci.services import g2p_dci_service

    for key, value in DCI_SETTINGS.items():
        monkeypatch.setattr(g2p_dci_service._config, key, value)
    return g2p_dci_service.G2PDciService()


@pytest_asyncio.fixture(loop_scope="session")
async def herd(database):
    sessions = async_sessionmaker(database, expire_on_commit=False)
    async with sessions() as session:
        for animal_id, species, owner, fan in ((COW, "LSTK_CATTLE", FARMER, FAN), (GOAT, "LSTK_GOAT", FARMER, FAN),
                                               (NEIGHBOURS, "LSTK_CATTLE", "FR-0099", OTHER_FAN)):
            session.add(G2PRegisterAnimal(
                functional_record_id=animal_id, ear_tag_number=f"TAG-{animal_id[-3:]}", species=species,
                sex="LSEX_FEMALE", date_of_birth=date(2020, 1, 1), owner_farmer_id=owner, owner_national_id=fan,
                geo_lowest_level_value_id="ET040611", **STAMP))
        session.add(G2PRegisterVeterinarian(functional_record_id=VET, first_name="Letay", last_name="Hagos",
                                            gender="FEMALE", cadre="LVC_ANIMAL_HEALTH_TECHNICIAN", **STAMP))
        await session.commit()
    yield
    async with database.begin() as conn:
        await conn.execute(text("DELETE FROM g2p_register_animals WHERE created_by = 'share-test'"))
        await conn.execute(text("DELETE FROM g2p_register_veterinarians WHERE created_by = 'share-test'"))


async def test_the_catalogue_publishes_against_the_extension(scopes):
    service, outcome = scopes
    assert service.catalogue_dir() == EXTENSION / "meta_data/data-scopes"
    # Only the catalogue's scopes: no section scopes, so no vet's personal details.
    assert outcome == {name: "created" for name in (
        "animals", "owner_reference", "animal_location", "animal_status", "events", "event_details")}
    listed = {s["scope_id"]: s for s in await service.list_scopes()}
    fields = {sid: set(s["versions"][0]["resolved_fields"]) for sid, s in listed.items()}
    assert "Animal.owner_farmer_id" not in fields[f"{CONTROLLER}.animals"]
    assert "Animal.owner_national_id" in fields[f"{CONTROLLER}.owner_reference"]
    assert not any(field.startswith("Veterinarian.") for values in fields.values() for field in values)
    assert set((await service.sync()).values()) == {"unchanged"}


async def test_a_field_reference_outside_the_models_refuses_the_catalogue(scopes):
    service, _ = scopes
    catalogue, _ = service.load_catalogue()
    catalogue["scopes"] = catalogue["scopes"] + [
        {"name": "broken", "fields": ["Animal.no_such_field", "LivestockEvent.context.no_such_field"]}]
    async with service._session_maker()() as session:
        registers, sections = await service._registry_metadata(session)
    with pytest.raises(DataScopeCatalogueError) as refused:
        service.build_catalogue(catalogue, registers, sections)
    assert len(refused.value.problems) == 2


def _criteria(query_type: str, query) -> object:
    from openg2p_registry_partner_api.search.dci.schemas import DciSearchCriteria

    return DciSearchCriteria.model_validate({
        "reg_type": "Animal", "reg_record_type": "spdci-extensions-agri:Animal", "query_type": query_type,
        "query": query})


async def test_a_farmers_animals_by_owner(dci, herd):
    # By the national ID (UIN) or the Farmer ID: the owner's animals, not the neighbour's.
    for id_type, value in (("UIN", FAN), ("FARMER_ID", FARMER)):
        page = await dci._register_search(_criteria("idtype-value", {"type": id_type, "value": value}))
        records = [dci._deep_search_result_data_to_dict(r) for r in page.records]
        assert sorted(r["functional_record_id"] for r in records) == [COW, GOAT], id_type
    expression = _criteria("expression", {"type": "expression", "value": {"expression": {"query": {
        "owner_farmer_id": {"$eq": FARMER}, "species": {"$eq": "LSTK_CATTLE"}}}}})
    page = await dci._register_search(expression)
    assert [dci._deep_search_result_data_to_dict(r)["functional_record_id"] for r in page.records] == [COW]


async def test_under_consent_every_animal_must_be_the_farmers(dci, herd):
    page = await dci._register_search(_criteria("idtype-value", {"type": "UIN", "value": FAN}))
    # An animal is its owner's, by the owner's national ID or Farmer ID — not by its own Animal ID.
    dci._require_records_of_subject(page.records, FAN, "Animal")
    dci._require_records_of_subject(page.records, FARMER, "Animal")
    with pytest.raises(G2PRegistryException):
        dci._require_records_of_subject(page.records, OTHER_FAN, "Animal")
    with pytest.raises(G2PRegistryException):
        dci._require_records_of_subject(page.records, COW, "Animal")


async def test_an_animal_renders_only_its_consented_fields(scopes, dci, herd):
    data_scopes, _ = scopes
    page = await dci._register_search(_criteria("idtype-value", {"type": "FID", "value": COW}))
    now = datetime.utcnow() + timedelta(seconds=1)
    template = template_environment().from_string((EXTENSION / "templates/animal_to_dci.json.j2").read_text())

    def render(*names):
        allowed = data_scopes_allowed[names]
        record = dci._filter_record(dci._deep_search_result_data_to_dict(page.records[0]), allowed, "Animal",
                                    False, {})
        return json.loads(template.render(expanded=record))

    data_scopes_allowed = {}
    for names in (("animals",), ("animals", "owner_reference", "animal_location")):
        data_scopes_allowed[names] = await data_scopes.resolve(scope(*names), now)
    lender = render("animals")
    assert lender["animal"]["animal_id"] == COW and lender["animal"]["species"] == "LSTK_CATTLE"
    assert lender["owner_reference"] == {"farmer_id": None, "national_id": None}
    assert lender["location"]["geo_lowest_level_value_id"] is None
    everything = render("animals", "owner_reference", "animal_location")
    assert everything["owner_reference"] == {"farmer_id": FARMER, "national_id": FAN}
    assert everything["location"]["geo_lowest_level_value_id"] == "ET040611"


async def test_an_animals_current_state_and_events(scopes, dci, herd, service, clean):
    data_scopes, _ = scopes
    owner = {"farmer_id": FARMER, "fayda_fan": FAN}
    vaccinated, _ = await service.append(ActivityInput(
        register_mnemonic="LivestockEvent", activity_type="VACCINATED",
        occurred_at=datetime.utcnow().replace(microsecond=0) - timedelta(days=20),
        payload={"animal_id": COW, **owner, "vaccine": "LVAC_LSD", "batch": "LSD-1", "vet_id": VET}), "v", "PARTNER")
    register_id = await dci._get_register_id("LivestockEvent")
    now = datetime.utcnow() + timedelta(seconds=1)

    # The consent reaches the animal's events through the owner recorded on them.
    await dci._require_subject_link("LivestockEvent", COW, FAN)
    await dci._require_subject_link("LivestockEvent", COW, FARMER)
    with pytest.raises(G2PRegistryException):
        await dci._require_subject_link("LivestockEvent", COW, OTHER_FAN)

    allowed = await data_scopes.resolve(scope("animal_status"), now)
    [state], _ = await dci._state_search("LivestockEvent", register_id, "ANIMAL", COW, {}, 1, 10, allowed=allowed)
    assert state["@type"] == "spdci-extensions-agri:Animal" and state["animal_id"] == COW
    assert state["status"]["animal_status"] == "ACTIVE" and state["status"]["last_vaccine"] == "LVAC_LSD"
    assert state["owner_reference"] is None and state["location"] is None

    from openg2p_registry_livestock_extension.register_domain.models import G2PActivityLivestockEvent

    rows, total = await dci._activity_search(
        G2PActivityLivestockEvent, SimpleNamespace(filter_conditions=None, search_text=COW), 1, 10, "occurred_at")
    assert total == 1 and dci._deep_search_result_data_to_dict(rows[0])["activity_id"] == vaccinated.activity_id
    allowed = await data_scopes.resolve(scope("events"), now)
    record = dci._filter_record(dci._deep_search_result_data_to_dict(rows[0]), allowed, "LivestockEvent", True, {})
    template = template_environment().from_string(
        (EXTENSION / "templates/livestock_event_to_dci.json.j2").read_text())
    event = json.loads(template.render(expanded=record))
    assert event["event"]["activity_type"] == "VACCINATED" and event["event"]["vaccine"] == "LVAC_LSD"
    assert event["event"]["vet_id"] == VET and event["details"] is None
    assert event["owner_reference"] == {"farmer_id": None, "national_id": None}
