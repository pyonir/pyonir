from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import (
    Any,
    TypeAlias,
    TypeVar,
    TYPE_CHECKING,
)

if TYPE_CHECKING:
    from ..core.app import Pyonir

T = TypeVar("T")
PyonirT = TypeVar("PyonirT", bound="Pyonir", covariant=True)

# Routing

PagesPath: TypeAlias = Path
APIPath: TypeAlias = str
RoutePath: TypeAlias = Path

RouteFunction: TypeAlias = Callable[..., Any]
RouteMethods: TypeAlias = list[str]
RouteOptions: TypeAlias = dict[str, Any] | None

PyonirRoute: TypeAlias = tuple[
    RoutePath,
    RouteFunction,
    RouteMethods,
    RouteOptions,
]

PyonirRouters: TypeAlias = list[
    tuple[RoutePath, list[PyonirRoute]]
]


# Application

AppName: TypeAlias = str
ModuleName: TypeAlias = str
AppEndpoint: TypeAlias = str

AppPaths: TypeAlias = set[Path]
AppContentsPath: TypeAlias = Path
AppSSGPath: TypeAlias = Path
AppDataStorePath: TypeAlias = Path

AppContextPaths: TypeAlias = tuple[
    AppName,
    RoutePath,
    AppPaths,
]

AppCtx: TypeAlias = tuple[
    ModuleName,
    RoutePath,
    AppContentsPath,
    AppSSGPath,
    AppDataStorePath,
]

AppRequestPaths: TypeAlias = tuple[
    RoutePath | None,
    AppPaths,
]