"""Shared filesystem, routing and resolver behavior for Pyonir apps/plugins."""
from __future__ import annotations

import inspect
import textwrap
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Generic, Self, TypeVar, cast

from ..core.configs import EXTENSIONS, VIRTUAL_ROUTES_FILENAME
from ..utils import set_attr, load_env
from .common import PyonirT, AppCtx

if TYPE_CHECKING:
    from ..core.parser import PyonirFile

T = TypeVar("T")

class AppConfig:
    """Default Pyonir application configuration."""

    def __init__(self, path: str | Path, app_ctx: AppCtx = None, to_model: type[T] = None):
        from ..core.parser import PyonirFile
        from ..utils import dict_to_class, load_env
        path = Path(path)
        is_env = path.name.startswith('.')

        data = load_env(path) if is_env else \
        dict_to_class(PyonirFile(str(path), app_ctx=app_ctx, model=to_model).data)
        self.add(path.stem, data)

    def add(self, key: str, value: Any) -> None:
        """Adds a configuration value to the environment settings."""
        set_attr(self, key, value)



class EnvConfig(AppConfig):
    """Application configuration values loaded from environment variables.

    This class defines all required configuration fields for the application,
    including feature flags and database connection settings.
    """
    pyonir_security: object

    @classmethod
    def from_file(cls, path):
        return load_env(path, as_model=cls)


class PyonirBase(Generic[PyonirT]):
    """Concrete shared implementation; structurally satisfies PyonirProtocol."""

    pyonir_app: PyonirT | None = None
    ssg_in_progress = False
    # template_environment: PyonirTemplateEnvironment
    _app_dirpath: Path
    _plugin_dirpath: Path
    _name: str | None = None
    _endpoint: str | None = None
    _configs: AppConfig
    _resolvers: dict[str, Any] = {}
    _virtual_file: PyonirFile | None = None
    _is_plugin: bool = None


    # Application directory conventions
    backend_dirname: str = "backend"
    frontend_dirname: str = "frontend"
    contents_dirname: str = "contents"
    plugins_dirname: str = "plugins"
    themes_dirname: str = "themes"
    configs_dirname: str = "configs"
    templates_dirname: str = "templates"
    ssg_dirname: str = "static_site"
    data_dirname: str = "data_stores"
    uploads_thumbnail_dirname: str = "thumbnails"
    uploads_dirname: str = "uploads"
    public_assets_dirname: str = "public" # css, js compiled sources
    frontend_assets_dirname: str = "assets" # css, js source files
    api_dirname: str = "api"
    pages_dirname: str = "pages"
    logs_dirname: str = "logs"
    filters_dirname: str = "filters"
    generated_api_dirname: str = '@generated'

    @property
    def app_dirpath(self) -> Path | None:
        return self._app_dirpath if not self._is_plugin else self.pyonir_app.app_dirpath

    @property
    def plugin_dirpath(self) -> Path | None:
        return self._plugin_dirpath

    @property
    def name(self) -> str:
        return self._name or self._app_dirpath.name

    @property
    def configs(self) -> AppConfig:
        return self._configs

    @property
    def endpoint(self) -> str | None:
        return self._endpoint

    @property
    def app_ctx(self) -> tuple[str, str | None, Path, Path, Path]:
        return (self.name, self.endpoint, self.contents_dirpath,
                self.ssg_dirpath, self.datastore_dirpath)

    @property
    def public_assets_route(self) -> str:
        """Serves compiled css, javascript assets"""
        return f'/{self.public_assets_dirpath.name}'

    @property
    def api_route(self):
        return f"/{self.api_dirpath.name}"

    @property
    def request_paths(self) -> tuple[str | None, set[Path]]:
        return self.endpoint, {self.pages_dirpath, self.api_dirpath}

    @property
    def virtual_routes_filepath(self) -> Path | None:
        candidate = self.pages_dirpath / f'{VIRTUAL_ROUTES_FILENAME}{EXTENSIONS["file"]}'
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
        return self.app_dirpath / f"{self.name}_{self.data_dirname}"

    @property
    def frontend_assets_dirpath(self) -> Path:
        return self.frontend_dirpath / self.frontend_assets_dirname

    @property
    def public_assets_dirpath(self) -> Path:
        return self.frontend_dirpath / self.public_assets_dirname

    @property
    def ssg_dirpath(self) -> Path:
        return self.app_dirpath / self.ssg_dirname

    @property
    def logs_dirpath(self) -> Path:
        return self.app_dirpath / self.logs_dirname

    @property
    def backend_dirpath(self) -> Path:
        return self.app_dirpath / self.backend_dirname

    @property
    def contents_dirpath(self) -> Path:
        return self.app_dirpath / self.contents_dirname

    @property
    def template_filters_dirpath(self) -> Path:
        return self.backend_dirpath / self.filters_dirname

    @property
    def frontend_dirpath(self) -> Path:
        return self.app_dirpath / self.frontend_dirname

    @property
    def plugins_dirpath(self) -> Path:
        return self.app_dirpath / self.plugins_dirname

    @property
    def frontend_templates_dirpath(self) -> Path:
        return self.frontend_dirpath / self.templates_dirname

    @property
    def pages_dirpath(self) -> Path:
        return self.contents_dirpath / self.pages_dirname

    @property
    def api_dirpath(self) -> Path:
        return self.contents_dirpath / self.api_dirname

    @property
    def configs_dirpath(self) -> Path:
        return self.contents_dirpath / self.configs_dirname

    @property
    def uploads_dirpath(self) -> Path:
        return self.contents_dirpath / self.uploads_dirname

    def apply_globals(self, global_vars: dict = None):
        """Updates the jinja global variables dictionary"""
        if not global_vars: global_vars = {}
        te = self.template_environment if hasattr(self,'template_environment') else self.pyonir_app.template_environment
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
        output_path = base_output / self.generated_api_dirname
        if namespace:
            output_path = output_path / namespace
        endpoint = (self.endpoint or self.api_route).rstrip('/')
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

            filename = f'{slugify_filename(method_name)}{EXTENSIONS["file"]}'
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

    async def before_response(self, request: PyonirASGIRequest): ...

