import logging
from datetime import date

from openg2p_registry_core.services import G2PRegisterDomainService

from ._validation import EMAIL, PHONE, as_date, invalid, joined

_logger = logging.getLogger("g2p-register-domain-service")


class G2PRegisterDomainServiceVeterinarian(G2PRegisterDomainService):
    """Checks that hold in every country: the date of birth in the past, contact details well formed."""

    async def validate_domain_attributes(self, records: list[dict]):
        for record in records:
            birth = as_date(record, "birth_date")
            if birth and birth >= date.today():
                invalid("birth_date must be in the past")
            email = str(record.get("email") or "").strip()
            if email and not EMAIL.match(email):
                invalid("email is not an email address")
            phone = str(record.get("mobile_number") or "").strip()
            if phone and not PHONE.match(phone):
                invalid("mobile_number is not a phone number")

    def construct_search_text(self, payload: dict, extra: list[str] = None) -> str:
        # The Vet ID (functional_record_id) is added by G2PRegister.
        return joined(payload, ["first_name", "middle_name", "last_name", "foundational_id", "license_number",
                                "mobile_number", "email", "cadre", "service_point_name",
                                "geo_lowest_level_value_id"], extra)

    def construct_record_name(self, payload: dict, extra: list[str] = None) -> str:
        return joined(payload, ["first_name", "middle_name", "last_name"], extra)
