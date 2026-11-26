import logging
import re
from datetime import date

from openg2p_registry_core.services import G2PRegisterDomainService

from ._validation import as_date, invalid, joined

_logger = logging.getLogger("g2p-register-domain-service")

IDENTIFIER = re.compile(r"^[A-Za-z0-9-]{3,64}$")


def _label(code) -> str:
    """LSTK_CATTLE -> Cattle: a code without its list prefix, for a record name."""
    text = str(code or "").strip()
    if "_" in text:
        text = text.split("_", 1)[1]
    return text.replace("_", " ").capitalize()


class G2PRegisterDomainServiceAnimal(G2PRegisterDomainService):
    """Checks that hold in every country: dates in order, identifiers well formed,
    an animal is not its own mother."""

    async def validate_domain_attributes(self, records: list[dict]):
        today = date.today()
        for record in records:
            born = as_date(record, "date_of_birth")
            acquired = as_date(record, "acquired_on")
            if born and born > today:
                invalid("date_of_birth must not be in the future")
            if acquired and acquired > today:
                invalid("acquired_on must not be in the future")
            if born and acquired and acquired < born:
                invalid("acquired_on must not be before date_of_birth")
            for key in ("ear_tag_number", "dam_id", "owner_farmer_id", "owner_national_id"):
                value = str(record.get(key) or "").strip()
                if value and not IDENTIFIER.match(value):
                    invalid(f"{key} may hold only letters, digits and hyphens (3 to 64)")
            dam = str(record.get("dam_id") or "").strip()
            if dam and dam == str(record.get("functional_record_id") or "").strip():
                invalid("An animal cannot be its own mother (dam_id)")

    def construct_search_text(self, payload: dict, extra: list[str] = None) -> str:
        # The Animal ID (functional_record_id) is added by G2PRegister.
        return joined(payload, ["ear_tag_number", "owner_farmer_id", "owner_national_id", "species", "breed_name",
                                "colour_markings", "dam_id", "geo_lowest_level_value_id"], extra)

    def construct_record_name(self, payload: dict, extra: list[str] = None) -> str:
        """E.g. "Cattle TAG-0007-1", or without an ear tag "Cattle, female, born 2021-04-02"."""
        species = _label(payload.get("species")) or "Animal"
        tag = str(payload.get("ear_tag_number") or "").strip()
        if tag:
            return f"{species} {tag}"
        parts = [species]
        if payload.get("sex"):
            parts.append(_label(payload.get("sex")).lower())
        born = payload.get("date_of_birth")
        if born:
            parts.append(f"born {str(born)[:10]}")
        return ", ".join(parts)
