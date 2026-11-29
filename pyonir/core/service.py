from typing import Generic

from ..types.common import AppCoT


class PyonirService(Generic[AppCoT]):
    """Base interface for Pyonir application services."""

    def __init__(self, pyonir_app: AppCoT):
        self._pyonir_app = pyonir_app

    @property
    def pyonir_app(self) -> AppCoT:
        """Return the application owning this service."""
        return self._pyonir_app

    @property
    def name(self) -> str:
        """Return the service name."""
        return type(self).__name__

    async def startup(self) -> None:
        """Initialize service resources."""

    async def shutdown(self) -> None:
        """Release service resources."""
