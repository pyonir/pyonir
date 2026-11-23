from __future__ import annotations
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, TypeAlias


from pathlib import Path
from typing import Any, Callable, Protocol



# Routing

PagesPath: TypeAlias = str
APIPath: TypeAlias = str
RoutePath: TypeAlias = str

RouteFunction: TypeAlias = Callable[..., Any]
RouteMethods: TypeAlias = List[str]
RouteOptions: TypeAlias = Optional[Dict[str, Any]]

PyonirRoute: TypeAlias = Tuple[
    RoutePath,
    RouteFunction,
    RouteMethods,
    RouteOptions,
]

PyonirRouters: TypeAlias = List[
    Tuple[RoutePath, List[PyonirRoute]]
]


# Application

AppName: TypeAlias = str
ModuleName: TypeAlias = str
AppEndpoint: TypeAlias = str

AppPaths: TypeAlias = Set[str]
AppContentsPath: TypeAlias = str
AppSSGPath: TypeAlias = str
AppDataStorePath: TypeAlias = str

AppContextPaths: TypeAlias = Tuple[
    AppName,
    RoutePath,
    AppPaths,
]

AppCtx: TypeAlias = Tuple[
    ModuleName,
    RoutePath,
    AppContentsPath,
    AppSSGPath,
    AppDataStorePath,
]

AppRequestPaths: TypeAlias = Tuple[
    RoutePath,
    AppPaths,
]


class PyonirProtocol(Protocol):
    """Structural interface for a Pyonir application."""

    # Application identity
    name: str
    app_dirpath: Path
    app_entrypoint: str

    # Environment and configuration
    env: Any
    use_ssl: bool
    salt: str
    is_dev: bool
    host: str
    port: int
    protocol: str
    domain: str
    domain_url: str
    is_secure: bool
    session_key: str

    # SSL and server paths
    ssl_cert_file: Any
    ssl_key_file: Any
    nginx_config_filepath: Any
    unix_socket_filepath: Any

    # Application paths
    app_account_dirpath: Any
    datastore_dirpath: Any
    frontend_assets_dirpath: Any
    static_paths: Any
    request_paths: Any

    # Services
    auth_services: Any
    data_services: Any
    media_services: Any

    # Plugins
    plugin_manager: Any
    activated_plugins: Any

    # Rendering and themes
    active_theme: Any
    themes: Any
    use_themes: bool
    renderers: Any
    TemplateEnvironment: Any

    # Server
    server: Any

    # Constants / state
    VERSION: str
    SSG_IN_PROGRESS: bool

    # ASGI interface
    async def __call__(
        self,
        scope: Any,
        receive: Any,
        send: Any,
    ) -> Any: ...

    # Rendering
    def install_renderer(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    def configure_themes(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    # Plugins
    def install_plugin(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    # Request lifecycle
    def before_request(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    # Static assets and routes
    def add_static_path(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    def load_static_path(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    def load_routes(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    # Configuration
    def load_env(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    def load_function_from_path(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    def apply_globals(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    # Server operations
    def generate_nginx_config_file(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    def run(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...

    # Static site generation
    def generate_static_website(
        self, *args: Any, **kwargs: Any
    ) -> Any: ...
