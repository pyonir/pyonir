from __future__ import annotations

import inspect
import os
import sys
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

from ..plugin import PyonirPlugin, PyonirPluginManager
from ..types.base import AppConfig, EnvConfig, PyonirBase
from ..types.common import AppRequestPaths
from ..utils import get_attr, merge_dict
from .configs import LOCAL_ENV
from .query import QueryOptions

# Pyonir settings
PYONIR_DIRPATH = Path(os.path.dirname(__file__)).parent
PYONIR_JINJA_DIRPATH = os.path.join(PYONIR_DIRPATH,'templating', 'jinja')
PYONIR_JINJA_TEMPLATES_DIRPATH = os.path.join(PYONIR_JINJA_DIRPATH, "templates")
PYONIR_JINJA_EXTS_DIRPATH = os.path.join(PYONIR_JINJA_DIRPATH, "extensions")
PYONIR_JINJA_FILTERS_DIRPATH = os.path.join(PYONIR_JINJA_DIRPATH, "filters")
PYONIR_DOCS_DIRPATH = os.path.join(PYONIR_DIRPATH, "docs")


class Pyonir(PyonirBase):

    def __setattr__(self, name: str, value: Any) -> None:
        if isinstance(value, PyonirPlugin):
            self.plugin_manager.install(value)

        super().__setattr__(name, value)

    async def __call__(self, scope, receive, send):
        """Support as an ASGI callable application"""
        await self.server(scope, receive, send)

    def __init__(self, app_entrypoint: str | Path | None = None,
                 name: str | None = None,
                 frontend_dirname: Path | str | None = None,
                 configs: AppConfig | None = None,
                 **kwargs):
        """
        Initializes the Pyonir application context.
        :param app_entrypoint: application file initializing PyonirApp instance
        :param use_themes: toggle to use themes for frontend rendering
        :param salt: value to salt hashes and security tokens
        """
        from pyonir import __version__

        from ..core.context import set_current_app
        from ..server import PyonirASGIServer
        from ..services import (
            PyonirAuthService,
            PyonirDatabaseManager,
            PyonirMediaService,
        )
        from ..templating.environment import PyonirTemplateEnvironment
        from .parser import PyonirFile, parse_markdown
        set_current_app(self)


        PyonirFile._routes_dirname = self.pages_dirname
        PyonirFile.app = self
        self.frontend_dirname = str(frontend_dirname) if frontend_dirname is not None else self.frontend_dirname
        self.app_entrypoint: str = app_entrypoint # application main.py file or the initializing file
        self.version = __version__

        _app_entry_path = (
            Path(app_entrypoint).resolve()
            if app_entrypoint is not None
            else self._resolve_entrypoint()
        )

        self._app_dirpath = _app_entry_path.parent # application main.py file or the initializing file
        self._name = name or self._app_dirpath.name # directory name of application
        self._resolvers = {}
        self._renderers = {}
        self._endpoint = ''
        self.ssg_in_progress = False

        self._configs: AppConfig = AppConfig(self.contents_dirpath / "configs/app.md", app_ctx=self.app_ctx)
        self._env: EnvConfig = EnvConfig.from_file(self.app_dirpath / '.env')
        self.template_environment = PyonirTemplateEnvironment(self)
        self.server: PyonirASGIServer = PyonirASGIServer(self)
        self.plugin_manager: PyonirPluginManager = PyonirPluginManager(self)

        self.media_services: PyonirMediaService = PyonirMediaService(self)
        self.data_services: PyonirDatabaseManager = PyonirDatabaseManager(self)
        self.auth_services: PyonirAuthService = PyonirAuthService(self, **kwargs)

        self.install_renderer(self.template_environment.render_jinja, name='jinja')
        self.install_renderer(self.template_environment.render_python_string, name='pyformat')
        self.install_renderer(parse_markdown, name='md')
        self.server.install_routes()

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
        return self.env.APP_ENV == LOCAL_ENV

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
    def activated_plugins(self) -> frozenset[PyonirPlugin]:
        return frozenset(self.plugin_manager.activated_plugins)

    @property
    def use_themes(self) -> bool:
        return False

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
    def request_paths(self) -> AppRequestPaths:
        """Request will search for files in the assigned directories under the qualifying endpoint"""
        return self.endpoint, {self.pages_dirpath, self.api_dirpath}

    @property
    def renderers(self):
        return self._renderers

    @staticmethod
    def _resolve_entrypoint() -> Path:
        """Resolve the caller's application entry point."""

        frame = inspect.currentframe()

        try:
            # Skip the resolver and Pyonir.__init__.
            frame = frame.f_back.f_back

            if frame is not None:
                filepath = frame.f_globals.get("__file__")

                if filepath:
                    return Path(filepath).resolve()

            raise RuntimeError(
                "Unable to resolve application entry point. "
                "Specify app_entrypoint explicitly."
            )

        finally:
            del frame

    # SETUP
    def install_renderer(self, renderer: Callable, name: str | None = None):
        """Installs renderers for file parser"""
        name = name or renderer.__name__
        self._renderers[name] = renderer

    def install_plugin(self, plugin_cls: type[PyonirPlugin]):
        """Install custom plugin for application"""
        self.plugin_manager.install(plugin_cls)

    # RUNNERS
    def generate_static_website(self, exclude_routes: tuple = None):
        """Generates Static website"""
        import asyncio
        import time

        from ..core.context import set_current_app
        from ..core.parser import PyonirFile
        from ..core.query import query_fs
        from ..server import PyonirASGIRequest
        from ..utils import PrntColrs, copy_assets, create_file

        self.SSG_IN_PROGRESS = True
        count = 0
        set_current_app(self)
        try:
            asyncio.run(self.plugin_manager.activate())

            all_apps: list[PyonirBase] = [plgn for plgn in self.plugin_manager.activated_plugins if getattr(plgn, 'endpoint', None)]
            all_apps.append(self)
            sitemap_urls = []
            sitemap_path = os.path.join(self.ssg_dirpath, 'sitemap.xml')
            sitemap_template = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{xml_urls}</urlset>'
            query_options = QueryOptions(exclude_dirs=exclude_routes or ())
            ssg_req = PyonirASGIRequest(self)
            self.apply_globals({"status": 200})
            wildcard = self.virtual_routes_file.data.pop('*', {})
            ssg_req.process_file_annotations(wildcard)

            for app in all_apps:
                print(f"{PrntColrs.OKBLUE}Copy {app.name} theme static css, js files into ssg directory")
                app_wildcard = app.virtual_routes_file.data.pop('*', {})
                app_wildcard.update(wildcard)

                if app.public_assets_dirpath.exists():
                    copy_assets(str(app.public_assets_dirpath), str(self.ssg_dirpath / app.public_assets_route[1:]), ignore=exclude_routes)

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


        except Exception:
            raise

        self.SSG_IN_PROGRESS = False
        response = {"status": "COMPLETE", "msg": msg, "files": count}
        print(response)
        print(PrntColrs.RESET)
        return response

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
        /************** PYONIR ASGI APP SERVER RUNNING  ****************/
            - App Server: Granian
            - python version: {sys.version_info}
            - App env: {'DEV' if self.is_dev else 'PROD'}-{self.version}
            - App name: {self.name}
            - App domain: {self.domain}
            - App sock: {self.unix_socket_filepath}
        """)

        Granian(**options).serve()

    # RUNTIME
    async def before_response(self, pyonir_request: PyonirRequest):
        """Request method executed before server calls"""
        for active_plugin in self.plugin_manager.activated_plugins:
            await active_plugin.before_response(pyonir_request)

    async def startup(self):
        """ASGI lifespan.startup execution"""
        await self.plugin_manager.activate() # activates installed plugins

    async def shutdown(self):
        """ASGI lifespan.shutdown execution"""
        await self.plugin_manager.deactivate()