from importlib.metadata import PackageNotFoundError, version

from .core.app import Pyonir
from .auth import PyonirAuthSecurity, PyonirAuthService, PyonirAuthUser
from .server import (PyonirASGIRequest,
                     PyonirASGIServer,
                     PyonirUploadedFile,
                     PyonirASGIStreamingRequest, PyonirException)
from .services import PyonirMedia, PyonirMediaService, PyonirDatabaseService

try:
    __version__ = version("pyonir")
except PackageNotFoundError:
    __version__ = "0.0.0+unknown"

__all__ = [
    "PyonirMedia",
    "PyonirMediaService",
    "PyonirDatabaseService",
    "PyonirUploadedFile",
    "PyonirASGIStreamingRequest",
    "PyonirException",
    "PyonirASGIRequest",
    "PyonirAuthSecurity",
    "PyonirAuthService",
    "PyonirAuthUser",
    "Pyonir",
    "__version__"
]