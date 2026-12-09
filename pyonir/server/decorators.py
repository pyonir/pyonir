from collections.abc import Callable
from typing import Any

from .registry import ROUTES
from .request import PyonirRoute


def route(path: str, methods: list[str]|None = None, security: list[Callable] = None, **kwargs):
    def decorator(handler: Callable[..., Any]) -> Callable[..., Any]:
        ROUTES.append(
            PyonirRoute(
                path=path,
                handler=handler,
                methods=[m.upper() for m in methods or ["get"]],
                security=security,
                is_registered=True,
                kwargs=kwargs
            )
        )
        return handler

    return decorator