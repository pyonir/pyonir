from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional, Generator, List, Callable, Tuple, Any, Type

from .context import set_current_app
from .query import QueryOptions
# from ..types import PyonirProtocol
from ..types.common import AppRequestPaths
from ..plugins import PyonirPluginManager
from ..types.base import PyonirBase
from ..utils import get_attr, load_env, merge_dict

# Pyonir settings
root = Path(os.path.dirname(__file__)).parent
PYONIR_DIRPATH = root
PYONIR_JINJA_DIRPATH = os.path.join(PYONIR_DIRPATH,'templating', 'jinja')
PYONIR_JINJA_TEMPLATES_DIRPATH = os.path.join(PYONIR_JINJA_DIRPATH, "templates")
PYONIR_JINJA_EXTS_DIRPATH = os.path.join(PYONIR_JINJA_DIRPATH, "extensions")
PYONIR_JINJA_FILTERS_DIRPATH = os.path.join(PYONIR_JINJA_DIRPATH, "filters")

PYONIR_DOCS_DIRPATH = os.path.join(PYONIR_DIRPATH, "docs")


class Pyonir(PyonirBase):

    def __setattr__(self, name: str, value: Any) -> None:
        from ..services import PyonirService
        from ..services.service import PyonirServiceManager
        if isinstance(value, PyonirService):
            manager: PyonirServiceManager = self.__dict__.get("services")

            if manager is None:
                raise RuntimeError(
                    "Service manager has not been initialized"
                )
            manager.install(value)

        super().__setattr__(name, value)

    def __init__(self, app_entrypoint: str | Path,
                 name: str | None = None,
                 use_themes: bool = None):
        """
        Initializes the Pyonir application context.
        :param app_entrypoint: application file initializing PyonirApp instance
        :param use_themes: toggle to use themes for frontend rendering
        :param salt: value to salt hashes and security tokens
        """
        from pyonir import __version__
        from .parser import parse_markdown, PyonirFile
        from ..templating import PyonirTemplateEnvironment, PyonirThemes
        from ..server import PyonirASGIServer
        from ..services import PyonirAuthService, PyonirDatabaseService, PyonirMediaService, PyonirService
        from ..services.service import PyonirServiceManager


        PyonirFile._routes_dirname = self.PAGES_DIRNAME
        PyonirFile.app = self
        _app_entry_path = Path(app_entrypoint)
        self._app_dirpath = _app_entry_path.parent # application main.py file or the initializing file
        self._name = name or self._app_dirpath.name # directory name of application
        self._resolvers = {}
        self._renderers = {}
        self._configs: object = None
        self._env: EnvConfig = load_env(os.path.join(self.app_dirpath, '.env'))
        self._static_paths = set()

        self.VERSION = __version__
        self.app_entrypoint: str = app_entrypoint # application main.py file or the initializing file
        self.themes: PyonirThemes | None = None # application themes
        self.plugin_manager: PyonirPluginManager = PyonirPluginManager(self)
        self.use_themes = use_themes or getattr(self.env, 'USE_THEMES', False)
        """Serve frontend files from the frontend directory for HTML requests"""
        self.template_environment = PyonirTemplateEnvironment(self)
        """Templating manager"""
        self.services = PyonirServiceManager(self)
        self.server: PyonirASGIServer = PyonirASGIServer(self)
        """ASGI server"""
        self.media_services: PyonirMediaService = PyonirMediaService(self)
        self.data_services: PyonirDatabaseService = PyonirDatabaseService(self)
        self.auth_services: PyonirAuthService = PyonirAuthService(self)

        self.install_renderer(self.template_environment.render_jinja, name='jinja')
        self.install_renderer(self.template_environment.render_python_string, name='pyformat')
        self.install_renderer(parse_markdown, name='md')
        self.server.install_routes()

    async def __call__(self, scope, receive, send):
        """Support as an ASGI callable application"""
        await self.server(scope, receive, send)

    @property
    def active_theme(self):
        return self.themes.active_theme if self.themes else None

    @property
    def session_key(self) -> str:
        return f"{self.name}_session"

    @property
    def env(self) -> EnvConfig: return self._env

    @property
    def use_ssl(self) -> bool: return get_attr(self.env, 'app.use_ssl',  False)

    @property
    def salt(self) -> str: return get_attr(self.env, 'app.salt')

    @property
    def is_dev(self) -> bool:
        return getattr(self.env, 'APP_ENV') == 'LOCAL' and not self.SSG_IN_PROGRESS

    @property
    def host(self) -> str:
        return '0.0.0.0'

    @property
    def port(self) -> int:
        return int(get_attr(self.env, 'app.port', 5000))

    @property
    def protocol(self) -> str: return 'https' if self.use_ssl else 'http'

    @property
    def domain(self) -> str:
        """Returns the application's domain or host address."""
        default_domain = self.host if get_attr(self.env, 'app.use_uds', None) else f"{self.host}:{self.port}"
        return get_attr(self.env, 'app.domain', default_domain)

    @property
    def domain_url(self) -> str:
        """Returns the application's fully qualified URL."""
        return f"{self.protocol}://{self.domain}"

    @property
    def is_secure(self) -> bool:
        """Check if the application is configured to use SSL"""
        has_ssl_files = os.path.exists(self.ssl_cert_file) and os.path.exists(self.ssl_key_file)
        return has_ssl_files and self.use_ssl

    @property
    def activated_plugins(self) -> frozenset[PyonirBase]:
        return frozenset(self.plugin_manager.activated_plugins)

    # FILES
    @property
    def ssl_cert_file(self) -> Path:
        """Path to the SSL certificate file for the application"""
        return Path(os.path.join(self.app_dirpath, "server.crt"))

    @property
    def ssl_key_file(self) -> Path:
        """Path to the SSL key file for the application"""
        return Path(os.path.join(self.app_dirpath, "server.key"))

    @property
    def nginx_config_filepath(self):
        default = os.path.join(self.app_dirpath, self.name + '.conf')
        if self.is_dev: return default
        return get_attr(self.env, 'app.nginx_conf_dirpath') or default

    @property
    def unix_socket_filepath(self):
        """WSGI socket file reference"""
        default = os.path.join(self.app_dirpath, self.name+'.sock')
        return get_attr(self.env, 'app.unix_socket_dirpath') or default

    # DIRECTORIES
    @property
    def app_account_dirpath(self) -> str:
        """Parent directory location for applications"""
        return os.path.dirname(self.app_dirpath)

    @property
    def datastore_dirpath(self) -> Path:
        """Directory path for file system data storage is one level above the application directory
        and labeled as {appname}_data_stores"""
        default = os.path.join(self.app_account_dirpath, f"{self.name}_{self.DATA_DIRNAME}")
        return Path(get_attr(self.env, 'app.datastore_dirpath') or default)

    @property
    def frontend_assets_dirpath(self) -> str:
        """Directory location for template related assets"""
        theme_assets_dirpath = self.themes.active_theme.static_dirpath if self.themes and self.themes.active_theme else None
        return theme_assets_dirpath or os.path.join(self.frontend_dirpath, self.FRONTEND_ASSETS_DIRNAME)

    @property
    def static_paths(self) -> set:
        """Set of all static file paths to be served by the application"""
        paths = {
            (self.public_assets_route, self.public_assets_dirpath),
            (self.frontend_assets_route, self.frontend_assets_dirpath),
            (self.uploads_route, self.uploads_dirpath)
        }
        return paths.union(self._static_paths) if self._static_paths else paths

    @property
    def request_paths(self) -> AppRequestPaths:
        """Request will search for files in the assigned directories under the qualifying endpoint"""
        return self.endpoint, {self.pages_dirpath, self.api_dirpath}

    @property
    def renderers(self):
        return self._renderers

    # SETUP
    def install_renderer(self, renderer: Callable, name: str | None = None):
        """Installs renderers for file parser"""
        name = name or renderer.__name__
        self._renderers[name] = renderer

    def install_service(self, service_cls: Type[PyonirService]):
        """Installs services"""
        self.services.install(service_cls)

    def install_plugin(self, plugin_cls: Type[PyonirBase]):
        """Install custom plugin for application"""
        self.plugin_manager.install_plugin(plugin_cls)

    # def configure_themes(self):
    #     """The Configures themes for application"""
    #
    #     from ..templating import PyonirThemes
    #
    #     themes_dir_path = os.path.join(self.frontend_dirpath, self.THEMES_DIRNAME)
    #     if not self.use_themes or not os.path.exists(themes_dir_path):
    #         print(f"Site is not configured to serve themes. {themes_dir_path} is not created or app isn't serving a frontend")
    #         return
    #
    #     self.themes = PyonirThemes(themes_dir_path)
    #     self.TemplateEnvironment.load_template_path(self.themes.themes_dirpath)
    #     for n, t in self.themes.available_themes.items():
    #         static_route = t.static_route or '/static'
    #         self.server.add_static_route(static_route, t.static_dirpath)

    # RUNTIME
    async def before_request(self, pyonir_request: 'PyonirRequest'):
        """Request method executed before server calls"""
        pass

    # def add_static_path(self, url: str, directory_path: str, route_name: str):
    #     self._static_paths.add((url, directory_path))

    def load_env(self, env_path: str):
        from ..utils import load_env
        self._env = load_env(env_path)

    # def load_function_from_path(self, module_path: str) -> Optional[Callable]:
    #     """Loads a function resolver from a module path"""
    #     app_ctx = list(filter(lambda p: p.name == module_path.split('.')[0], self.activated_plugins))
    #     app_ctx = app_ctx[0] if len(app_ctx) else self
    #     resolver = app_ctx.reload_resolver(module_path)
    #     return resolver or get_attr(app_ctx, module_path)

    # def load_static_path(self,url: str, path: str) -> None:
    #     """Loads a static file path into the application server"""
    #     if os.path.exists(path):
    #         self._static_paths.add((url, path))

    # def load_routes(self, routes: List[PyonirRoute], endpoint: str = '') -> None:
    #     """Loads a list of routes into the application server"""
    #     self.server.register_routes(routes, endpoint)

    # def apply_globals(self, global_vars: dict = None):
    #     """Updates the jinja global variables dictionary"""
    #     if not global_vars: global_vars = {}
    #     self.TemplateEnvironment.globals.update({**self.TemplateEnvironment.context, **global_vars})

    # def generate_nginx_config_file(self, template_path: str = None, context: dict = None) -> bool:
    #     """Generates Nginx configuration file for the application"""
    #     from pyonir.core.server import generate_nginx_conf
    #     return generate_nginx_conf(self)

    async def startup(self):
        """ASGI lifespan.startup execution"""
        await self.services.activate() # activates services
        self.plugin_manager.activate_plugins() # activates installed plugins

    def run(self, **server_options):
        """Starts the Granian ASGI server."""
        from granian import Granian
        from granian.constants import Interfaces
        static_routes = {
                pr.endpoint: pr.path
                for pr in self.server.static_routes or []
            }

        server_options = server_options or {}
        server_target = server_options.pop('target','')
        options = {
            "target": server_target,
            "address": self.host,
            "port": int(self.port),
            "interface": Interfaces.ASGI,
            "log_level": "info",
            "log_access": True,
            "log_enabled": True,
            "static_path_route": tuple(static_routes.keys()),
            "static_path_mount": tuple(
                path for path in static_routes.values()
            ),
        }

        options.update(server_options)
        print(f"""
        /************** ASGI APP SERVER RUNNING on {'DEV' if self.is_dev else 'PROD'} ****************/
            - App env: {self.VERSION}
            - App name: {self.name}
            - App domain: {self.domain}
            - App host: {self.host}
            - App port: {self.port}
            - App sock: {self.unix_socket_filepath}
            - App ssl_key: {self.ssl_key_file}
            - App ssl_cert: {self.ssl_cert_file}
            - App Server: Granian
            - NGINX config: {self.nginx_config_filepath}
            - System Version: {sys.version_info}
        """)

        Granian(**options).serve()



    def generate_static_website(self, exclude_routes: tuple = None):
        """Generates Static website"""
        import time
        from ..utils import create_file, copy_assets, PrntColrs
        from ..server import PyonirASGIRequest
        from ..core.parser import PyonirFile
        from ..core.query import query_fs
        from ..core.context import set_current_app

        self.SSG_IN_PROGRESS = True
        count = 0
        set_current_app(self)
        try:
            self.apply_globals({"status": 200})
            # self.services.activate()
            self.plugin_manager.activate_plugins()

            all_apps = [plgn for plgn, is_active in self.plugin_manager.activated_plugins if is_active and getattr(plgn, 'endpoint')]
            all_apps.append(self)
            sitemap_urls = []
            sitemap_path = os.path.join(self.ssg_dirpath, 'sitemap.xml')
            sitemap_template = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{xml_urls}</urlset>'
            query_options = QueryOptions(exclude_dirs=exclude_routes)
            ssg_req = PyonirASGIRequest(self)
            wildcard = self.virtual_routes_file.data.pop('*', {})
            ssg_req.process_file_annotations(wildcard)

            for app in all_apps:
                print(f"{PrntColrs.OKBLUE}Copy {app.name} theme static css, js files into ssg directory")
                app_wildcard = app.virtual_routes_file.data.pop('*', {})
                app_wildcard.update(wildcard)
                if hasattr(app, 'static_paths'):
                    for static_url, static_path in app.static_paths:
                        copy_assets(static_path, os.path.join(self.ssg_dirpath, os.path.join(self.ssg_dirpath, static_url[1:])), ignore=exclude_routes)

                print(f"{PrntColrs.OKCYAN}Generating {app.name} Static Pages")
                start_time = time.perf_counter()
                ssg_req.ctx_app = app
                # query all pages
                all_pages: Generator[PyonirFile] = query_fs(app.pages_dirpath,
                                                            app_ctx=app.app_ctx,
                                                            model='file',
                                                            options=query_options)

                for pgfile in all_pages:
                    if pgfile.is_virtual_route or pgfile.data.get('slug','').startswith(exclude_routes or tuple()):
                        continue
                    merge_dict(derived=app_wildcard, src=pgfile.data)
                    ssg_req.file_route = pgfile
                    ssg_req.scope = {"path": pgfile.data.get('url')}
                    ssg_req.process_file_annotations(pgfile.data)
                    count += pgfile.generate_static_file(ssg_req)
                    priority = 1.0 if pgfile.file_name == 'index' else 0.8
                    t = f"<url><loc>{self.protocol}://{self.domain}{pgfile.data.get('url')}</loc><priority>{priority}</priority></url>"
                    if priority == 1.0:
                        sitemap_urls.insert(0, t)
                    else:
                        sitemap_urls.append(t)

                end_time = time.perf_counter() - start_time
                ms = end_time * 1000
                count += 3
                msg = f"SSG generated {count} html/json files in {round(end_time, 2)} secs :  {round(ms, 2)} ms"
                print(f'\033[95m {msg}')

            # Compile sitemap
            create_file(sitemap_path, sitemap_template.format(protocol=self.protocol, domain=self.domain, xml_urls="\n".join(sitemap_urls)), False)


        except Exception as e:
            raise

        self.SSG_IN_PROGRESS = False
        response = {"status": "COMPLETE", "msg": msg, "files": count}
        print(response)
        print(PrntColrs.RESET)
        return response