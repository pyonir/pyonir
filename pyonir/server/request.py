import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Generic, TypeAlias

from starlette.datastructures import UploadFile

from pyonir import Pyonir
from .csrf import validate_csrf, csrf_token

from ..auth import PyonirAuthSecurity
from ..core.configs import EXTENSIONS, HIDDEN_ROUTE_PREFIX
from ..core.mappers import UnwrappedType
from ..core.parser import PyonirFile
from ..server.response import PyonirASGIResponse, ResponseContentType, ResponseStatus
from ..server.websocket import PyonirWebSocketClient, PyonirWebSocketManager
from ..types import PyonirBase
from ..types.common import PyonirT
from ..utils import DynamicDictObject
from .exceptions import PyonirException

PathParams = dict[str, str]
VirtualRouteData = dict[str, object]
RouteMatch = dict[str, str]  # Adjust to match _matching_route's actual return type.
RenderFunc: TypeAlias = Callable[..., object]
RenderProp: TypeAlias = str
RenderProps: TypeAlias = list[RenderProp]
RenderCtx: TypeAlias = list[tuple[RenderFunc, RenderProps, Pyonir]]

VirtualRouteResult = tuple[
    str | None,           # matched virtual URL
    VirtualRouteData | None,
    RouteMatch | None,
    VirtualRouteData,     # wildcard data
]

@dataclass
class PyonirHandler:
    handler: Callable | None = None
    params: list[UnwrappedType] = field(default_factory=list)
    name: str = ""
    is_async: bool = False
    doc: str = ""

    def __post_init__(self):
        import inspect

        from ..core.mappers import UnwrappedFunction
        if not self.handler:
            return

        self.doc = self.doc or self.handler.__doc__ or ""
        self.name = self.name or self.handler.__name__
        self.is_async = inspect.iscoroutinefunction(self.handler)

        self.params = UnwrappedFunction.from_callable(
            self.handler,
            skip_types=[Pyonir, PyonirASGIRequest],
        ).params

    async def resolve(self, request: "PyonirASGIRequest") -> Any:
        args = self.arg_mapper(request)
        result = self.handler(**args)

        if self.is_async:
            return await result

        return result

    def arg_mapper(
        self,
        request: "PyonirASGIRequest",
        *,
        enforce_type_checker: bool = False,
    ) -> dict:
        if not self.handler:
            return {}

        from ..utils import set_attr

        input_args = request.params or {}
        param_args = {}

        for param in self.params:
            name = str(param.column_name)

            if param.base == PyonirUploadedFile:
                value = request.files
            elif param.base in (PyonirASGIRequest, PyonirASGIStreamingRequest, Any):
                value = request
            else:
                skip_coerce = not param.is_empty and name not in input_args

                value = param.coerce_value(
                    input_args.get(name),
                    enforce_type=enforce_type_checker,
                    skip_coerce=skip_coerce,
                )

            set_attr(param_args, name, value)

        return param_args

@dataclass
class PyonirGuard(PyonirHandler):
    pass

class PyonirSecurityGuard:

    def __init__(self, guards: list[Callable]):
        _guards = [PyonirGuard(handler=guard) for guard in guards]
        self.guards: list[PyonirGuard] = _guards

    async def check(self, request: 'PyonirASGIRequest'):
        res = []
        for guard in self.guards:
            guard_res = await guard.resolve(request)
            res.append(guard_res)
        return all(res)

@dataclass
class PyonirRoute(PyonirHandler):
    endpoint: str = ""
    path: str | Path = ""
    methods: list[str] = field(default_factory=list)
    kwargs: dict = field(default_factory=dict)
    is_registered: bool = False
    is_static: bool = False
    security: "PyonirSecurityGuard | list[Callable] | None" = None

    def __repr__(self):
        return f"[PyonirRoute path={self.path}, handler={self.handler}]"

    def __post_init__(self):
        super().__post_init__()
        if self.endpoint and self.is_static:
            ...
        if isinstance(self.security, list):
            self.security = PyonirSecurityGuard(self.security)

    @property
    def is_index(self):
        return self.path == "/"

    def allows_request(self, method: str) -> bool:
        return method in self.methods

    async def resolve_websocket(self,scope, receive, send, pyonir_request: 'PyonirASGIRequest'):
        if not self.handler:
            raise PyonirException(message="Handler not available")
        if not hasattr(pyonir_request.app, 'websocket_manager'):
            pyonir_request.app.websocket_manager = PyonirWebSocketManager()
        pws = PyonirWebSocketClient(app=pyonir_request.app, _scope=scope, _receive=receive, _send=send)
        return await self.handler(pws, pyonir_request)

@dataclass
class PyonirUploadedFile:
    """Represents a file uploaded with a multipart request."""

    filename: str
    content: UploadFile
    content_type: str = "application/octet-stream"
    field_name: str = ""

    @property
    def file(self) -> BinaryIO:
        """Underlying file-like object."""
        return self.content.file

    @property
    def size(self) -> int | None:
        """Uploaded file size, if known."""
        return self.content.size

    @property
    def ext(self) -> str:
        from os.path import splitext
        return splitext(self.filename)[1]

    async def read(self, size: int = -1) -> bytes:
        return await self.content.read(size)

    async def seek(self, offset: int) -> None:
        await self.content.seek(offset)

    async def close(self) -> None:
        await self.content.close()

    def to_dict(self, **kwargs) -> dict:
        return {
            "filename": self.filename,
            "content_type": self.content_type,
            "field_name": self.field_name,
            "size": self.size,
            "ext": self.ext,
        }

@dataclass
class PyonirASGIRequest(Generic[PyonirT]):
    app: Pyonir
    scope: dict[str, Any] = field(default_factory=dict)
    query_params: dict = field(default_factory=dict)
    path_params: DynamicDictObject|None = None
    body: dict = field(default_factory=dict)
    files: list[PyonirUploadedFile] | None = None
    file_route: PyonirFile | None = None
    file_route_renderers: RenderCtx = field(default_factory=RenderCtx)
    file_route_requires: list = field(default_factory=list)
    route_handler: PyonirRoute | None = None
    route_handler_res: 'PyonirASGIResponse' = None
    route_headers: dict = field(default_factory=dict)
    """Header parameters assigned on response from file route"""
    file_route_security: dict = field(default_factory=dict)
    """Security parameters derived from file route"""
    ctx_app: PyonirT | None = None
    """Pyonir application context based on url"""
    _security: PyonirAuthSecurity | None = None
    _headers: dict | None = None
    _receive: Callable | None = field(
        default=None,
        repr=False,
        compare=False,
    )

    _is_disconnected: bool = field(
        default=False,
        init=False,
        repr=False,
    )

    def __post_init__(self):
        if self.app.ssg_in_progress: return
        from urllib.parse import parse_qs
        self.ctx_app = self.get_route_ctx_app()
        self.ctx_app.apply_globals({"request": self})
        query_params = parse_qs(
            self.scope.get("query_string", b"").decode("latin-1"),
            keep_blank_values=True,
        )

        # Flatten single-value query parameters.
        query_data = {
            key: values[0] if len(values) == 1 else values
            for key, values in query_params.items()
        }

        self.query_params = query_data
        if len(self.pyonir_app.server.routes):
            self.route_handler = self.get_route()
        self.file_route = self.resolve_route_file() # file-base route

    @property
    def pyonir_app(self) -> PyonirT:
        """Main pyonir application"""
        return self.app

    @property
    def security(self) -> PyonirAuthSecurity:
        if self._security is None:
            self._security = PyonirAuthSecurity(self)
        return self._security

    @property
    def params(self) -> dict[str, object]:
        """Combined dict of path, body, and query parameters."""
        _pp = self.path_params.to_dict() if self.path_params else {}
        return {
            **self.query_params,
            **_pp,
            **self.body,
        }

    @property
    def url(self) -> Path:
        return Path(self.scope.get("path", "/"))

    @property
    def slug(self) -> str:
        return str(self.url).lstrip("/").rstrip("/")

    @property
    def method(self) -> str:
        return self.scope.get("method", "GET")

    @property
    def headers(self) -> dict[str, str]:
        if not self._headers:
            self._headers = {
                key.decode("latin-1").lower(): value.decode("latin-1")
                for key, value in self.scope.get("headers", [])
            }
        return self._headers

    @property
    def parts(self) -> list[str]:
        return list(self.url.parts)[1:]

    @property
    def is_api(self):
        js_req = self.headers.get("content-type") == "application/json"
        return (self.parts and self.parts[0] == self.ctx_app.api_dirname) or js_req

    @property
    def is_static(self) -> bool:
        return bool(self.url.suffix)

    @property
    def is_sse(self) -> bool:
        return self.headers.get('accept') == ResponseContentType.SSE

    @property
    def is_websocket(self) -> bool:
        return self.scope.get('type') == 'websocket'

    @property
    def session(self):
        session = self.scope.get('session', {})
        return session

    @property
    def referrer(self) -> str:
        return self.headers.get('Referer', self.headers.get('referer', ''))

    @property
    def use_handler(self) -> bool:
        """Determines when request should call route handler"""
        rh = self.route_handler
        if self.is_sse and rh is not None: return True
        return rh is not None and rh.allows_request(self.method)

    @property
    def has_redirect(self) -> bool:
        form_redirect = self.params.get('redirect_to', self.params.get('next'))
        return self.headers.get('location') is not None or form_redirect

    def allowed_request_method(self, as_404: bool = None) -> bool:
        if self.is_sse: return True
        _method = self.method
        _route_handler = self.route_handler
        _fs_route = self.file_route
        handler_allowed = _route_handler and _route_handler.allows_request(_method)
        fs_allowed = (not handler_allowed and _method == 'GET' and
                      _fs_route and not _fs_route.is_virtual_catchall_route)
        if as_404:
            return not handler_allowed and not fs_allowed
        return handler_allowed or fs_allowed

    def redirect_url(self):
        """Redirect path provided by client and defaults to current url"""
        _params = self.params
        _url = _params.get('redirect_to') or _params.get('next') or self.headers.get('location')
        fallback = self.referrer if self.method != 'GET' else self.url
        return get_safe_redirect_url(target_url=_url, fallback_url= str(fallback))

    def alert(self, message: str, category: str = "info", form_id: str = "default"):
        alerts = self.session.setdefault("alerts", {})
        _alert = {
            "message": message,
            "category": category,
        }
        alerts.setdefault(form_id, []).append(_alert)
        return _alert

    def get_alerts(self, form_id: str = "default") -> list[dict]:
        alerts = self.session.get("alerts", {})
        messages = alerts.pop(form_id, [])

        if not alerts:
            self.session.pop("alerts", None)

        return messages

    def process_file_annotations(self, derived_data: dict|None = None):
        """Extracts annotated response values from a file"""
        from ..core.parser import RENDER_KEY
        from ..utils import merge_dict

        if not derived_data: return
        annotated_data = derived_data

        file_resolvers = annotated_data.pop("@resolvers", {})
        file_renderers = annotated_data.pop(RENDER_KEY, {})
        file_require = annotated_data.pop("@require", {})
        file_security = annotated_data.pop("@security", {})
        file_response = annotated_data.pop("@response", {})
        file_headers = annotated_data.pop("headers", {})

        if file_resolvers:
            _resolver_methods = [method for key in file_resolvers for method in key.split('|') if '|' in key ] or [self.method]
            method_key = "|".join(_resolver_methods)
            file_resolvers = file_resolvers.get(method_key) or (self.is_websocket and file_resolvers.get('WS')) or {}
            resolver_module_path = file_resolvers.pop("call", "")
            if resolver_module_path:
                _handler = self.ctx_app.reload_resolver(resolver_module_path)
                self.route_handler = PyonirRoute(handler=_handler, methods=_resolver_methods)
            self.process_file_annotations(file_resolvers)
            self.body.update(file_resolvers)

        if file_response:
            self.process_file_annotations(file_response)
            self.body.update(file_response)

        if file_security:
            self.file_route_security = file_security

        if file_headers:
            merge_dict(file_headers, self.route_headers)

        if file_renderers:
            # normalize renders
            nr: RenderCtx = [(self.pyonir_app.renderers.get(r), file_renderers[r], self.ctx_app) for r in file_renderers.keys()]
            self.file_route_renderers = nr

        if file_require: # response value must have valid value
            self.file_route_requires.extend([*file_require.keys()])
            annotated_data.update(file_require)

    async def receive_payload(self, receive: Callable):
        """Parse request body fields and collect uploaded files."""
        if self.is_sse or self.is_websocket:
            self._receive = receive
        if self.scope["type"] != "http" or self.is_static or self.is_sse: return
        from starlette.datastructures import UploadFile
        from starlette.exceptions import HTTPException
        from starlette.requests import ClientDisconnect, Request

        from ..utils import expand_dotted_keys

        body: dict[str, Any] = self.body if self.method == 'GET' else {}
        files: list[PyonirUploadedFile] = []

        request = Request(self.scope, receive)
        content_type = request.headers.get("content-type", "")
        media_type = content_type.partition(";")[0].strip().lower()

        def add_value(key: str, value: Any) -> None:
            """Normalize array fields and preserve repeated form values."""
            normalized_key = key.removesuffix("[]")

            if key.endswith("[]") or normalized_key in body:
                existing = body.get(normalized_key)

                if not isinstance(existing, list):
                    existing = [] if existing is None else [existing]

                existing.append(value)
                body[normalized_key] = existing
            else:
                body[normalized_key] = value

        try:
            if media_type == "application/json" or media_type.endswith("+json"):
                payload = await request.json()

                if isinstance(payload, dict):
                    body.update(payload)
                else:
                    body["data"] = payload

            elif media_type in {
                "application/x-www-form-urlencoded",
                "multipart/form-data",
                }:

                form = await request.form(
                    max_files=20,
                    max_fields=200,
                    max_part_size=1024 * 1024,
                )

                # Keep a strong reference for request-lifecycle cleanup.
                for key, value in form.multi_items():
                    if isinstance(value, UploadFile):
                        if not value.size: continue
                        value = PyonirUploadedFile(
                                filename=value.filename or "",
                                content=value,
                                content_type=(
                                    value.content_type
                                    or "application/octet-stream"
                                ),
                                field_name=key,
                            )
                        files.append(value)
                        add_value(key, value)
                    else:
                        add_value(key, value)

        except ClientDisconnect:
            raise HTTPException(
                status_code=400,
                detail="Client disconnected while sending the request.",
            ) from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise HTTPException(
                status_code=400,
                detail="Invalid request body.",
            ) from None

        self.body = expand_dotted_keys(body, return_as_dict=True)
        self.files = files

    def get_virtual_route_data(self) -> PyonirFile | None:
        """Apply virtual route data to the current request file, if available."""
        from ..utils import dict_to_class

        app_ctx = self.ctx_app
        if app_ctx is None:
            return None

        ctx_virtual_file = app_ctx.virtual_routes_file
        if ctx_virtual_file is None:
            return None

        virt_path_params, is_match, target_path = _get_virtual_route_params(
            url=self.url,
            virtual_data=ctx_virtual_file.data,
            api_endpoint=app_ctx.api_route,
        )
        if not is_match and target_path == '':
            return None
        if is_match and virt_path_params:
            self.path_params = dict_to_class(virt_path_params)
        ctx_virtual_file.is_virtual_catchall_route = (target_path == '*')
        wildcard_params = ctx_virtual_file.data.get('*', {}) if not ctx_virtual_file.is_virtual_catchall_route else {}
        ctx_virtual_file.data = {
            "url": str(self.url), "slug": self.slug,
            **wildcard_params,
            **ctx_virtual_file.data.get(target_path, {})}
        ctx_virtual_file.retry_virtual(target_path)

        self.process_file_annotations(ctx_virtual_file.data)
        return ctx_virtual_file

    def get_route_ctx_app(self) -> PyonirT:
        """Sets sub application context based on the request url"""

        req_ctx = None
        for plg in self.pyonir_app.activated_plugins:
            if plg.endpoint is None:
                continue
            if plg.endpoint[1:] in self.url.parts[1:]:
                req_ctx = plg
                print(f"Request has switched to {plg.name} context")
                break
        return req_ctx or self.pyonir_app

    def get_route(self) -> PyonirRoute | None:
        """discover matching route from request"""
        from ..utils import dict_to_class
        routes: list[PyonirRoute] = self.pyonir_app.server.routes
        ctx_api_path = self.ctx_app.api_route

        for route in routes:
            path_params, is_match, route_key = _get_virtual_route_params(self.url, {route.path: None}, ctx_api_path)
            if path_params:
                self.path_params = dict_to_class(path_params)
            if is_match:
                return route

    def csrf_token(self, as_html: bool = False):
        return csrf_token(self, as_html=as_html)

    async def resolve_route(self):
        """Returns route method for request path"""

        is_404 = self.allowed_request_method(as_404=True)
        if not is_404 and not self.allowed_request_method():
            self.route_handler_res = PyonirASGIResponse.method_not_allowed(self)
            return
        valid_csrf = validate_csrf(self)
        pass_security = await self.security.check_access(self.route_handler)

        if self.security.is_denied or not pass_security:
            self.route_handler_res = PyonirASGIResponse.not_authorized(self)
            return

        await self.ctx_app.before_response(self)

        route_handler_res = await self.route_handler.resolve(request=self) if self.use_handler else PyonirASGIResponse(self)

        if (route_handler_res is None and self.method != 'GET' and not self.is_api) or self.has_redirect:
            route_handler_res = self.redirect(self.redirect_url(), ResponseStatus.SEE_OTHER)

        if not isinstance(route_handler_res, PyonirASGIResponse):
            route_handler_res = PyonirASGIResponse(self,
                                                   status=ResponseStatus.OK,
                                                   content=route_handler_res,
                                                   )

        self.route_handler_res = route_handler_res

    def resolve_route_file(self) -> PyonirFile | None:
        """
        Sets the page file for the current request based on resolved path

        The function checks plugin-provided paths first, then falls back to the main
        application's file system. If no matching file or virtual route is found,
        a 404 page is returned.
        """
        if self.is_static or not self.ctx_app: return

        ctx_route, ctx_paths = self.ctx_app.request_paths or ("", [])
        ctx_route = ctx_route or ""
        ctx_slug = ctx_route[1:]
        ctx_api_dirname = self.ctx_app.api_dirname

        truncate_segment = self.parts and self.parts[0] in (ctx_api_dirname, ctx_slug)
        route_file = None
        virtual_route_file = self.get_virtual_route_data()

        request_segments = self.parts[1:] if truncate_segment else self.parts

        # Skip if no paths or route doesn't match
        has_private = any(
            s.startswith(HIDDEN_ROUTE_PREFIX)
            for s in request_segments
        )

        if has_private or not ctx_paths or not self.ctx_app:
            return

        for root_path in ctx_paths:
            if route_file:
                break

            if not self.is_api and root_path.name == ctx_api_dirname:
                continue

            route_path = root_path.joinpath(*request_segments)
            file_ext = EXTENSIONS["file"]

            category_index = route_path / f"index{file_ext}"
            single_page = route_path.with_suffix(file_ext)
            generated_page = route_path.joinpath(self.ctx_app.generated_api_dirname, *request_segments).with_suffix(file_ext)

            for candidate in (category_index, single_page, generated_page):
                if candidate.is_file():
                    route_file = PyonirFile(candidate, app_ctx=self.ctx_app.app_ctx)
                    self.process_file_annotations(route_file.data)
                    break

        file = route_file or virtual_route_file or PyonirFile("")
        return file

    def redirect(self, location: str, status_code: int = 303) -> PyonirASGIResponse:
        return PyonirASGIResponse.redirect(
            request=self,
            location=location,
            status_code=status_code,
        )

    async def is_disconnected(self) -> bool:
        """
        Check whether the ASGI client has disconnected.

        Uses a non-blocking receive check, following Starlette's
        Request.is_disconnected() implementation.
        """
        if self._is_disconnected:
            return True

        if self._receive is None:
            raise RuntimeError(
                "ASGI receive callable is not attached to this request."
            )

        import anyio

        message = {}

        with anyio.CancelScope() as cancel_scope:
            cancel_scope.cancel()
            message = await self._receive()

        if message.get("type") == "http.disconnect":
            self._is_disconnected = True

        return self._is_disconnected


@dataclass
class PyonirASGIStreamingRequest(PyonirASGIRequest):

    _receive: Callable | None = field(
        default=None,
        repr=False,
        compare=False,
    )

    _is_disconnected: bool = field(
        default=False,
        init=False,
        repr=False,
    )

    async def is_disconnected(self) -> bool:
        """
        Check whether the ASGI client has disconnected.

        Uses a non-blocking receive check, following Starlette's
        Request.is_disconnected() implementation.
        """
        if self._is_disconnected:
            return True

        if self._receive is None:
            raise RuntimeError(
                "ASGI receive callable is not attached to this request."
            )

        import anyio

        message = {}

        with anyio.CancelScope() as cancel_scope:
            cancel_scope.cancel()
            message = await self._receive()

        if message.get("type") == "http.disconnect":
            self._is_disconnected = True

        return self._is_disconnected


def _get_virtual_route_params(
        url: Path,
        virtual_data: dict[str, VirtualRouteData] | None = None,
        api_endpoint: str | None = None,
    ) -> tuple[dict, bool, str]:
    """Match a URL against virtual routes and return route data and path parameters."""
    _data = (virtual_data or {}).copy()
    wildcard_data = _data.pop("*", {})
    is_wildcard = bool(wildcard_data)
    is_api = str(url).startswith(api_endpoint)
    norm_url = f"/{url.relative_to(api_endpoint)}" if is_api else str(url)
    path_params = {}
    is_match = False
    for regex_path, vdata in _data.items():
        path_params, is_match = _matching_route(str(url), regex_path)
        if not is_match:
            path_params, is_match = _matching_route(norm_url, regex_path)
        if not is_match: continue

        # route_values = _data.get(regex_path) or {}
        is_wildcard = False
        # path_params.update(route_values)

    if is_wildcard:
        path_params.update(wildcard_data)
    return path_params, is_match, ('*' if is_wildcard else regex_path if is_match else '')

def _matching_route(
        route_path: str,
        regex_path: str,
    ) -> tuple[dict, bool] | None:
    """Return converted path parameters when a virtual route matches."""
    from starlette.routing import compile_path

    path_regex, _, *args = compile_path(regex_path)
    match = path_regex.match(route_path) or path_regex.match(route_path + "/")

    if not match:
        return {}, False

    params = args[0] if args else {}
    result = match.groupdict()

    for key, converter in params.items():
        result[key] = converter.convert(result[key])

    return result or {}, True


def get_safe_redirect_url(target_url: str | None, fallback_url: str) -> str:
    """
    Sanitizes a redirect target to ensure it is a safe local URL.
    Prevents Open Redirect vulnerabilities.
    """

    if not target_url:
        return fallback_url

    target_url = target_url.strip()

    if not target_url:
        return fallback_url

    # Reject control characters and backslashes.
    if re.search(r'[\x00-\x20\x7f\\]', target_url):
        return fallback_url

    return target_url