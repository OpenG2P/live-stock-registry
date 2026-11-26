from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PPersonHistorySchema,
    G2PPersonSchema,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaVeterinarian:
    cadre: Optional[str] = None
    license_number: Optional[str] = None
    employer_type: Optional[str] = None
    employer_name: Optional[str] = None
    service_point_name: Optional[str] = None
    mobile_number: Optional[str] = None
    email: Optional[str] = None


class G2PRegisterSchemaVeterinarian(G2PRegisterBaseSchema, G2PPersonSchema, G2PGeoSchema, G2PSchemaVeterinarian):
    """The Veterinarian register: person and location (the area served) fields, plus the vet's own."""


class G2PRegisterHistorySchemaVeterinarian(G2PRegisterHistorySchema, G2PPersonHistorySchema, G2PGeoHistorySchema):
    """Veterinarian history."""


class G2PIntakeFormSchemaVeterinarian(G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PPersonSchema, G2PGeoSchema,
                                      G2PSchemaVeterinarian):
    """The intake form that registers a veterinarian."""
