from __future__ import annotations
from dataclasses import dataclass, field
from enum import StrEnum, IntEnum
from typing import AsyncGenerator, Any
from urllib.parse import urlparse



class ResponseStatus(IntEnum):
    description: str

    # 2xx — Success
    OK = (200, "Request succeeded")
    CREATED = (201, "Resource created")
    ACCEPTED = (202, "Request accepted")
    NO_CONTENT = (204, "No response body")

    # 3xx — Redirection
    MOVED_PERMANENTLY = (301, "Resource permanently moved")
    FOUND = (302, "Resource temporarily redirected")
    SEE_OTHER = (303, "Resource temporarily redirected to get")
    NOT_MODIFIED = (304, "Resource not modified")

    # 4xx — Client errors
    BAD_REQUEST = (400, "Invalid request")
    UNAUTHORIZED = (401, "Authentication required")
    FORBIDDEN = (403, "Access denied")
    NOT_FOUND = (404, "Resource not found")
    METHOD_NOT_ALLOWED = (405, "Method {method} not allowed")
    CONFLICT = (409, "Resource conflict")
    UNPROCESSABLE_CONTENT = (422, "Unable to process content")
    TOO_MANY_REQUESTS = (429, "Too many requests")

    # 5xx — Server errors
    INTERNAL_SERVER_ERROR = (500, "Internal server error")
    NOT_IMPLEMENTED = (501, "Feature not implemented")
    BAD_GATEWAY = (502, "Invalid upstream response")
    SERVICE_UNAVAILABLE = (503, "Service unavailable")
    GATEWAY_TIMEOUT = (504, "Gateway timeout")

    def __new__(cls, code: int, description: str):
        obj = int.__new__(cls, code)
        obj._value_ = code
        obj.description = description
        return obj

    @property
    def code(self) -> int:
        return self.value

class ResponseContentType(StrEnum):
    HTML = "text/html; charset=utf-8"
    TEXT = "text/plain; charset=utf-8"
    CSS = "text/css; charset=utf-8"
    SSE = "text/event-stream"
    JAVASCRIPT = "text/javascript; charset=utf-8"
    JSON = "application/json"
    XML = "application/xml"
    FORM = "application/x-www-form-urlencoded"
    MULTIPART_FORM = "multipart/form-data"
    OCTET_STREAM = "application/octet-stream"
    PDF = "application/pdf"
    PNG = "image/png"
    JPEG = "image/jpeg"
    GIF = "image/gif"
    SVG = "image/svg+xml"
    WEBP = "image/webp"
    ICO = "image/x-icon"
    WASM = "application/wasm"


@dataclass
class PyonirASGIResponse:
    request: PyonirASGIRequest
    status: ResponseStatus | int | None = None
    content_type: ResponseContentType | None = None
    content: Any = ""
    headers: dict = field(default_factory=dict)
    stream: AsyncGenerator | None = None

    @property
    def has_redirect(self) -> bool:
        return self.headers.get('location') is not None

    def __post_init__(self):
        from ..utils import to_json
        from ..core.query import Graphiti

        if self.has_redirect: return
        use_graphiti_model = self.request.query_params.get(Graphiti.QUERY_KEY, "")
        route_file = self.request.file_route # file-base route
        is_router = self.request.use_handler #bool(self.request.route_handler)
        is_json = self.request.is_api or (is_router and self.content is not None)
        is_404 = route_file and route_file.is_virtual_catchall_route and not is_router
        is_static = self.request.is_static
        is_sse = self.request.is_sse
        _status = ResponseStatus.NOT_FOUND if is_404 or is_static else ResponseStatus.OK
        _content_type = ResponseContentType.SSE if is_sse \
            else ResponseContentType.OCTET_STREAM if is_static \
            else ResponseContentType.JSON if is_json \
            else ResponseContentType.HTML

        if not self.status: self.status = _status
        if not self.content_type: self.content_type = _content_type
        self.status = ResponseStatus(self.status)
        self.headers['Content-Type'] = self.content_type.value
        self.request.ctx_app.apply_globals({"request": self.request, "status": self.status})

        if route_file:
            self.request.ctx_app.apply_globals({"prevNext": route_file.prev_next})
            route_file.apply_renderer(self.request.file_route_renderers)

            if self.request.file_route_requires:
                is_valid = any(route_file.data.get(k) for k in self.request.file_route_requires)
                if not is_valid:
                    self.status = ResponseStatus.NOT_FOUND
                    self.request.ctx_app.apply_globals({"status": self.status})

        if self.content_type == ResponseContentType.SSE:
            from starlette.responses import StreamingResponse
            self.content = StreamingResponse(content=self.content, media_type=str(self.content_type))
            return

        if self.content_type == ResponseContentType.OCTET_STREAM:
            return

        if self.content_type == ResponseContentType.HTML:
            if is_404:
                route_file.data = {
                    "content": f"<h1>Oops. {self.request.slug} not found.</h1><a href='/'>Return home</a>"
                }

            self.content = route_file.render_html(self.request)

        if self.content_type == ResponseContentType.JSON:
            message = ""
            if isinstance(self.content, dict):
                message = self.content.pop("message") if self.content.get("message") else message

            if use_graphiti_model:
                route_file.data = Graphiti(query=str(use_graphiti_model), from_data=route_file.data).value()

            _content = route_file.to_dict() if not self.content else self.content

            self.content = to_json({
                "status_code": self.status.code,
                "message": message or self.status.description,
                "data": _content,
            })

        self.set_headers(self.request.route_headers)

    def set_headers(self, data: dict):
        for key, value in data.items():
            if key in self.headers:
                continue
            self.headers[key] = str(value)
        return self

    def set_content(self, content: str):
        self.content = content
        return self

    @classmethod
    def redirect(
        cls,
        request,
        location: str,
        status_code: int = 303,
        ) -> 'PyonirASGIResponse':
        if location is None:
            raise ValueError(f"Redirect location value of '{location}' is invalid")
        if status_code not in (301, 302, 303, 307, 308):
            raise ValueError("Invalid redirect status code")
        location = location.replace(request.headers.get('origin',''), '')
        parsed = urlparse(location)

        # Prevent open redirects.
        if parsed.scheme or parsed.netloc or location.startswith("//"):
            raise ValueError("Only relative redirect URLs are allowed")

        return cls(
            request=request,
            status=status_code,
            headers={
                "location": location,
            },
            content_type=ResponseContentType.TEXT,
        )

    @classmethod
    def method_not_allowed(cls, request: PyonirASGIRequest) -> 'PyonirASGIResponse':
        return cls(
            request=request,
            status=ResponseStatus.METHOD_NOT_ALLOWED,
            content=ResponseStatus.METHOD_NOT_ALLOWED.description.format(method=request.method),
            content_type=ResponseContentType.TEXT
        )

    @classmethod
    def not_authorized(cls, request: PyonirASGIRequest) -> 'PyonirASGIResponse':
        return cls(
            request=request,
            status=ResponseStatus.UNAUTHORIZED,
            content=ResponseStatus.UNAUTHORIZED.description,
            content_type=ResponseContentType.TEXT
        )

    @classmethod
    def not_found(cls, request: PyonirASGIRequest) -> 'PyonirASGIResponse':
        return cls(
            request=request,
            status=ResponseStatus.NOT_FOUND,
            content=ResponseStatus.NOT_FOUND.description,
            content_type=ResponseContentType.TEXT
        )

    @classmethod
    def error(cls, request: PyonirASGIRequest) -> 'PyonirASGIResponse':
        return cls(
            request=request,
            status=ResponseStatus.INTERNAL_SERVER_ERROR,
            content=ResponseStatus.INTERNAL_SERVER_ERROR.description,
            content_type=ResponseContentType.TEXT
        )
