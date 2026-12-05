from .conftest import User

def test_schema_default_value(create_mock_user):
    user = create_mock_user(uuid=None, email="info@pyonir.dev")

    assert user.uuid == "generic-001"
    user.save_to_file()
    assert user.file_path.stem == "generic-001"

def test_read_write_to_file(mock_user: User, mock_app):

    mock_user.save_to_file() # saves to app datastore_dirpath

    assert mock_user.file_path.is_file()

    user_fs: User = mock_user.from_file(mock_user.file_path, app_ctx=mock_app.app_ctx) # pull from datastore

    assert mock_user.file_path == user_fs.file_path
    assert user_fs.uuid == mock_user.uuid
    assert user_fs.name == mock_user.name
    assert user_fs.email == mock_user.email

# def test_write_sql(mock_user: User, mock_app):
#     db = mock_app.data_services
#     create_sql = db.sqla.create_sql(mock_user)
#     insert_sql = db.sqla.create_sql_insert(mock_user)
#     upsert_sql = db.sqla.create_sql_upsert(mock_user)
#     print(insert_sql)
#     print(upsert_sql)
