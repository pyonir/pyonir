import inspect
from pathlib import Path

from ..templating.environment import PyonirTemplateEnvironment
from ..types import PyonirBase
from ..types.common import PyonirT


class PyonirPlugin(PyonirBase[PyonirT]):
    """Base interface for Pyonir application services."""

    def __init__(self, pyonir_app: PyonirT):
        self._scope: str | None = None
        self._pyonir_app = pyonir_app
        self._is_plugin = True
        self._name = type(self).__name__
        self._plugin_dirpath = Path(inspect.getfile(type(self))).resolve().parent
        # Assumption that module directory is within project account plugin

    def __post_init__(self):
        """directly after initialization"""

    @property
    def pyonir_app(self) -> PyonirT:
        """Return the application owning this service."""
        return self._pyonir_app

    @property
    def scope(self):
        """author application scoped directory name
        i.e: self._scope = "@<plugin name>"
        """
        return self._scope

    @property
    def contents_dirpath(self) -> Path:
        """Plugin scoped pages within author application"""
        if self.scope is None: return super().contents_dirpath
        return super().contents_dirpath / self.scope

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
