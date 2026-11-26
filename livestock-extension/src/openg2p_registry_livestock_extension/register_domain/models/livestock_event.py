"""The LivestockEvent activity register and its current state per animal.

One context per animal (the context key is the Animal ID); the animal is the
activity's subject, a record of this registry's Animal register. Each birth,
vaccination, treatment, sale and death is an append-only activity in that
context. The columns below are promoted from the payload so they can be
filtered, indexed, searched by partners and used by indicators; everything else
stays in the JSONB ``payload``, validated by the activity type's JSON Schema.

``farmer_id`` and ``fayda_fan`` are the owner (or keeper) when the event
happened: the Farmer Registry's Farmer ID and the owner's national ID. They are
the register's subject_id_fields, which link an event to a consent given by the
owner (meta_data/activity-config/LivestockEvent.json).
"""

from datetime import date

from openg2p_registry_core.models import G2PActivity, G2PActivityProjection, G2PGeo
from sqlalchemy import Boolean, Date, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column


class G2PActivityLivestockEvent(G2PActivity, G2PGeo):
    __tablename__ = "g2p_activity_livestock_event"
    __table_args__ = {"extend_existing": True}

    animal_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    farmer_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    fayda_fan: Mapped[str] = mapped_column(String, nullable=True, index=True)
    vaccine: Mapped[str] = mapped_column(String, nullable=True, index=True)  # LIVESTOCK_VACCINE
    treatment: Mapped[str] = mapped_column(String, nullable=True, index=True)  # LIVESTOCK_TREATMENT
    condition: Mapped[str] = mapped_column(String, nullable=True, index=True)  # LIVESTOCK_DISEASE
    vet_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    vet_external_id: Mapped[str] = mapped_column(String, nullable=True)
    buyer_type: Mapped[str] = mapped_column(String, nullable=True)  # LIVESTOCK_BUYER_TYPE
    price: Mapped[float] = mapped_column(Numeric(14, 2), nullable=True)
    cause: Mapped[str] = mapped_column(String, nullable=True)  # LIVESTOCK_DEATH_CAUSE

    def get_search_text_fields(self) -> list[str]:
        return [self.animal_id or "", self.farmer_id or "", self.vaccine or "", self.vet_id or ""]


class G2PActivityProjectionLivestockEvent(G2PActivityProjection):
    """An animal's current state from its events: alive, sold or died, its birth,
    its last vaccination and treatment, and its last sale."""

    __tablename__ = "g2p_activity_projection_livestock_event"
    __table_args__ = {"extend_existing": True}

    animal_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    # The owner on the latest event.
    farmer_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    fayda_fan: Mapped[str] = mapped_column(String, nullable=True)
    # ACTIVE, SOLD (the latest event is a sale) or DIED.
    animal_status: Mapped[str] = mapped_column(String, nullable=False, default="ACTIVE", index=True)
    born_on: Mapped[date] = mapped_column(Date, nullable=True)
    dam_id: Mapped[str] = mapped_column(String, nullable=True)
    is_vaccinated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    vaccination_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_vaccine: Mapped[str] = mapped_column(String, nullable=True, index=True)
    last_vaccinated_on: Mapped[date] = mapped_column(Date, nullable=True)
    next_vaccination_due: Mapped[date] = mapped_column(Date, nullable=True)
    treatment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_treatment: Mapped[str] = mapped_column(String, nullable=True)
    last_condition: Mapped[str] = mapped_column(String, nullable=True)
    last_treated_on: Mapped[date] = mapped_column(Date, nullable=True)
    withdrawal_until: Mapped[date] = mapped_column(Date, nullable=True)
    sale_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_sold_on: Mapped[date] = mapped_column(Date, nullable=True)
    last_buyer_type: Mapped[str] = mapped_column(String, nullable=True)
    died_on: Mapped[date] = mapped_column(Date, nullable=True)
    death_cause: Mapped[str] = mapped_column(String, nullable=True)
