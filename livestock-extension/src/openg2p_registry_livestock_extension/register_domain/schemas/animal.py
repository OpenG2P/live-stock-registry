from datetime import date
from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaAnimal:
    ear_tag_number: Optional[str] = None
    species: Optional[str] = None
    breed: Optional[str] = None
    breed_name: Optional[str] = None
    sex: Optional[str] = None
    date_of_birth: Optional[date] = None
    birth_date_estimated: Optional[bool] = None
    colour_markings: Optional[str] = None
    dam_id: Optional[str] = None
    acquisition: Optional[str] = None
    acquired_on: Optional[date] = None
    owner_farmer_id: Optional[str] = None
    owner_national_id: Optional[str] = None


class G2PRegisterSchemaAnimal(G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaAnimal):
    """The Animal register: location (where it is kept) fields, plus the animal's own."""


class G2PRegisterHistorySchemaAnimal(G2PRegisterHistorySchema, G2PGeoHistorySchema):
    """Animal history."""


class G2PIntakeFormSchemaAnimal(G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaAnimal):
    """The intake form that registers a new animal."""
