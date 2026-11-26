from openg2p_fastapi_common.service import BaseService
from openg2p_registry_core.interfaces import G2PIdGeneratorInterface, IdAffix
from openg2p_registry_core.models.g2p_register import G2PRegister


class G2PIdGeneratorService(BaseService, G2PIdGeneratorInterface):
    """Prefixes for generated functional IDs. The two entity registers mint IDs,
    each from its own pool in the ID generator (the register mnemonic in
    lowercase), with no prefix: an Animal ID is ten digits (pool ``animal``,
    e.g. ``4817203956``), a Vet ID eight (pool ``veterinarian``). The
    LivestockEvent activity register needs none.

    A country that wants a prefix sets it here; the lengths are the chart's
    ``registry.idgenerator.idGenerator.appConfig.idTypes.<pool>.idLength``.
    """

    def generate_prefix_suffix(self, g2p_register: G2PRegister, register_mnemonic: str) -> IdAffix:
        mnemonic = (register_mnemonic or "").lower()

        if mnemonic in ("animal", "veterinarian"):
            return IdAffix(prefix="", suffix="")

        return IdAffix(prefix="DEFAULT-", suffix="")
