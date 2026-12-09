import sqlite3

from pyonir import PyonirDatabaseService

from .conftest import Country


def test_save_schema(mock_db):
    mock_db.save_schemas_sql()

def test_lookup_table(mock_db):
    usa = Country(name="United States")

    assert usa.lookup_key()
    pk = mock_db.insert(usa)
    assert pk == 1
    usa.name = "USA"
    upk = mock_db.upsert(usa)
    assert upk == pk

def test_primary_key(mock_db, mock_user):
    """Retrieve the table primary key."""
    assert mock_db.get_pk("users") == "uuid"


def test_insert(mock_db, mock_user):
    assert mock_db.insert(mock_user) == mock_user.uuid


def test_find(mock_db, mock_user):
    mock_db.insert(mock_user)

    users = list(mock_db.find(
        mock_user,
        options={
            "where": ["u.uuid = ?"],
            "params": (mock_user.uuid,),
        },
    ))

    assert len(users) == 1
    assert users[0].uuid == mock_user.uuid


def test_upsert(mock_db, mock_user):
    pk = mock_db.insert(mock_user)

    mock_user.name = "Updated User"

    assert mock_db.upsert(mock_user) == pk

    db_user = next(mock_db.find(
        mock_user,
        options={
            "where": ["u.uuid = ?"],
            "params": (pk,),
        },
    ), None)

    assert db_user is not None
    assert db_user.name == mock_user.name

def test_database_connection(mock_app):
    """Establish and close a database connection."""
    db = PyonirDatabaseService(mock_app)
    db.set_driver("sqlite").connect()

    try:
        assert isinstance(db.connection, sqlite3.Connection)
        assert db.exists()
    finally:
        db.destroy()

    assert db.connection is None


def test_create_table(mock_db, mock_user):
    """Create a schema table and its foreign-key dependencies."""
    assert mock_db.has_table(mock_user)
    assert mock_db.has_table(mock_user.addr)

