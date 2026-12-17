"""LivestockEvent: births, vaccinations, treatments, sales and deaths against an animal of the Animal register."""

from datetime import date, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_core.schemas.activity import ActivityInput
from openg2p_registry_livestock_extension.register_domain.models import G2PRegisterAnimal, G2PRegisterVeterinarian

pytestmark = pytest.mark.asyncio(loop_scope="session")

REG = "LivestockEvent"
COW, CALF, VET = "9900000101", "9900000102", "99000101"
OWNER = {"farmer_id": "FR-0042", "fayda_fan": "123456789012"}
STAMP = dict(created_by="test", created_at=datetime(2026, 11, 26), last_approved_at=datetime(2026, 11, 26),
             last_approved_by="test")


@pytest_asyncio.fixture(loop_scope="session")
async def herd(database):
    sessions = async_sessionmaker(database, expire_on_commit=False)
    async with sessions() as session:
        for animal_id, sex, born in ((COW, "LSEX_FEMALE", date(2019, 2, 1)), (CALF, "LSEX_MALE", date(2026, 1, 10))):
            session.add(G2PRegisterAnimal(
                functional_record_id=animal_id, species="LSTK_CATTLE", sex=sex, date_of_birth=born,
                owner_farmer_id=OWNER["farmer_id"], owner_national_id=OWNER["fayda_fan"],
                geo_lowest_level_value_id="ET040611", **STAMP))
        session.add(G2PRegisterVeterinarian(
            functional_record_id=VET, first_name="Tsegay", last_name="Gebru", gender="MALE",
            cadre="LVC_VETERINARIAN", geo_lowest_level_value_id="ET040611", **STAMP))
        await session.commit()
    yield
    async with database.begin() as conn:
        await conn.execute(text("DELETE FROM g2p_register_animals WHERE created_by = 'test'"))
        await conn.execute(text("DELETE FROM g2p_register_veterinarians WHERE created_by = 'test'"))


def event(kind, days_ago, animal_id=COW, **payload):
    return ActivityInput(register_mnemonic=REG, activity_type=kind,
                         occurred_at=datetime.utcnow().replace(microsecond=0) - timedelta(days=days_ago),
                         payload={"animal_id": animal_id, **OWNER, **payload})


VACCINATION = {"vaccine": "LVAC_LSD", "batch": "LSD-2026-03", "dose_number": 1, "vet_id": VET}


async def _code(awaitable):
    with pytest.raises(G2PRegistryException) as info:
        await awaitable
    return info.value.code


async def _state(database, animal_id=COW):
    async with database.connect() as conn:
        return (await conn.execute(text(
            "SELECT * FROM g2p_activity_projection_livestock_event WHERE animal_id = :id"), {"id": animal_id})
        ).mappings().one()


async def test_a_vaccination_is_the_animals(service, clean, herd, database):
    due = (date.today() + timedelta(days=355)).isoformat()
    first, _ = await service.append(event("VACCINATED", 10, **VACCINATION, next_due_date=due,
                                          geo_lowest_level_value_id="ET040611"), "vet-1", "STAFF_PORTAL")
    # The animal is the subject: the platform links the Animal record, so the event shows on its profile.
    assert first.subject_type == "LOCAL_RECORD" and first.subject_id == COW
    assert first.subject_register_mnemonic == "Animal" and first.subject_internal_record_id
    assert first.display["vaccine"] == "Lumpy skin disease (LSD)" and not first.rule_warnings
    assert first.verification_status == "SUBMITTED"  # waiting for a supervisor to verify it

    state = await _state(database)
    assert state["context_key"] == COW and state["animal_status"] == "ACTIVE"
    assert state["is_vaccinated"] and state["vaccination_count"] == 1 and state["last_vaccine"] == "LVAC_LSD"
    assert state["next_vaccination_due"].isoformat() == due and state["farmer_id"] == "FR-0042"
    async with database.connect() as conn:
        participants = set((await conn.execute(text(
            "SELECT role, ref_id FROM g2p_activity_participants"))).all())
    assert participants == {("animal", COW), ("farmer", "FR-0042"), ("vet", VET)}


async def test_references_are_checked(service, clean, herd):
    def vaccinate(**payload):
        return service.append(event("VACCINATED", 3, **payload), "v", "PARTNER")

    # Entities first: an animal that is not registered cannot have events.
    assert await _code(vaccinate(**{**VACCINATION, "animal_id": "9999999999"})) == "ACT-ERR-005"
    # The vaccine and the vet are strict; a vet held by another system is checked by format only.
    assert await _code(vaccinate(**{**VACCINATION, "vaccine": "LVAC_NOT_A_VACCINE"})) == "ACT-ERR-005"
    assert await _code(vaccinate(**{**VACCINATION, "vet_id": "99999999"})) == "ACT-ERR-005"
    outside = {**VACCINATION, "vet_external_id": "VET-ETH-00412"}
    del outside["vet_id"]
    external, _ = await vaccinate(**outside)
    assert external.status == "ACTIVE" and external.payload["vet_external_id"] == "VET-ETH-00412"


async def test_the_vet_rules(service, clean, herd):
    no_vet = {k: v for k, v in VACCINATION.items() if k != "vet_id"}
    assert await _code(service.append(event("VACCINATED", 2, **no_vet), "v", "STAFF_PORTAL")) == "ACT-ERR-004"
    both = event("VACCINATED", 2, **VACCINATION, vet_external_id="VET-X-1")
    assert await _code(service.append(both, "v", "STAFF_PORTAL")) == "ACT-ERR-004"
    # A treatment may have no vet (a farmer deworms); with no batch or condition it only warns.
    treated, _ = await service.append(event("TREATED", 2, treatment="LTRT_DEWORMING", medicine="Albendazole"),
                                      "f", "STAFF_PORTAL")
    assert "No disease or condition" in " ".join(treated.rule_warnings)
    unbatched, _ = await service.append(event("VACCINATED", 1, vaccine="LVAC_ANTHRAX", vet_id=VET),
                                        "v", "STAFF_PORTAL")
    assert "No batch number" in " ".join(unbatched.rule_warnings)


async def test_a_birth_names_the_mother(service, clean, herd, database):
    await service.append(event("BORN", 320, animal_id=CALF, dam_id=COW, birth_weight_kg=24, litter_size=1),
                         "d", "STAFF_PORTAL")
    assert (await _state(database, CALF))["dam_id"] == COW
    unknown_mother = event("BORN", 300, animal_id=CALF, dam_id="9999999999")
    assert await _code(service.append(unknown_mother, "d", "STAFF_PORTAL")) == "ACT-ERR-005"
    own_mother = event("BORN", 300, animal_id=COW, dam_id=COW)
    assert await _code(service.append(own_mother, "d", "STAFF_PORTAL")) == "ACT-ERR-004"


async def test_a_sale_then_a_death(service, clean, herd, database):
    await service.append(event("VACCINATED", 40, **VACCINATION), "v", "STAFF_PORTAL")
    to_self = event("SOLD", 20, buyer_type="LBUY_FARMER", buyer_farmer_id="FR-0042", price=1)
    assert await _code(service.append(to_self, "s", "STAFF_PORTAL")) == "ACT-ERR-004"  # the buyer is the seller
    sale = event("SOLD", 20, buyer_type="LBUY_FARMER", buyer_farmer_id="FR-0099", price=18000)
    sold, _ = await service.append(sale, "s", "STAFF_PORTAL")
    assert not sold.rule_warnings
    state = await _state(database)
    assert state["animal_status"] == "SOLD" and state["sale_count"] == 1 and state["last_buyer_type"] == "LBUY_FARMER"

    await service.append(event("DIED", 5, cause="LDTH_DISEASE", condition="LDIS_PNEUMONIA"), "d", "STAFF_PORTAL")
    state = await _state(database)
    assert state["animal_status"] == "DIED" and state["death_cause"] == "LDTH_DISEASE"
    # One death only; a later event is accepted (it may have happened before) but flagged.
    with pytest.raises(G2PRegistryException):
        await service.append(event("DIED", 4, cause="LDTH_UNKNOWN"), "d", "STAFF_PORTAL")
    antibiotic = event("TREATED", 6, treatment="LTRT_ANTIBIOTIC", condition="LDIS_PNEUMONIA", vet_id=VET)
    late, _ = await service.append(antibiotic, "v", "STAFF_PORTAL")
    assert any("The animal died" in w for w in late.rule_warnings)
    assert (await _state(database))["animal_status"] == "DIED"
    async with database.connect() as conn:
        view = (await conn.execute(text(
            "SELECT animal_status, is_alive, sale_count, death_cause FROM lsr_rpt_animal WHERE animal_id = :id"),
            {"id": COW})).one()
        events = dict((await conn.execute(text(
            "SELECT activity_type, count(*) FROM lsr_rpt_event WHERE animal_id = :id GROUP BY 1"),
            {"id": COW})).all())
    assert tuple(view) == ("DIED", False, 1, "LDTH_DISEASE")
    assert events == {"VACCINATED": 1, "SOLD": 1, "DIED": 1, "TREATED": 1}


async def test_the_same_event_twice_on_one_day(service, clean, herd):
    await service.append(event("VACCINATED", 5, **VACCINATION), "v", "STAFF_PORTAL")
    assert await _code(service.append(event("VACCINATED", 5, **{**VACCINATION, "dose_number": 2}),
                                      "v", "STAFF_PORTAL")) == "ACT-ERR-011"
    await service.append(event("VACCINATED", 5, vaccine="LVAC_ANTHRAX", batch="A-1", vet_id=VET), "v", "STAFF_PORTAL")
    await service.append(event("VACCINATED", 2, **{**VACCINATION, "dose_number": 2}), "v", "STAFF_PORTAL")
    await service.append(event("TREATED", 4, treatment="LTRT_DEWORMING"), "f", "STAFF_PORTAL")
    assert await _code(service.append(event("TREATED", 4, treatment="LTRT_DEWORMING"), "f", "STAFF_PORTAL")) \
        == "ACT-ERR-011"


async def test_a_correction_replaces_the_vaccination(service, clean, herd, database):
    first, _ = await service.append(event("VACCINATED", 30, **VACCINATION), "v", "STAFF_PORTAL")
    fixed = await service.supersede(REG, first.activity_id, "batch re-entered", "v", "STAFF_PORTAL",
                                    payload={**first.payload, "vaccine": "LVAC_ANTHRAX", "batch": "ANTHRAX-2026-01"})
    assert fixed.payload["batch"] == "ANTHRAX-2026-01"
    state = await _state(database)
    assert state["vaccination_count"] == 1 and state["last_vaccine"] == "LVAC_ANTHRAX"


async def test_vaccination_coverage(service, clean, herd, database):
    await service.append(event("VACCINATED", 30, **VACCINATION), "v", "STAFF_PORTAL")
    async with database.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT vaccine, animals, vaccinated_animals, coverage_percent FROM lsr_rpt_vaccination_coverage "
            "WHERE area_code = 'ET040611' AND species = 'LSTK_CATTLE'"))).all()
    assert [tuple(r) for r in rows] == [("LVAC_LSD", 2, 1, 50.0)]
