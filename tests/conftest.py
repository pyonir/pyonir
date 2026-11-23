import os, pytest
import uuid
from abc import ABC
from dataclasses import dataclass
from datetime import datetime

from core.parser import PyonirFile
from services.data_repository import PyonirDatabaseService


class PyonirMockDataBaseService(PyonirDatabaseService, ABC): ...

def pytest_configure(config):
    config.option.asyncio_mode = "auto"

@pytest.fixture(scope="module")
def test_app_db(test_app) -> PyonirMockDataBaseService:
    """
    Session-scoped fixture providing a global mock database service.
    Other test modules can simply request `test_pyonir_db` to reuse this instance.
    """
    import shutil

    db = (PyonirMockDataBaseService(test_app)
          .set_driver("sqlite").set_dbname("test_pyonir"))
    yield db

    db.destroy()
    shutil.rmtree(db.datastore_path)

@pytest.fixture(scope="session")
def test_app():
    """
    Session-scoped fixture providing a global Pyonir test app.
    Other test modules can simply request `test_app` to reuse this instance.
    """
    from core import Pyonir
    app_setup_path = os.path.join(os.path.dirname(os.path.dirname(__file__)))
    app = Pyonir(app_setup_path, use_themes=False)
    app.env.add('app.datastore_dirpath', os.path.join(app.app_dirpath, 'test_pyonir_datastore'))

    yield app

@pytest.fixture(scope="session")
def mock_file():
    """Provide mock data for tests from the package init module."""
    base_test_app = os.path.join(os.path.dirname(__file__), 'test_app')
    return PyonirFile(os.path.join(base_test_app, 'contents', 'pages', 'test.md'))
