from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pyonir import Pyonir

from .exceptions import PyonirException
from .request import PyonirASGIRequest, PyonirRoute
from .response import PyonirASGIResponse

logger = logging.getLogger(__name__)


@dataclass
class PyonirASGIServer:
    app: Pyonir
    routes: list[PyonirRoute] = field(default_factory=list)
    static_routes: list[PyonirRoute] = field(default_factory=list)

    _route_map: dict[str, Any] = field(default_factory=dict)

    _middlewares: list[tuple[Callable, dict[str, Any]]] = field(
        default_factory=list,
        repr=False,
    )

    _middleware_stack: Any = field(
        default=None,
        init=False,
        repr=False,
    )

    # ---------------------------------------------------------
    # Properties
    # ---------------------------------------------------------

    @property
    def stack(self):
        return self.build_middleware_stack()

    @property
    def pyonir_app(self) -> Pyonir:
        return self.app

    @property
    def route_map(self):
        return self._route_map

    # ---------------------------------------------------------
    # ASGI entry point
    # ---------------------------------------------------------

    async def __call__(self, scope, receive, send):
        """Dispatch incoming ASGI connections."""

        try:
            scope_type = scope["type"]

            if scope_type == "lifespan":
                await self._handle_lifespan(scope, receive, send)

            elif scope_type in ("http", "websocket"):
                await self.stack(scope, receive, send)

            else:
                raise NotImplementedError(
                    f"Unsupported ASGI scope: {scope_type}"
                )

        finally:
            pass
            # _current_app.reset(token)

    # ---------------------------------------------------------
    # Lifespan handler
    # ---------------------------------------------------------

    async def _handle_lifespan(self, scope, receive, send):
        """Manage application startup and shutdown."""

        while True:
            message = await receive()
            message_type = message["type"]

            if message_type == "lifespan.startup":
                try:
                    await self.app.startup()

                except Exception as exc:
                    logger.exception("Pyonir application startup failed")

                    await send({
                        "type": "lifespan.startup.failed",
                        "message": f"{type(exc).__name__}: {exc}",
                    })
                    return

                await send({
                    "type": "lifespan.startup.complete",
                })

            elif message_type == "lifespan.shutdown":
                try:
                    await self.app.shutdown()

                except Exception as exc:
                    logger.exception("Pyonir application shutdown failed")

                    await send({
                        "type": "lifespan.shutdown.failed",
                        "message": f"{type(exc).__name__}: {exc}",
                    })
                    return

                await send({
                    "type": "lifespan.shutdown.complete",
                })
                return

            else:
                raise RuntimeError(
                    f"Unexpected lifespan message: {message_type}"
                )

    # ---------------------------------------------------------
    # Request dispatcher
    # ---------------------------------------------------------

    async def _handle_request(self, scope, receive, send):
        """Dispatch connections after middleware execution."""

        scope_type = scope["type"]

        if scope_type == "http":
            await self._handle_http(scope, receive, send)

        elif scope_type == "websocket":
            await self._handle_websocket(scope, receive, send)

        else:
            raise NotImplementedError(
                f"Unsupported request scope: {scope_type}"
            )

    # ---------------------------------------------------------
    # HTTP handler
    # ---------------------------------------------------------

    async def _handle_http(self, scope, receive, send):
        """Process HTTP requests and return responses."""

        request = PyonirASGIRequest(
            app=self.app,
            scope=scope,
        )

        try:
            await request.receive_payload(receive=receive)
            await request.resolve_route()

        except PyonirException as exc:
            request.route_handler_res = exc.to_response(request)

        await self.send_response(
            send,
            request.route_handler_res,
            receive,
        )

    # ---------------------------------------------------------
    # WebSocket handler
    # ---------------------------------------------------------

    async def _handle_websocket(self, scope, receive, send):
        """Process WebSocket connections."""

        message = await receive()

        if message["type"] == "websocket.disconnect":
            return

        if message["type"] != "websocket.connect":
            raise RuntimeError(
                f"Unexpected WebSocket message: {message['type']}"
            )

        request = PyonirASGIRequest(
            app=self.app,
            scope=scope,
        )

        route: PyonirRoute = request.route_handler

        if route is None:
            await send({
                "type": "websocket.close",
                "code": 1008,
            })
            return

        try:
            await route.resolve_websocket(
                scope,
                receive,
                send,
                request,
            )

        except Exception:
            logger.exception("WebSocket handler failed")
            raise

    # ---------------------------------------------------------
    # Middleware
    # ---------------------------------------------------------

    def add_middleware(
        self,
        middleware_class: Callable,
        **kwargs,
    ):
        """Register request middleware."""

        if self._middleware_stack is not None:
            raise RuntimeError(
                "Cannot add middleware after the middleware stack is built."
            )

        self._middlewares.append(
            (middleware_class, kwargs)
        )

        return self

    def build_middleware_stack(self):
        """Build and cache the middleware stack."""

        if self._middleware_stack is None:
            handler = self._handle_request

            for middleware_class, kwargs in reversed(self._middlewares):
                handler = middleware_class(handler, **kwargs)

            self._middleware_stack = handler

        return self._middleware_stack

    # ---------------------------------------------------------
    # Route registration
    # ---------------------------------------------------------
    def add_url_for(self, named_url: str, url: str):
        if named_url in self.route_map:
            raise AttributeError(f"pyonir.server.add_url_for: {named_url} already exist in route map.")
        self.route_map[named_url] = PyonirRoute(None, name=named_url, path=url)

    def install_routes(self):
        from .registry import ROUTES, STATIC_ROUTES

        if STATIC_ROUTES and not self.static_routes:
            self.static_routes.extend(STATIC_ROUTES)

        if ROUTES and not self.routes:
            self.routes.extend(ROUTES)

        for route in (*self.static_routes, *self.routes):
            if route.name is not None:
                self._route_map[route.name] = route

    @staticmethod
    def add_static_route(
        slug: str,
        directory: Path | str,
        name: str | None = None,
        security: dict | None = None,
    ):
        from ..server.registry import STATIC_ROUTES

        endpoint = "/" + slug.strip("/")
        path = Path(directory).expanduser().resolve()

        if not path.is_dir():
            raise NotADirectoryError(path)

        STATIC_ROUTES.append(
            PyonirRoute(
                name=name or path.name,
                is_static=True,
                endpoint=endpoint,
                path=path,
                security=security,
            )
        )

    def add_route(
        self,
        handler: Callable,
        path: str,
        methods: list[str] | None = None,
        security: list[Callable] | None = None,
        **kwargs,
    ):
        name = kwargs.get("name")

        route = PyonirRoute(
            path=path,
            name=name,
            handler=handler,
            methods=[m.upper() for m in methods or ["GET"]],
            security=security,
            is_registered=True,
            kwargs=kwargs,
        )

        self.routes.append(route)

        if name is not None:
            self._route_map[name] = route

    # ---------------------------------------------------------
    # Response handler
    # ---------------------------------------------------------

    @staticmethod
    async def send_response(
        send: Callable,
        response: PyonirASGIResponse,
        receive: Callable,
    ):
        """Send an ASGI-compatible HTTP response."""

        from starlette.responses import Response as StarletteResponse

        content = response.content

        # Delegate native Starlette responses.
        if isinstance(content, StarletteResponse):
            await content(
                response.request.scope,
                receive,
                send,
            )
            return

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

        headers = [
            (
                key.lower().encode("latin-1"),
                value.encode("latin-1"),
            )
            for key, value in (response.headers or {}).items()
        ]

        await send({
            "type": "http.response.start",
            "status": response.status,
            "headers": headers,
        })

        await send({
            "type": "http.response.body",
            "body": (
                b"" if response.request.method == "HEAD" else body
            ),
            "more_body": False,
        })