from __future__ import annotations

import os

from jinja2 import Environment

from ..types.protocols import PyonirProtocol


class PyonirTemplateEnvironment(Environment):

    def __init__(self, app: PyonirProtocol):
        if not os.path.exists(app.frontend_dirpath) and app.use_themes:
            raise ValueError(f"Frontend directory {app.frontend_dirpath} does not exist. Please ensure the frontend directory is set up correctly.")
        from jinja2 import ChoiceLoader, FileSystemLoader
        from webassets.ext.jinja2 import AssetsExtension

        from ..core.app import (
            PYONIR_JINJA_EXTS_DIRPATH,
            PYONIR_JINJA_FILTERS_DIRPATH,
            PYONIR_JINJA_TEMPLATES_DIRPATH,
        )
        from ..utils import import_package_modules
        from .jinja.component_renderer import ComponentRenderer

        installed_extensions = import_package_modules(PYONIR_JINJA_EXTS_DIRPATH, True)
        app_extensions = [AssetsExtension, *installed_extensions]
        jinja_template_paths = ChoiceLoader([
            FileSystemLoader(app.frontend_templates_dirpath),
            FileSystemLoader(PYONIR_JINJA_TEMPLATES_DIRPATH)])
        super().__init__(loader=jinja_template_paths, extensions=app_extensions)
        self._app = app

        #  Custom filters
        sys_filters = import_package_modules(PYONIR_JINJA_FILTERS_DIRPATH)
        app_filters = import_package_modules(app.template_filters_dirpath)
        app_filters = {**sys_filters, **app_filters}
        self.filters.update(**app_filters)
        self.globals['component'] = ComponentRenderer(self)
        # app.server.add_static_route(app.public_assets_route, app.public_assets_dirpath, 'pyonir-public')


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


    def render_component(self, name: str, *args, **kwargs) -> str:
        """Render a macro from components.jinja with full Jinja context."""
        tmpl = self.get_template("components.jinja.html")
        macro = getattr(tmpl.module, name)
        return macro(*args, **kwargs)

    def render_jinja(self, value, context: dict = None) -> str:
        """Render jinja template fragments"""
        if not isinstance(value, str): return value
        if not context: context = {}
        self._app.apply_globals(context)
        try:
            return self.from_string(value).render()
        except Exception as e:
            raise e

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
