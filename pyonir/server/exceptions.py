from __future__ import annotations

from dataclasses import dataclass, field

from ..server.response import ResponseStatus


@dataclass
class PyonirException(Exception):
    message: str = "A System error occurred"
    errors: dict = field(default_factory=dict)
    status_code: ResponseStatus | int = ResponseStatus.INTERNAL_SERVER_ERROR
    redirect: str | None = None

    def __post_init__(self):
        super().__init__(self.message)
        self.status_code = ResponseStatus(self.status_code)

    def to_response(self, pyonir_request: PyonirASGIRequest) -> PyonirASGIResponse:
        """Http Response value"""
        from ..server.response import PyonirASGIResponse, ResponseContentType
        if self.redirect is not None:
            category = "error" if self.errors else "info"
            pyonir_request.alert(message=self.message, category=category)
            return pyonir_request.redirect(self.redirect or str(pyonir_request.url), status_code=303)
        return PyonirASGIResponse(pyonir_request,
                                  status=self.status_code,
                                  content_type=ResponseContentType.JSON,
                                  content={
                                      "message": self.message,
                                      "errors": self.errors
                                    }
                                  )
