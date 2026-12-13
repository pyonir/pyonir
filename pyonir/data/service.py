from dataclasses import dataclass
from typing import Generic

from .manager import PyonirDatabaseManager
from ..types.common import AppCoT
from ..core.context import get_current_app

@dataclass(frozen=True)
class PyonirDataService(Generic[AppCoT]):

    manager: PyonirDatabaseManager

    @property
    def pyonir_app(self) -> AppCoT:
        return self.manager.pyonir_app