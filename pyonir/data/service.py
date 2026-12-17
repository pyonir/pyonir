from dataclasses import dataclass
from typing import Generic

from .manager import PyonirDatabaseManager
from ..types.common import PyonirT
from ..core.context import get_current_app

@dataclass(frozen=True)
class PyonirDataService(Generic[PyonirT]):

    manager: PyonirDatabaseManager

    @property
    def pyonir_app(self) -> PyonirT:
        return self.manager.pyonir_app