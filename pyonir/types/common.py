from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, TypeAlias, Any, Callable, TypeVar, Generic

# from pyonir.types import PyonirBase
T = TypeVar("T")
AppT = TypeVar("AppT", bound='PyonirBase')
AppCoT = TypeVar("AppCoT", bound='PyonirBase', covariant=True)

# Routing

PagesPath: TypeAlias = Path
APIPath: TypeAlias = str
RoutePath: TypeAlias = Path

RouteFunction: TypeAlias = Callable[..., Any]
RouteMethods: TypeAlias = List[str]
RouteOptions: TypeAlias = Optional[Dict[str, Any]]

PyonirRoute: TypeAlias = Tuple[
    RoutePath,
    RouteFunction,
    RouteMethods,
    RouteOptions,
]

PyonirRouters: TypeAlias = List[
    Tuple[RoutePath, List[PyonirRoute]]
]


# Application

AppName: TypeAlias = str
ModuleName: TypeAlias = str
AppEndpoint: TypeAlias = str

AppPaths: TypeAlias = Set[Path]
AppContentsPath: TypeAlias = Path
AppSSGPath: TypeAlias = Path
AppDataStorePath: TypeAlias = Path

AppContextPaths: TypeAlias = Tuple[
    AppName,
    RoutePath,
    AppPaths,
]

AppCtx: TypeAlias = Tuple[
    ModuleName,
    RoutePath,
    AppContentsPath,
    AppSSGPath,
    AppDataStorePath,
]

AppRequestPaths: TypeAlias = Tuple[
    RoutePath | None,
    AppPaths,
]