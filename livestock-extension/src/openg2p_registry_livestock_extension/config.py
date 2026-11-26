from openg2p_registry_core.config import Settings as CoreSettings
from pydantic_settings import SettingsConfigDict

from . import __version__


class Settings(CoreSettings):
    model_config = SettingsConfigDict(env_prefix="registry_extensions_", env_file=".env", extra="allow")

    openapi_title: str = "OpenG2P Livestock Registry"
    openapi_description: str = """
        Livestock Registry: the animals and their owners, the veterinarians who
        serve them, and each animal's births, vaccinations, treatments, sales
        and deaths.
        """
    openapi_version: str = __version__
