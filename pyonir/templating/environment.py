from __future__ import annotations

import os
from functools import lru_cache

from jinja2 import Environment

from ..types.protocols import PyonirProtocol
from .jinja.include_once import IncludeOnce, AssetStorage


class PyonirTemplateEnvironment(Environment, IncludeOnce):

    def __init__(self, app: PyonirProtocol):
        if not os.path.exists(app.frontend_dirpath) and app.use_themes:
            raise ValueError(f"Frontend directory {app.frontend_dirpath} does not exist. Please ensure the frontend directory is set up correctly.")
        from jinja2 import ChoiceLoader, FileSystemLoader
        # from webassets.ext.jinja2 import AssetsExtension

        from ..core.app import (
            PYONIR_JINJA_FILTERS_DIRPATH,
            PYONIR_JINJA_TEMPLATES_DIRPATH,
        )
        from ..utils import import_package_modules
        from .jinja.component_renderer import ComponentRenderer

        # app_extensions = [AssetsExtension]
        jinja_template_paths = ChoiceLoader([
            FileSystemLoader(app.frontend_templates_dirpath),
            FileSystemLoader(PYONIR_JINJA_TEMPLATES_DIRPATH)])
        super().__init__(loader=jinja_template_paths)
        # Initialize IncludeOnce's asset cache and configuration.
        self._app = app
        IncludeOnce.__init__(
            self,
            cache_assets=not app.is_dev,
            output_dir=app.public_assets_dirpath,
            public_url=app.public_assets_route,
        )

        #  Custom filters
        sys_filters = import_package_modules(PYONIR_JINJA_FILTERS_DIRPATH)
        app_filters = import_package_modules(app.template_filters_dirpath)
        app_filters = {**sys_filters, **app_filters}
        self.filters.update(**app_filters)

        self.globals.update(
            include_once=self.include_once,
            render_includes=self.render_includes,
            component=ComponentRenderer(self)
        )


    @property
    def context(self):
        """General context used for templating engine"""
        template_globals = self.globals
        return {
        'site': self._app,
        'configs': self._app.configs,
        'url_for': self.url_for,
            **template_globals
        }

    def url_for(self, route_name: str):
        # from pyonir.server.request import PyonirRoute
        rmaps = self._app.server.route_map if self._app.server else {}
        route = rmaps.get(route_name)
        plgn = self._app.plugin_manager.get(route_name)
        ctx_root = plgn.endpoint if plgn else self._app.template_environment.globals["request"].ctx_app.endpoint
        path = route.path if route else ctx_root
        if not path:
            raise ValueError(f"Url endpoint for {route_name} is not a registered route.")
        return path

    def load_template_path(self, template_path: str, priority: bool = False):
        """Adds template path to file loader"""
        from jinja2 import FileSystemLoader
        app_loader = self.loader
        if not app_loader: return
        if priority:
            app_loader.loaders[0].searchpath.insert(0, template_path)
        else:
            self.loader.loaders.append(FileSystemLoader(template_path))

    def add_filter(self, filter: callable):
        name = filter.__name__
        print(f"Installing filter:{name}")
        self.filters.update({name: filter})

    @staticmethod
    def _render_template(template, context):
        storage = AssetStorage()

        context = dict(context)
        context["_asset_storage"] = storage
        storage.context = dict(context)

        return template.render(**context)

    def render(self, template_name, **context):
        template = self.get_template(template_name)
        return self._render_template(template, context)

    def render_jinja(self, jinja_str, context=None):

        template = self._compile_jinja(jinja_str)

        return self._render_template(
            template,
            context or {},
        )

    @lru_cache(maxsize=512)
    def _compile_jinja(self, jinja_str):
        return self.from_string(jinja_str)

    def render_python_string(self, string, context=None) -> str:
        """Formats python template string"""
        if not string: return string
        if not context: context = {}
        context.update(self.context)
        try:
            return string.format(**context)
        except (KeyError, AttributeError):
            # print('[render_pystring]', e, string)
            return string
