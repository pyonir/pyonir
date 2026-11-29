import inspect
from pathlib import Path

from pyonir.templating.environment import PyonirTemplateEnvironment
from pyonir.types import PyonirBase
from pyonir.types.common import AppCoT


class PyonirPlugin(PyonirBase[AppCoT]):
    """Base interface for Pyonir application services."""

    def __init__(self, pyonir_app: AppCoT):
        self._pyonir_app = pyonir_app
        self._is_plugin = True
        self._name = type(self).__name__
        self._plugin_dirpath = Path(inspect.getfile(type(self))).resolve().parent
        # Assumption that module directory is within project account plugin

    def __post_init__(self):
        """directly after initialization"""

    @property
    def pyonir_app(self) -> AppCoT:
        """Return the application owning this service."""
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
