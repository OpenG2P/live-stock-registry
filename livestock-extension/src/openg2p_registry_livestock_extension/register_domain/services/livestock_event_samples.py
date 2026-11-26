"""Sample events for a demo install, built from the sample animals and vets in the registers.

db-seed loads the sample animals (for Master Data's sample people: person
``ETH-IND-0007`` is farmer ``FR-0007``, as in the Farmer and Crop Sown
Registries) and the sample vets (the country pack's ``samples/veterinarians.json``)
as approved records before this runs. Then:

* every animal born in its owner's herd has its birth recorded, with its mother;
* every animal is vaccinated against its species' main disease by a vet of its
  area (every fifth by a vet known only to another system), most verified and
  some left for a supervisor; every second head of cattle also against anthrax;
* every third animal is dewormed;
* one animal is sold to another sample farmer (its change of owner is left to
  the Animal register's change request) and one dies;
* one vaccination is corrected (its batch re-entered), so a correction shows.

Dates are fixed and every sample carries an idempotency key, so a reinstall
records nothing twice. The codes used are the LIVESTOCK_* lists' codes, which
every country pack keeps (a country changes the labels, not these codes).
"""

from collections import namedtuple
from datetime import date, datetime, timedelta
from typing import Optional

from openg2p_registry_core.schemas.activity import ActivityInput
from openg2p_registry_core.services import SampleStep

REGISTER = "LivestockEvent"

SampleAnimal = namedtuple("SampleAnimal", "animal_id species sex date_of_birth acquisition dam_id owner_farmer_id "
                                          "owner_national_id area")

# Species -> the vaccine given to every sample animal of it.
VACCINES = {
    "LSTK_CATTLE": "LVAC_LSD",
    "LSTK_GOAT": "LVAC_PPR",
    "LSTK_SHEEP": "LVAC_PPR",
    "LSTK_CHICKEN": "LVAC_NEWCASTLE",
    "LSTK_CAMEL": "LVAC_CAMEL_POX",
    "LSTK_DONKEY": "LVAC_AHS",
    "LSTK_HORSE": "LVAC_AHS",
    "LSTK_MULE": "LVAC_AHS",
}
DEFAULT_VACCINE = "LVAC_ANTHRAX"
EXTERNAL_VET = "VET-ETH-00412"  # a vet known only to another system (a professional council)

CAMPAIGN_DAY = date(2026, 3, 10)
ANTHRAX_DAY = date(2026, 6, 15)
DEWORMING_DAY = date(2026, 7, 20)
DIED_DAY = date(2026, 8, 12)
SOLD_DAY = date(2026, 9, 5)


def _at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 9, 0, 0)


def _day(value) -> Optional[date]:
    if value in (None, ""):
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _batch(vaccine: str, day: date) -> str:
    return f"{vaccine.removeprefix('LVAC_')}-{day.year}-{day.month:02d}"


def build_steps(animals: list[SampleAnimal], vets: list[tuple[str, Optional[str]]]) -> list[SampleStep]:
    """Sample steps for ``animals``, ordered by Animal ID; ``vets`` are (Vet ID, area served)."""
    steps: list[SampleStep] = []
    animals = sorted(animals, key=lambda a: a.animal_id)
    vets_by_area: dict[str, list[str]] = {}
    for vet_id, area in sorted(vets):
        vets_by_area.setdefault(area or "", []).append(vet_id)
    any_vet = sorted(vet_id for vet_id, _ in vets)

    # The sale: the first animal that is not a chicken, to the next other farmer.
    sold = next((a for a in animals if a.species != "LSTK_CHICKEN"), None)
    buyer = next((a.owner_farmer_id for a in animals if sold and a.owner_farmer_id != sold.owner_farmer_id), None)
    # The death: the last chicken, else the last animal (never the one sold).
    died = next((a for a in reversed(animals) if a.species == "LSTK_CHICKEN"), None) or (
        animals[-1] if animals and animals[-1] is not sold else None)
    corrected = False

    for seq, animal in enumerate(animals, start=1):
        owner = {"farmer_id": animal.owner_farmer_id, "fayda_fan": animal.owner_national_id}
        where = {"geo_lowest_level_value_id": animal.area} if animal.area else {}
        local_vets = vets_by_area.get(animal.area or "") or any_vet
        vet = ({"vet_external_id": EXTERNAL_VET} if seq % 5 == 0 or not local_vets
               else {"vet_id": local_vets[seq % len(local_vets)]})

        def add(kind: str, day: date, number: int, verify: bool = False, **payload) -> SampleStep:
            step = SampleStep(ActivityInput(
                register_mnemonic=REGISTER, activity_type=kind, occurred_at=_at(day),
                idempotency_key=f"sample:{animal.animal_id}:{number}",
                payload={"animal_id": animal.animal_id, **owner, **where, **payload},
            ), verify=verify)
            steps.append(step)
            return step

        born = _day(animal.date_of_birth)
        if animal.acquisition == "LACQ_BORN_IN_HERD" and born:
            add("BORN", born, 1, **({"dam_id": animal.dam_id} if animal.dam_id else {}), litter_size=1)

        vaccine = VACCINES.get(animal.species, DEFAULT_VACCINE)
        first = add("VACCINATED", CAMPAIGN_DAY, 2, verify=seq % 4 != 0, vaccine=vaccine,
                    batch=_batch(vaccine, CAMPAIGN_DAY), dose_number=1,
                    next_due_date=(CAMPAIGN_DAY + timedelta(days=365)).isoformat(),
                    campaign=f"{CAMPAIGN_DAY.year} spring vaccination campaign", **vet)
        if not corrected:
            first.correction = {"reason": "Sample: batch number re-entered from the vaccination card",
                                "payload": {"batch": _batch(vaccine, CAMPAIGN_DAY) + "-B"}}
            corrected = True
        if animal.species == "LSTK_CATTLE" and seq % 2 == 0:
            add("VACCINATED", ANTHRAX_DAY, 3, verify=True, vaccine="LVAC_ANTHRAX",
                batch=_batch("LVAC_ANTHRAX", ANTHRAX_DAY), dose_number=1,
                next_due_date=(ANTHRAX_DAY + timedelta(days=365)).isoformat(), **vet)
        if seq % 3 == 0:
            add("TREATED", DEWORMING_DAY, 4, verify=True, condition="LDIS_INTERNAL_PARASITES",
                treatment="LTRT_DEWORMING", medicine="Albendazole", dose="10 ml",
                withdrawal_until=(DEWORMING_DAY + timedelta(days=14)).isoformat(),
                **({"vet_id": local_vets[0]} if local_vets else {}))
        if animal is died:
            disease = "LDIS_NEWCASTLE" if animal.species == "LSTK_CHICKEN" else "LDIS_PNEUMONIA"
            add("DIED", DIED_DAY, 5, cause="LDTH_DISEASE", condition=disease)
        if animal is sold and buyer:
            add("SOLD", SOLD_DAY, 6, buyer_type="LBUY_FARMER", buyer_farmer_id=buyer, price=18000,
                market_name="Village livestock market")
    return steps
