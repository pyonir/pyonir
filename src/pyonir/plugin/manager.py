from enum import Enum
from typing import TypeVar, Any, Generic, Tuple, Type, cast

from ..core.logging import configure_logging
from .base import PyonirPlugin
from ..types.common import AppCoT

logger = configure_logging()

class PluginState(str, Enum):
    INACTIVE = "inactive"
    STARTING = "starting"
    ACTIVE = "active"
    FAILED = "failed"
    STOPPING = "stopping"


PluginT = TypeVar(
    "PluginT",
    bound=PyonirPlugin[Any],
)

class PyonirPluginManager(Generic[AppCoT]):
    """Manage services throughout the Pyonir lifecycle."""

    def __init__(self, pyonir_app: AppCoT):
        self._pyonir_app = pyonir_app

        self._registry: list[
            type[PyonirPlugin[AppCoT]]
        ] = []

        self._instances: dict[
            type[PyonirPlugin[AppCoT]],
            PyonirPlugin[AppCoT],
        ] = {}

        self._state = PluginState.INACTIVE

    @property
    def pyonir_app(self) -> AppCoT:
        return self._pyonir_app

    @property
    def state(self) -> PluginState:
        return self._state

    @property
    def is_active(self) -> bool:
        return self._state == PluginState.ACTIVE

    @property
    def registered(self) -> tuple[
        type[PyonirPlugin[AppCoT]], ...
    ]:
        """Return registered service classes."""
        return tuple(self._registry)

    @property
    def instances(self) -> tuple[Type[PyonirPlugin[AppCoT]], ...]:
        """Return instantiated services."""
        return tuple(self._instances.values())

    @property
    def activated_plugins(self):
        return self.instances

    def __len__(self) -> int:
        return len(self._registry)

    def __contains__(self, service: object) -> bool:
        return service in self._registry

    def install(
    self,
    service: type[PyonirPlugin[AppCoT]] | PyonirPlugin[AppCoT],
    ) -> None:
        """Register a service class or an existing instance."""

        if self._state != PluginState.INACTIVE:
            raise RuntimeError(
                "Cannot install services during runtime"
            )

        if isinstance(service, PyonirPlugin):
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
            service, PyonirPlugin
        ):
            service_class = service

        else:
            raise TypeError("Service must inherit from PyonirPlugin")

        if service_class not in self._registry:
            self._registry.append(service_class)

    def uninstall(
        self,
        service: type[PyonirPlugin[AppCoT]],
    ) -> None:
        """Remove a registered service."""

        if self._state != PluginState.INACTIVE:
            raise RuntimeError(
                "Cannot uninstall services during runtime"
            )

        if service in self._registry:
            self._registry.remove(service)

    def get(self, plugin: type[PluginT] | str) -> PluginT | None:
        """Retrieve a typed plugin instance."""
        if isinstance(plugin, str):
            for instance in self._instances.values():
                if plugin in (instance.name, type(instance).__name__):
                    return instance
            return None
            # raise LookupError(
            #     f"Plugin '{plugin}' is not initialized"
            # )
        try:
            return cast(PluginT, self._instances[plugin])
        except KeyError:
            raise LookupError(
                f"Service {plugin.__name__} is not initialized"
            ) from None

    def is_installed(
        self,
        service: type[PyonirPlugin[AppCoT]],
    ) -> bool:
        return service in self._registry

    async def activate(self) -> None:
        """Initialize services and start runtime tasks."""

        if self._state == PluginState.ACTIVE:
            return

        if self._state != PluginState.INACTIVE:
            raise RuntimeError(
                f"Cannot activate services while {self._state.value}"
            )

        self._state = PluginState.STARTING

        try:
            # Initialize services in registration order.
            for service_class in self._registry:
                if service_class not in self._instances:
                    self._instances[service_class] = service_class(self._pyonir_app)
                await self._instances[service_class].startup()



        except BaseException:
            self._state = PluginState.FAILED
            raise
            # await self._cleanup()
        self._state = PluginState.ACTIVE

    async def deactivate(self) -> None:
        """Stop all services and release their resources."""

        if self._state == PluginState.INACTIVE:
            return

        if self._state != PluginState.ACTIVE:
            raise RuntimeError(
                f"Cannot deactivate services while {self._state.value}"
            )

        await self._cleanup()

    async def _cleanup(self) -> None:
        """Internal shutdown and startup failure rollback."""

        self._state = PluginState.STOPPING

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
            self._state = PluginState.INACTIVE

