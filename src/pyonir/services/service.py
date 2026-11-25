import asyncio
from enum import Enum
from typing import TypeVar, Any, Generic, Tuple, Type, cast

from ..core.logging import configure_logging
from ..types.common import AppCoT

logger = configure_logging()



class ServiceState(str, Enum):
    INACTIVE = "inactive"
    STARTING = "starting"
    ACTIVE = "active"
    STOPPING = "stopping"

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

    async def run(self) -> None:
        """Execute the service during application runtime."""

    async def shutdown(self) -> None:
        """Release service resources."""


ServiceT = TypeVar(
    "ServiceT",
    bound=PyonirService[Any],
)

class PyonirServiceManager(Generic[AppCoT]):
    """Manage services throughout the Pyonir lifecycle."""

    def __init__(self, pyonir_app: AppCoT):
        self._pyonir_app = pyonir_app

        self._registry: list[
            type[PyonirService[AppCoT]]
        ] = []

        self._instances: dict[
            type[PyonirService[AppCoT]],
            PyonirService[AppCoT],
        ] = {}

        self._state = ServiceState.INACTIVE

    @property
    def pyonir_app(self) -> AppCoT:
        return self._pyonir_app

    @property
    def state(self) -> ServiceState:
        return self._state

    @property
    def is_active(self) -> bool:
        return self._state == ServiceState.ACTIVE

    @property
    def registered(self) -> tuple[
        type[PyonirService[AppCoT]], ...
    ]:
        """Return registered service classes."""
        return tuple(self._registry)

    @property
    def instances(self) -> tuple[Type[PyonirService[AppCoT]], ...]:
        """Return instantiated services."""
        return tuple(self._instances.values())

    def __len__(self) -> int:
        return len(self._registry)

    def __contains__(self, service: object) -> bool:
        return service in self._registry

    def install(
    self,
    service: type[PyonirService[AppCoT]] | PyonirService[AppCoT],
    ) -> None:
        """Register a service class or an existing instance."""

        if self._state != ServiceState.INACTIVE:
            raise RuntimeError(
                "Cannot install services during runtime"
            )

        if isinstance(service, PyonirService):
            service_class = type(service)

            if service.pyonir_app is not self._pyonir_app:
                raise ValueError("Service belongs to another application")

            existing = self._instances.get(service_class)

            if existing is not None and existing is not service:
                raise ValueError(
                    f"{service_class.__name__} is already installed"
                )

            self._instances[service_class] = service

        elif isinstance(service, type) and issubclass(
            service, PyonirService
        ):
            service_class = service

        else:
            raise TypeError("Service must inherit from PyonirService")

        if service_class not in self._registry:
            self._registry.append(service_class)

    def uninstall(
        self,
        service: type[PyonirService[AppCoT]],
    ) -> None:
        """Remove a registered service."""

        if self._state != ServiceState.INACTIVE:
            raise RuntimeError(
                "Cannot uninstall services during runtime"
            )

        if service in self._registry:
            self._registry.remove(service)

    def get(self, service: type[ServiceT]) -> ServiceT:
        """Retrieve a typed service instance."""

        try:
            return cast(ServiceT, self._instances[service])
        except KeyError:
            raise LookupError(
                f"Service {service.__name__} is not initialized"
            ) from None

    def is_installed(
        self,
        service: type[PyonirService[AppCoT]],
    ) -> bool:
        return service in self._registry

    async def activate(self) -> None:
        """Initialize services and start runtime tasks."""

        if self._state == ServiceState.ACTIVE:
            return

        if self._state != ServiceState.INACTIVE:
            raise RuntimeError(
                f"Cannot activate services while {self._state.value}"
            )

        self._state = ServiceState.STARTING

        try:
            # Initialize services in registration order.
            for service_class in self._registry:
                if service_class not in self._instances:
                    self._instances[service_class] = service_class(self._pyonir_app)
                await self._instances[service_class].startup()


            self._state = ServiceState.ACTIVE

        except BaseException:
            await self._cleanup()
            raise

    async def deactivate(self) -> None:
        """Stop all services and release their resources."""

        if self._state == ServiceState.INACTIVE:
            return

        if self._state != ServiceState.ACTIVE:
            raise RuntimeError(
                f"Cannot deactivate services while {self._state.value}"
            )

        await self._cleanup()

    async def _cleanup(self) -> None:
        """Internal shutdown and startup failure rollback."""

        self._state = ServiceState.STOPPING

        try:
            # Shut down services in reverse installation order.
            for service in reversed(
                tuple(self._instances.values())
            ):
                try:
                    await service.shutdown()
                except Exception:
                    logger.exception(
                        "Failed to shut down service %s",
                        service.name,
                    )

        finally:
            self._instances.clear()
            self._state = ServiceState.INACTIVE