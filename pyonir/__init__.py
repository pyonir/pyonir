from importlib.metadata import PackageNotFoundError, version

from .core.app import Pyonir
from .auth import PyonirAuthSecurity, PyonirAuthService, PyonirAuthUser
from .server import (PyonirASGIRequest,
                     PyonirASGIResponse,
                     PyonirASGIServer,
                     PyonirUploadedFile,
                     PyonirASGIStreamingRequest, PyonirException, route)
from .services import PyonirService, PyonirMedia, PyonirMediaService, PyonirDatabaseService
from .plugin import PyonirPlugin
from .schemas import PyonirSchema, PyonirDTO

try:
    __version__ = version("pyonir")
except PackageNotFoundError:
    __version__ = "0.0.0+unknown"

__all__ = [
    "route",
    "PyonirSchema",
    "PyonirDTO",
    "PyonirPlugin",
    "PyonirMedia",
    "PyonirService",
    "PyonirMediaService",
    "PyonirDatabaseService",
    "PyonirUploadedFile",
    "PyonirASGIStreamingRequest",
    "PyonirException",
    "PyonirASGIRequest",
    "PyonirASGIResponse",
    "PyonirAuthSecurity",
    "PyonirAuthService",
    "PyonirAuthUser",
    "Pyonir",
    "__version__"
]