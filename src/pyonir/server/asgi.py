from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict

from .exceptions import PyonirException
from pyonir import Pyonir

from .request import PyonirASGIRequest, PyonirRoute
from .response import PyonirASGIResponse


@dataclass
class PyonirASGIServer:
    app: Pyonir
    routes: list[PyonirRoute] = field(default_factory=list)
    static_routes: list[PyonirRoute] = field(default_factory=list)
    _route_map: Dict[str, Any] = field(default_factory=dict)
    _middlewares: list[tuple[Callable, dict[str, Any]]] = field(
        default_factory=list,
        repr=False,
    )
    _middleware_stack: Any = field(default=None, init=False, repr=False)

    @property
    def stack(self): return self.build_middleware_stack()

    @property
    def pyonir_app(self) -> Pyonir:
        """Main pyonir application"""
        return self.app

    def install_routes(self):
        from .registry import ROUTES, STATIC_ROUTES
        if STATIC_ROUTES and len(self.static_routes) == 0:
            self.static_routes.extend(STATIC_ROUTES)
        if ROUTES and len(self.routes) == 0:
            self.routes.extend(ROUTES)

        for r in self.static_routes:
            self._route_map[r.name] = r

    def __post_init__(self): ...

    async def __call__(self, scope, receive, send):
        from ..core.context import _current_app
        _current_app.set(self.app)
        await self.stack(scope, receive, send)

    @property
    def route_map(self):
        return self._route_map

    async def _handle_request(self, scope, receive, send):

        if scope["type"] != "http":
            return await self.handle_non_http(scope, receive, send)

        pyonir_request = PyonirASGIRequest(app=self.app, scope=scope)
        try:

            await pyonir_request.receive_payload(receive=receive)
            await pyonir_request.resolve_route()

        except PyonirException as exc:
            pyonir_request.route_handler_res = exc.to_response(pyonir_request)

        except Exception as e:
            raise e

        await self.send_response(send, pyonir_request.route_handler_res, receive)

    async def _handle_websocket(self, scope, receive, send):
        message = await receive()
        pyonir_request = PyonirASGIRequest(app=self.app, scope=scope)
        if message["type"] != "websocket.connect":
            return

        route: PyonirRoute = pyonir_request.route_handler

        if route is None:
            await send({
                "type": "websocket.close",
                "code": 1000,
            })
            return

        try:
            await route.resolve_websocket(scope, receive, send, pyonir_request)

        except Exception:
            await send({
                "type": "websocket.close",
                "code": 1011,
            })
            raise

    def add_middleware(self, middleware_class: Callable, **kwargs):
        """Middleware executed on every request"""
        if self._middleware_stack is not None:
            raise RuntimeError(
                "Cannot add middleware after the middleware stack is built."
            )

        self._middlewares.append((middleware_class, kwargs))
        return self

    def build_middleware_stack(self):
        if self._middleware_stack is None:
            handler = self._handle_request

            for middleware_class, kwargs in reversed(self._middlewares):
                handler = middleware_class(handler, **kwargs)

            self._middleware_stack = handler

        return self._middleware_stack

    async def handle_non_http(self, scope, receive, send):
        scope_type = scope["type"]

        if scope_type == "lifespan":
            while True:
                message = await receive()

                if message["type"] == "lifespan.startup":
                    await self.pyonir_app.startup()
                    await send({
                        "type": "lifespan.startup.complete",
                    })

                elif message["type"] == "lifespan.shutdown":
                    await self.pyonir_app.shutdown()
                    await send({
                        "type": "lifespan.shutdown.complete",
                    })
                    return

        elif scope_type == "websocket":
            await self._handle_websocket(scope, receive, send)

        else:
            raise NotImplementedError(
                f"Unsupported ASGI scope: {scope_type}"
            )

    @staticmethod
    def add_static_route(slug: str, directory: Path | str, name: str = None, security: dict | None = None):
        from ..server.registry import STATIC_ROUTES
        _route = "/" + slug.strip("/")
        path = Path(directory).expanduser().resolve()

        if not path.is_dir():
            raise NotADirectoryError(path)
        name = name or path.name
        STATIC_ROUTES.append(PyonirRoute(name=name, is_static=True, endpoint=_route, path=path, security=security))

    def add_route(self, handler: Callable, path: str, methods: list[str]|None = None, security: list[Callable] = None, **kwargs):
        name = kwargs.get('name')
        pr = PyonirRoute(
                path=path,
                name=name,
                handler=handler,
                methods=[m.upper() for m in methods or ["get"]],
                security=security,
                is_registered=True,
                kwargs=kwargs
            )
        self.routes.append(pr)
        self._route_map[name] = pr

    @staticmethod
    async def send_response(send: Callable, response: PyonirASGIResponse, receive: Callable):
        # Delegate Starlette responses to their native ASGI implementation.
        from starlette.responses import Response as StarletteResponse

        if isinstance(response.content, StarletteResponse):
            content = response.content
            await content(
                response.request.scope,
                receive,
                send,
            )
            return

        content = response.content

        if content is None:
            body = b""
        elif isinstance(content, bytes):
            body = content
        elif isinstance(content, str):
            body = content.encode("utf-8")
        else:
            raise TypeError(
            f"Unsupported response content: {type(content)!r}"
            )

        # body = response.content.encode("utf-8")
        method = response.request.method
        headers = dict(response.headers or {})

        encoded_headers = [
            (key.lower().encode("latin-1"), value.encode("latin-1"))
            for key, value in headers.items()
        ]

        await send({
            "type": "http.response.start",
            "status": response.status,
            "headers": encoded_headers,
        })

        # HEAD returns the same headers as GET but no response body.
        await send({
            "type": "http.response.body",
            "body": b"" if method == "HEAD" else body,
            "more_body": False,
        })
