"""LivestockEvent domain rules: the per-animal context, the checks the rule
language cannot express, the projection (each animal's current state) and the
sample events.

Declarations (context fields, subject, UI hints, search fields, the DCI state
record) and the plausibility warnings are configuration:
meta_data/activity-config/LivestockEvent.json.
"""

import logging
from datetime import date
from typing import Any

from openg2p_fastapi_common.context import dbengine
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.services import G2PActivityDomainService, SampleStep
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from . import livestock_event_samples

_logger = logging.getLogger("livestock-event-domain-service")

# An animal's status, from its events.
ACTIVE, SOLD, DIED = "ACTIVE", "SOLD", "DIED"


def _date(value):
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _blocked(message: str) -> None:
    raise G2PRegistryException(code=G2PRegistryErrorCodes.ACTIVITY_PAYLOAD_INVALID.value[1], message=message)


def _text(payload: dict, key: str) -> str:
    return str(payload.get(key) or "").strip()


class G2PActivityDomainServiceLivestockEvent(G2PActivityDomainService):

    # --------------------------------------------------------------- context

    def build_context(self, activity_type, subject_type, subject_id, payload):
        """One context per animal: every event of an animal is in it, whoever owns the animal."""
        animal_id = _text(payload, "animal_id")
        if not animal_id:
            return None
        return {
            "context_key": animal_id,
            "context_type": "ANIMAL",
            "subject_type": subject_type or self.subject_type or "ANIMAL_ID",
            "subject_id": subject_id or animal_id,
            "attributes": {"animal_id": animal_id},
        }

    # ---------------------------------------------------------------- checks

    def validate(self, activity_type: str, payload: dict[str, Any], context_activities: list) -> list[str]:
        """The configured rules, then the checks that read several fields or the animal's other events."""
        warnings = list(super().validate(activity_type, payload, context_activities) or [])

        vet, external_vet = _text(payload, "vet_id"), _text(payload, "vet_external_id")
        if vet and external_vet:
            _blocked("Name the vet once: vet_id (this registry) or vet_external_id (another system), not both")
        if activity_type == "VACCINATED" and not (vet or external_vet):
            _blocked("A vaccination names the vet who gave it: vet_id or vet_external_id")
        if activity_type == "BORN" and _text(payload, "dam_id") and _text(payload, "dam_id") == _text(
                payload, "animal_id"):
            _blocked("An animal cannot be its own mother (dam_id)")
        if activity_type == "SOLD" and _text(payload, "buyer_farmer_id") and _text(
                payload, "buyer_farmer_id") == _text(payload, "farmer_id"):
            _blocked("The buyer is the seller: buyer_farmer_id is the farmer_id")

        # A death ends the animal's events. An event recorded after it is not
        # refused (a vaccination given before the death may be entered later),
        # but it is flagged; the death itself is corrected by superseding it.
        if activity_type != "DIED":
            for activity in context_activities:
                if activity.activity_type == "DIED":
                    died = activity.occurred_at.date() if activity.occurred_at else None
                    warnings.append(f"The animal died{f' on {died}' if died else ''}: "
                                    "check that this event happened before")
                    break
        return warnings

    # ------------------------------------------------------------ projection

    def project(self, context, activities: list) -> dict[str, Any]:
        row: dict[str, Any] = {
            "animal_id": (context.attributes or {}).get("animal_id") or context.context_key,
            "animal_status": ACTIVE,
            "is_vaccinated": False,
            "vaccination_count": 0,
            "treatment_count": 0,
            "sale_count": 0,
        }
        latest_type = None
        for activity in activities:  # oldest first; later activities win
            payload = activity.payload or {}
            day = activity.occurred_at.date() if activity.occurred_at else None
            latest_type = activity.activity_type
            if payload.get("farmer_id"):
                row["farmer_id"] = payload.get("farmer_id")
                row["fayda_fan"] = payload.get("fayda_fan")
            if activity.activity_type == "BORN":
                row["born_on"] = day
                row["dam_id"] = payload.get("dam_id")
            elif activity.activity_type == "VACCINATED":
                row["vaccination_count"] += 1
                row["is_vaccinated"] = True
                if day and (row.get("last_vaccinated_on") is None or day >= row["last_vaccinated_on"]):
                    row["last_vaccinated_on"] = day
                    row["last_vaccine"] = payload.get("vaccine")
                    row["next_vaccination_due"] = _date(payload.get("next_due_date"))
            elif activity.activity_type == "TREATED":
                row["treatment_count"] += 1
                if day and (row.get("last_treated_on") is None or day >= row["last_treated_on"]):
                    row["last_treated_on"] = day
                    row["last_treatment"] = payload.get("treatment")
                    row["last_condition"] = payload.get("condition")
                withdrawal = _date(payload.get("withdrawal_until"))
                if withdrawal and (row.get("withdrawal_until") is None or withdrawal > row["withdrawal_until"]):
                    row["withdrawal_until"] = withdrawal
            elif activity.activity_type == "SOLD":
                row["sale_count"] += 1
                if day and (row.get("last_sold_on") is None or day >= row["last_sold_on"]):
                    row["last_sold_on"] = day
                    row["last_buyer_type"] = payload.get("buyer_type")
            elif activity.activity_type == "DIED":
                row["died_on"] = day
                row["death_cause"] = payload.get("cause")
        if row.get("died_on"):
            row["animal_status"] = DIED
        elif latest_type == "SOLD":
            row["animal_status"] = SOLD
        return row

    # ---------------------------------------------------------- sample data

    async def sample_activities(self, register) -> list[SampleStep]:
        """Sample events for the sample animals db-seed loaded (see ``livestock_event_samples``).

        Asked for only when sample events are switched on, so no sample animals
        is an error, not "nothing to load": the install-time samples Job then
        fails with the reason.
        """
        try:
            async with async_sessionmaker(dbengine.get())() as session:
                animals = (await session.execute(text(
                    "SELECT functional_record_id, species, sex, date_of_birth, acquisition, dam_id, "
                    "owner_farmer_id, owner_national_id, geo_lowest_level_value_id "
                    "FROM g2p_register_animals WHERE created_by = 'seeder' AND record_status = 'ACTIVE' "
                    "AND functional_record_id IS NOT NULL ORDER BY functional_record_id"
                ))).all()
                vets = (await session.execute(text(
                    "SELECT functional_record_id, geo_lowest_level_value_id FROM g2p_register_veterinarians "
                    "WHERE created_by = 'seeder' AND record_status = 'ACTIVE' AND functional_record_id IS NOT NULL "
                    "ORDER BY functional_record_id"
                ))).all()
        except Exception as error:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.UNEXPECTED_ERROR.value[1],
                message=f"Could not read the Animal and Veterinarian registers: {type(error).__name__}",
            ) from error
        if not animals:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1],
                message="No sample animals in the Animal register: turn on Load Sample Data "
                        "(registry.dbSeed.loadSampleData)",
            )
        return livestock_event_samples.build_steps(
            [livestock_event_samples.SampleAnimal(*row) for row in animals], [tuple(row) for row in vets])
