from __future__ import annotations

from pyonir.types import PyonirBase
from pyonir.templating import PyonirTemplateEnvironment
from pyonir.types.common import AppCoT


class PyonirBasePlugin(PyonirBase[AppCoT]):

    def __init__(self, app: AppCoT):
        self._pyonir_app = app
        self.is_plugin = True

    @property
    def pyonir_app(self) -> AppCoT:
        """Return the application owning this plugin."""
        return self._pyonir_app

    @property
    def template_environment(self) -> PyonirTemplateEnvironment:
        return self.pyonir_app.template_environment

    @property
    def configs(self) -> object:
        """Plugin settings are pulled from the application settings."""
        return getattr(self.pyonir_app.configs, self.name, None)

    @property
    def env(self) -> object:
        """Application context environment configurations."""
        return getattr(self.pyonir_app.env, self.name, None)
