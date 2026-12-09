import os, pytest
from abc import ABC
from pathlib import Path

from pyonir.core.parser import PyonirFile
from pyonir.schemas.column_types import pk, unique
from pyonir.services.data_repository import PyonirDatabaseService
from pyonir import PyonirDTO, PyonirSchema


class PyonirMockDataBaseService(PyonirDatabaseService, ABC): ...


def pytest_configure(config):
    config.option.asyncio_mode = "auto"


class Country(PyonirSchema, table_name="countries", lookup_key="name"):
    name: str


class Address(PyonirSchema, table_name="addresses"):
    uuid: pk[str]
    country: Country


class User(PyonirSchema, table_name="users", unique=[("name", "email",)]):
    uuid: pk[str] = lambda: "generic-001"
    name: str
    email: str
    addr: Address

@pytest.fixture(scope="module")
def create_mock_user(mock_app):
    def create(uuid: str|None = None, name: str|None=None, email: str|None = None, addr: Address|None = None):
        instance = User()
        if uuid: instance.uuid = uuid
        instance.name = name or "Pyonir Doe"
        instance.email = email or "test@pyonir.dev"
        instance.addr = addr or Address(uuid="addr-001",
                                        country=Country(name="USA"))
        instance.set_app(mock_app)
        return instance

    return create

@pytest.fixture(scope="module")
def mock_user(create_mock_user):
    return create_mock_user(uuid="user-001")

@pytest.fixture(scope="session")
def mock_app():
    """
    Session-scoped fixture providing a global Pyonir test app.
    Other test modules can simply request `mock_app` to reuse this instance.
    """
    from pyonir import Pyonir
    import shutil
    app_setup_path = Path(os.path.dirname(__file__), 'mock_app', '__init__.py')
    app = Pyonir(app_entrypoint=app_setup_path)
    app.env.add('app.datastore_dirpath', os.path.join(app.app_dirpath, 'test_pyonir_datastore'))

    yield app

    if app.datastore_dirpath.exists():
        shutil.rmtree(app.datastore_dirpath)
    if app.data_services.migrations_dirpath.exists():
        shutil.rmtree(app.data_services.migrations_dirpath)

@pytest.fixture(scope="function")
def mock_db(mock_app, mock_user):
    db = PyonirDatabaseService(mock_app)
    db.set_driver("sqlite")

    try:
        db.build_table_from_model(type(mock_user))
        yield db
    finally:
        db.destroy()

@pytest.fixture(scope="session")
def mock_file(mock_app):
    """Provide mock data for tests from the package init module."""
    test_file = mock_app.pages_dirpath / 'test.md'
    return PyonirFile(str(test_file), app_ctx=mock_app.app_ctx)
