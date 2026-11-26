# Schemas for the record (entity) registers. The LivestockEvent activity register
# has none: activity payloads are validated by each activity type's JSON Schema
# (meta_data/activity-metadata/10_g2p_activity_types.sql).
from .animal import G2PIntakeFormSchemaAnimal, G2PRegisterHistorySchemaAnimal, G2PRegisterSchemaAnimal
from .veterinarian import (
    G2PIntakeFormSchemaVeterinarian,
    G2PRegisterHistorySchemaVeterinarian,
    G2PRegisterSchemaVeterinarian,
)

__all__ = [
    "G2PIntakeFormSchemaAnimal",
    "G2PIntakeFormSchemaVeterinarian",
    "G2PRegisterHistorySchemaAnimal",
    "G2PRegisterHistorySchemaVeterinarian",
    "G2PRegisterSchemaAnimal",
    "G2PRegisterSchemaVeterinarian",
]
