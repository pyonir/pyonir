from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar, Protocol, runtime_checkable

from typing import Any, Callable, Protocol, runtime_checkable

from asgiref.typing import (
    ASGI3Application,
    ASGIReceiveCallable,
    ASGISendCallable,
    Scope,
    HTTPRequestEvent,
)


@runtime_checkable
class PyonirASGIServerProtocol(Protocol):
    """Structural interface for the Pyonir ASGI server."""

    # Fields
    _middleware_stack: ASGI3Application | None
    _middlewares: list[Any]
    _route_map: dict[str, Any]

    app: Any
    routes: list[Any]
    static_routes: list[Any]

    # Properties
    @property
    def stack(self) -> ASGI3Application: ...

    @property
    def pyonir_app(self) -> Any: ...

    @property
    def route_map(self) -> dict[str, Any]: ...

    # ASGI lifecycle
    async def __call__(
        self,
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None: ...

    async def _handle_lifespan(
        self,
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None: ...

    async def _handle_request(
        self,
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None: ...

    async def _handle_http(
        self,
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None: ...

    async def _handle_websocket(
        self,
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None: ...

    # Middleware
    def add_middleware(
        self,
        middleware: Callable[..., ASGI3Application],
        *args: Any,
        **kwargs: Any,
    ) -> None: ...

    def build_middleware_stack(
        self,
    ) -> ASGI3Application: ...

    # Routing
    def install_routes(self) -> None: ...

    def add_static_route(
        self,
        slug: str,
        directory: Path | str,
        name: str | None = None,
        security: dict | None = None,
    ) -> None: ...

    def add_route(
        self,
        *args: Any,
        **kwargs: Any,
    ) -> None: ...

    # Response
    async def send_response(
        self,
        *args: Any,
        **kwargs: Any,
    ) -> None: ...

@runtime_checkable
class PyonirProtocol(Protocol):
    """Public attributes and operations supported by a Pyonir application."""

    # PyonirBase constants
    VIRTUAL_ROUTES_FILENAME: ClassVar[str]
    EXTENSIONS: ClassVar[dict[str, str]]
    THUMBNAIL_DEFAULT: ClassVar[tuple[int, int]]
    PROTECTED_FILES: ClassVar[set[str]]
    IGNORE_FILES: ClassVar[set[str]]
    IGNORE_WITH_PREFIXES: ClassVar[tuple[str, ...]]
    PAGINATE_LIMIT: ClassVar[int]
    DATE_FORMAT: ClassVar[str]
    TIMEZONE: ClassVar[str]
    MEDIA_EXTENSIONS: ClassVar[set[str]]

    APPS_DIRNAME: ClassVar[str]
    BACKEND_DIRNAME: ClassVar[str]
    FRONTEND_DIRNAME: ClassVar[str]
    CONTENTS_DIRNAME: ClassVar[str]
    PLUGINS_DIRNAME: ClassVar[str]
    THEMES_DIRNAME: ClassVar[str]
    CONFIGS_DIRNAME: ClassVar[str]
    TEMPLATES_DIRNAME: ClassVar[str]
    SSG_DIRNAME: ClassVar[str]
    DATA_DIRNAME: ClassVar[str]
    UPLOADS_THUMBNAIL_DIRNAME: ClassVar[str]
    UPLOADS_DIRNAME: ClassVar[str]
    PUBLIC_ASSETS_DIRNAME: ClassVar[str]
    FRONTEND_ASSETS_DIRNAME: ClassVar[str]
    API_DIRNAME: ClassVar[str]
    PAGES_DIRNAME: ClassVar[str]
    LOGS_DIRNAME: ClassVar[str]
    FILTERS_DIRNAME: ClassVar[str]
    API_ROUTE: ClassVar[str]
    GENERATED_API_DIRNAME: ClassVar[str]
    HIDDEN_ROUTE_FILES_PREFIX: ClassVar[tuple[str, ...]]

    # Runtime flags / application state
    SSG_IN_PROGRESS: bool
    is_plugin: bool
    VERSION: str
    app_entrypoint: str | Path
    themes: Any | None  # PyonirThemes | None
    plugin_manager: Any  # PyonirPluginManager
    template_environment: Any  # PyonirTemplateEnvironment
    server: PyonirASGIServerProtocol  # PyonirASGIServer
    media_services: Any  # PyonirMediaService
    data_services: Any  # PyonirDatabaseService
    auth_services: Any  # PyonirAuthService
    services: Any # PyonirServiceManager

    # Common context and URL properties
    @property
    def use_themes(self) -> bool: ...

    @property
    def app_dirpath(self) -> Path: ...

    @property
    def name(self) -> str: ...

    @property
    def configs(self) -> Any: ...

    @property
    def endpoint(self) -> str | None: ...

    @property
    def app_ctx(self) -> tuple[str, str | None, Path, Path, Path]: ...

    @property
    def frontend_assets_route(self) -> str: ...

    @property
    def public_assets_route(self) -> str: ...

    @property
    def uploads_route(self) -> str: ...

    @property
    def request_paths(self) -> tuple[str | None, set[Path]]: ...

    @property
    def virtual_routes_filepath(self) -> Path | None: ...

    @property
    def virtual_routes_file(self) -> Any | None: ...  # PyonirFile | None

    # Common filesystem properties
    @property
    def datastore_dirpath(self) -> Path: ...

    @property
    def frontend_assets_dirpath(self) -> Path: ...

    @property
    def public_assets_dirpath(self) -> Path: ...

    @property
    def ssg_dirpath(self) -> Path: ...

    @property
    def logs_dirpath(self) -> Path: ...

    @property
    def backend_dirpath(self) -> Path: ...

    @property
    def contents_dirpath(self) -> Path: ...

    @property
    def template_filters_dirpath(self) -> Path: ...

    @property
    def frontend_dirpath(self) -> Path: ...

    @property
    def plugins_dirpath(self) -> Path: ...

    @property
    def frontend_templates_dirpath(self) -> Path: ...

    @property
    def pages_dirpath(self) -> Path: ...

    @property
    def api_dirpath(self) -> Path: ...

    @property
    def configs_dirpath(self) -> Path: ...

    @property
    def uploads_dirpath(self) -> Path: ...

    # Main Pyonir application properties
    @property
    def active_theme(self) -> Any | None: ...

    @property
    def session_key(self) -> str: ...

    @property
    def env(self) -> Any: ...  # EnvConfig

    @property
    def use_ssl(self) -> bool: ...

    @property
    def salt(self) -> str: ...

    @property
    def is_dev(self) -> bool: ...

    @property
    def host(self) -> str: ...

    @property
    def port(self) -> int: ...

    @property
    def protocol(self) -> str: ...

    @property
    def domain(self) -> str: ...

    @property
    def domain_url(self) -> str: ...

    @property
    def is_secure(self) -> bool: ...

    @property
    def activated_plugins(self) -> frozenset[Any]: ...  # BasePlugin

    @property
    def ssl_cert_file(self) -> Path: ...

    @property
    def ssl_key_file(self) -> Path: ...

    @property
    def nginx_config_filepath(self) -> Path: ...

    @property
    def unix_socket_filepath(self) -> Path: ...

    @property
    def app_account_dirpath(self) -> Path: ...

    @property
    def static_paths(self) -> set[tuple[str, Path]]: ...

    @property
    def renderers(self) -> dict[str, Callable[..., Any]]: ...

    # Inherited lifecycle, files and resolver operations
    def after_init(self, data: Any) -> None: ...

    async def on_request(self, request: Any) -> None: ...

    def parse_file(self, file_path: str | Path, model: Any = None) -> Any: ...  # PyonirFile

    def reload_resolver(self, module_path: str) -> Callable[..., Any] | None: ...

    def generate_resolvers(
        self,
        cls: Any,
        namespace: str = "",
        output_dirpath: str | Path | None = None,
    ) -> None: ...

    # Main application's public methods
    async def __call__(
        self,
        scope: Any,
        receive: Callable[..., Any],
        send: Callable[..., Any],
    ) -> None: ...

    def install_renderer(
        self,
        renderer: Callable[..., Any],
        name: str | None = None,
    ) -> None: ...

    def install_plugin(self, plugin_cls: type[Any]) -> None: ...  # type[BasePlugin]

    async def before_request(self, pyonir_request: Any) -> None: ...  # PyonirRequest

    def load_env(self, env_path: str | Path) -> None: ...

    def run(self, **server_options: Any) -> None: ...

    def generate_static_website(
        self,
        exclude_routes: tuple[str, ...] | None = None,
    ) -> dict[str, Any]: ...

