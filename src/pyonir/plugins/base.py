from __future__ import annotations
from pyonir.types import PyonirBase, PyonirProtocol
from pyonir.templating import PyonirTemplateEnvironment


class PyonirBasePlugin(PyonirBase):

    def __init__(self, app: PyonirProtocol):
        self.pyonir_app = app
        self.is_plugin = True

    @property
    def template_environment(self) -> PyonirTemplateEnvironment:
        return self.pyonir_app.template_environment

    @property
    def configs(self) -> object:
        """Plugin settings are pulled from the application settings"""
        plugin_settings = getattr(self.pyonir_app.configs, self.name, None)
        return plugin_settings

    @property
    def env(self) -> object:
        """Application context environment configurations"""
        plugin_env_configs = getattr(self.pyonir_app.env, self.name, None)
        return plugin_env_configs
