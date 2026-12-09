from importlib.metadata import PackageNotFoundError, version

from .auth import PyonirAuthSecurity, PyonirAuthService, PyonirAuthUser
from .core.app import Pyonir
from .plugin import PyonirPlugin
from .schemas import PyonirDTO, PyonirSchema
from .server import (
    PyonirASGIRequest,
    PyonirASGIResponse,
    PyonirASGIServer,
    PyonirASGIStreamingRequest,
    PyonirException,
    PyonirUploadedFile,
    route,
)
from .services import (
    PyonirDatabaseService,
    PyonirMedia,
    PyonirMediaService,
    PyonirService,
)

try:
    __version__ = version("pyonir")
except PackageNotFoundError:
    __version__ = "0.0.0+unknown"

__all__ = [
    "Pyonir",
    "PyonirASGIRequest",
    "PyonirASGIResponse",
    "PyonirASGIStreamingRequest",
    "PyonirAuthSecurity",
    "PyonirAuthService",
    "PyonirAuthUser",
    "PyonirDTO",
    "PyonirDatabaseService",
    "PyonirException",
    "PyonirMedia",
    "PyonirMediaService",
    "PyonirPlugin",
    "PyonirSchema",
    "PyonirService",
    "PyonirUploadedFile",
    "__version__",
    "route"
]