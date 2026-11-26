"""Shared filesystem, routing and resolver behavior for Pyonir apps/plugins."""
from __future__ import annotations

import inspect
import textwrap
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Generic


# from .common import AppCoT

from .common import AppCoT
if TYPE_CHECKING:
    from ..core.parser import PyonirFile


class PyonirBase(Generic[AppCoT]):
    """Concrete shared implementation; structurally satisfies PyonirProtocol."""

    VIRTUAL_ROUTES_FILENAME = ".virtual_routes"
    EXTENSIONS = {"file": ".md", "settings": ".json"}
    THUMBNAIL_DEFAULT = (230, 350)
    PROTECTED_FILES = {'.', '_', '<', '>', '(', ')', '$', '!', '._'}
    IGNORE_FILES = {'.vscode', '.vs', '.DS_Store', '__pycache__', '.git'}
    IGNORE_WITH_PREFIXES = ('.', '_', '<', '>', '(', ')', '$', '!', '._')
    PAGINATE_LIMIT = 6
    DATE_FORMAT = "%Y-%m-%d %I:%M:%S %p"
    TIMEZONE = "US/Eastern"
    MEDIA_EXTENSIONS = {
        '.mp3', '.wav', '.aac', '.flac', '.ogg', '.m4a', '.wma', '.aiff', '.alac',
        '.mp4', '.mov', '.avi', '.mkv', '.webm', '.flv', '.wmv', '.mpeg', '.mpg', '.3gp',
        '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.webp', '.svg', '.heic',
        '.raw', '.cr2', '.nef', '.orf', '.arw', '.dng',
        '.m3u', '.m3u8', '.pls', '.asx', '.m4v', '.ts',
    }
    SSG_IN_PROGRESS = False
    APPS_DIRNAME = 'apps'
    BACKEND_DIRNAME = 'backend'
    FRONTEND_DIRNAME = 'frontend'
    CONTENTS_DIRNAME = 'contents'
    PLUGINS_DIRNAME = 'plugins'
    THEMES_DIRNAME = 'themes'
    CONFIGS_DIRNAME = 'configs'
    TEMPLATES_DIRNAME = 'templates'
    SSG_DIRNAME = 'static_site'
    DATA_DIRNAME = 'data_stores'
    UPLOADS_THUMBNAIL_DIRNAME = 'thumbnails'
    UPLOADS_DIRNAME = 'uploads'
    PUBLIC_ASSETS_DIRNAME = 'public'
    FRONTEND_ASSETS_DIRNAME = 'static'
    API_DIRNAME = 'api'
    PAGES_DIRNAME = 'pages'
    LOGS_DIRNAME = 'logs'
    FILTERS_DIRNAME = 'filters'
    API_ROUTE = f'/{API_DIRNAME}'
    GENERATED_API_DIRNAME = '@generated'
    HIDDEN_ROUTE_FILES_PREFIX = ('_', '.')
    is_plugin = False
    pyonir_app: AppCoT | None = None

    _app_dirpath: Path
    _name: str
    _endpoint: str
    _configs: object
    _resolvers: dict[str, Any] = {}
    _virtual_file: PyonirFile | None = None

    @property
    def app_dirpath(self) -> Path:
        return self._app_dirpath

    @property
    def name(self) -> str:
        return self._name

    @property
    def configs(self) -> Any:
        return self._configs

    @property
    def endpoint(self) -> str | None:
        return getattr(self.configs, 'url', self._endpoint) if self.is_plugin else None

    @property
    def app_ctx(self) -> tuple[str, str | None, Path, Path, Path]:
        return (self.name, self.endpoint, self.contents_dirpath,
                self.ssg_dirpath, self.datastore_dirpath)

    @property
    def frontend_assets_route(self) -> str:
        return f'/{self.FRONTEND_ASSETS_DIRNAME}'

    @property
    def public_assets_route(self) -> str:
        return f'/{self.PUBLIC_ASSETS_DIRNAME}'

    @property
    def uploads_route(self) -> str:
        return f'/{self.UPLOADS_DIRNAME}'

    @property
    def request_paths(self) -> tuple[str | None, set[Path]]:
        return self.endpoint, {self.pages_dirpath, self.api_dirpath}

    @property
    def virtual_routes_filepath(self) -> Path | None:
        candidate = self.pages_dirpath / f'{self.VIRTUAL_ROUTES_FILENAME}{self.EXTENSIONS["file"]}'
        return candidate if candidate.is_file() else None

    @property
    def virtual_routes_file(self) -> PyonirFile | None:
        path = self.virtual_routes_filepath
        if path is None:
            self._virtual_file = None
            return None
        from ..core.parser import PyonirFile
        self._virtual_file = PyonirFile(path, app_ctx=self.app_ctx)
        return self._virtual_file if self._virtual_file.file_exists else None

    @property
    def datastore_dirpath(self) -> Path:
        return self.app_dirpath / self.DATA_DIRNAME

    @property
    def frontend_assets_dirpath(self) -> Path:
        return self.frontend_dirpath / self.FRONTEND_ASSETS_DIRNAME

    @property
    def public_assets_dirpath(self) -> Path:
        return self.frontend_dirpath / self.PUBLIC_ASSETS_DIRNAME

    @property
    def ssg_dirpath(self) -> Path:
        return self.app_dirpath / self.SSG_DIRNAME

    @property
    def logs_dirpath(self) -> Path:
        return self.app_dirpath / self.LOGS_DIRNAME

    @property
    def backend_dirpath(self) -> Path:
        return self.app_dirpath / self.BACKEND_DIRNAME

    @property
    def contents_dirpath(self) -> Path:
        return self.app_dirpath / self.CONTENTS_DIRNAME

    @property
    def template_filters_dirpath(self) -> Path:
        return self.backend_dirpath / self.FILTERS_DIRNAME

    @property
    def frontend_dirpath(self) -> Path:
        return self.app_dirpath / self.FRONTEND_DIRNAME

    @property
    def plugins_dirpath(self) -> Path:
        return self.app_dirpath / self.PLUGINS_DIRNAME

    @property
    def frontend_templates_dirpath(self) -> Path:
        return self.frontend_dirpath / self.TEMPLATES_DIRNAME

    @property
    def pages_dirpath(self) -> Path:
        return self.contents_dirpath / self.PAGES_DIRNAME

    @property
    def api_dirpath(self) -> Path:
        return self.contents_dirpath / self.API_DIRNAME

    @property
    def configs_dirpath(self) -> Path:
        return self.contents_dirpath / self.CONFIGS_DIRNAME

    @property
    def uploads_dirpath(self) -> Path:
        return self.contents_dirpath / self.UPLOADS_DIRNAME

    def apply_globals(self, global_vars: dict = None):
        """Updates the jinja global variables dictionary"""
        if not global_vars: global_vars = {}
        te = self.pyonir_app.template_environment if self.is_plugin else self.template_environment
        te.globals.update({**te.context, **global_vars})

    def parse_file(self, file_path: str | Path, model: Any = None) -> PyonirFile:
        """Parse a file using this application's context."""
        from ..core.parser import PyonirFile
        return PyonirFile(Path(file_path), app_ctx=self.app_ctx, model=model)

    def reload_resolver(self, module_path: str) -> Callable[..., Any] | None:
        """Resolve a registered attribute or import a resolver by dotted path."""
        from ..utils import get_attr, import_module
        if not module_path:
            return None
        module_path = module_path.replace('/', '.')
        resolved = get_attr(self, module_path)
        if resolved is not None:
            return resolved
        if '.' not in module_path:
            return None
        cls_path, meth_name = module_path.rsplit('.', 1)
        return import_module(cls_path, meth_name)

    def teardown(self):
        pass

    def generate_resolvers(
        self,
        cls: Any,
        namespace: str = '',
        output_dirpath: str | Path | None = None,
    ) -> None:
        """Generate Markdown API resolver definitions from a module or instance."""
        from ..utils import create_file, slugify_filename

        def process_docs(func: Callable[..., Any]) -> tuple[str, str]:
            docs = inspect.getdoc(func) or ''
            if '---' not in docs:
                return '', docs
            sections = docs.split('---', 2)
            if len(sections) < 3:
                return '', docs
            return sections[1].strip(), (sections[0] + sections[2]).strip()

        if inspect.ismodule(cls):
            name = cls.__name__
            endpoint_methods = [
                method_name for method_name, obj in inspect.getmembers(cls, inspect.isfunction)
                if obj.__module__ == name
            ]
            def call_path(method_name: str) -> str:
                return '.'.join(filter(None, (namespace, name, method_name)))
        else:
            name = type(cls).__name__
            endpoint_methods = [
                method_name for method_name in dir(cls)
                if not method_name.startswith('_')
                and callable(getattr(cls, method_name, None))
            ]
            def call_path(method_name: str) -> str:
                return '.'.join(filter(None, (namespace, method_name)))

        base_output = Path(output_dirpath) if output_dirpath is not None else self.api_dirpath
        output_path = base_output / self.GENERATED_API_DIRNAME
        if namespace:
            output_path = output_path / namespace
        endpoint = (self.endpoint or self.API_ROUTE).rstrip('/')
        print(f'Generating {name} API endpoint {endpoint} definitions for:')

        for method_name in endpoint_methods:
            method = getattr(cls, method_name)
            router_data = getattr(method, '_generate_file', None)
            if router_data is not None:
                meta, docs, *_ = router_data
            else:
                meta, docs = process_docs(method)
            if not meta:
                continue

            filename = f'{slugify_filename(method_name)}{self.EXTENSIONS["file"]}'
            target = output_path / filename
            metadata = textwrap.dedent(meta).replace(
                '{method_import_path}', call_path(method_name)
            ).strip()
            content = textwrap.dedent('''\
                generated_on: {generated_date}
                {meta}
                ===
                {docs}
            ''').format(
                generated_date=datetime.now(), meta=metadata,
                docs=textwrap.dedent(docs or '').strip(),
            ).strip()
            # The framework's create_file helper may expect str paths.
            create_file(str(target), content)
            url_parts = '/'.join(filter(None, (namespace.strip('/'), target.stem)))
            print(f'\t{method_name} at {endpoint}/{url_parts}')

    async def startup(self):
        print(f"Application: {self.name} started")

    async def shutdown(self):
        print(f"Application: {self.name} stopping")

    async def before_request(self, request: PyonirASGIRequest): ...

