import os
from dataclasses import dataclass
from typing import Dict

from ..core.parser import PyonirFile


@dataclass
class PyonirTheme:
    name: str
    theme_dirname: str = ''
    """Directory name for theme folder within frontend/themes directory"""
    theme_dirpath: str = ''
    """Directory path for theme folder within frontend/themes directory"""
    _templates_dirname = ''
    _static_dirname = ''
    _read_me: PyonirFile = None

    def __post_init__(self):
        self._read_me = self.readme()

    @property
    def details(self):
        readme = self._read_me
        return {
            "name": self.name,
            **readme.data
        } if readme else {}

    @property
    def static_dirname(self):
        """directory name for theme's jinja templates"""
        return self.details.get('static_dirname', self._static_dirname) if self.details else self._static_dirname

    @property
    def static_route(self):
        """directory name for theme's jinja templates"""
        return self.details.get('static_route')

    @property
    def templates_dirname(self):
        """directory name for theme's jinja templates"""
        return self.details.get('templates_dirname', self._templates_dirname) if self.details else self._templates_dirname

    @property
    def static_dirpath(self):
        """directory to serve static theme assets"""
        return os.path.join(self.theme_dirpath, self.static_dirname)

    @property
    def jinja_template_path(self):
        t = os.path.join(self.theme_dirpath, self.templates_dirname)
        return t if os.path.exists(t) else os.path.join(self.theme_dirpath)

    def readme(self):
        """Returns the theme's README.md file content if available"""
        from pyonir import Site
        from core.parser import PyonirFile
        theme_ctx = list(Site.app_ctx)
        theme_ctx[2] = Site.frontend_dirpath
        theme_readme = os.path.join(self.theme_dirpath,'README.md')
        theme_readme =  theme_readme if os.path.exists(theme_readme) else os.path.join(self.theme_dirpath,'readme.md')
        readme = PyonirFile(theme_readme, app_ctx=theme_ctx)
        if not readme.file_exists:
            raise ValueError(f"Theme {self.name} does not have a README.md file.")
        return readme

class PyonirThemes:
    """Represents sites available and active theme(s) within the frontend directory."""

    def __init__(self, theme_dirpath: str):
        if not os.path.exists(theme_dirpath):
            raise ValueError(f"Theme directory {theme_dirpath} does not exist.")
        self.themes_dirpath: str = theme_dirpath # directory path to available site themes
        self.available_themes: Dict[str, PyonirTheme] = self.query_themes() # collection of themes available in frontend/themes directory

    @property
    def configs(self):
        from pyonir import Site
        configs = getattr(Site.configs, 'themes', None)
        return configs

    @property
    def active_theme(self) -> PyonirTheme | None:
        if not self.configs or not self.available_themes: return None
        site_theme = getattr(self.configs, 'theme')
        site_theme = self.available_themes.get(site_theme)
        return site_theme

    def query_themes(self) -> Dict[str, PyonirTheme] | None:
        """Returns a collection of available themes within the frontend/themes directory"""
        from pyonir import Site

        themes_map = {}
        for theme_dir in os.listdir(self.themes_dirpath):
            if theme_dir.startswith(Site.IGNORE_WITH_PREFIXES): continue
            theme = PyonirTheme(name=theme_dir, theme_dirname=theme_dir,
                                theme_dirpath=os.path.join(self.themes_dirpath, theme_dir))
            theme._templates_dirname = Site.TEMPLATES_DIRNAME
            theme._static_dirname = Site.FRONTEND_ASSETS_DIRNAME
            themes_map[theme_dir] = theme
        return themes_map if themes_map else {}
