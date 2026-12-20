from dataclasses import dataclass

import pytest

from pyonir.core.mappers import UnwrappedType
from pyonir.schemas.schemas import PyonirDTO, PyonirSchema

from .conftest import User


def test_frozen_schema():
    from dataclasses import FrozenInstanceError, dataclass

    @dataclass(frozen=True)
    class MyUser(PyonirSchema):
        uid: int

    with pytest.raises(FrozenInstanceError):
        user = MyUser(uid="123")

    # assert user.uid == 123

    # with pytest.raises(FrozenInstanceError):
    #     MyUser(uid="123", foo="bar")

def test_dataclass_schema():

    @dataclass
    class MyUser(PyonirSchema):
        uid: int
        active: bool = lambda: "True"

    userkwargs = MyUser(uid="123", id="8")
    user_pos_args = MyUser("123")
    userkw_only = MyUser(uid="123", active="true")
    user_mixed = MyUser("123", active="false")
    user_falsy = MyUser(uid=0, active=False)

    assert userkwargs.uid == 123
    assert userkwargs.active is True
    assert userkwargs.id == 8

    assert user_pos_args.uid == 123
    assert user_pos_args.active is True

    assert userkw_only.uid == 123
    assert userkw_only.active is True

    assert user_mixed.uid == 123
    assert user_mixed.active is False

    assert user_falsy.uid == 0
    assert user_falsy.active is False


def test_annotated_schema():

    class MyUser(PyonirSchema):
        uid: int
        active: bool = lambda: "True"

    userkwargs = MyUser(uid="123", id="8", foo="bar")
    user_pos_args = MyUser("123")
    userkw_only = MyUser(uid="123", active="true")
    user_mixed = MyUser("123", active="false")
    user_falsy = MyUser(uid=0, active=False)

    assert userkwargs.uid == 123
    assert userkwargs.active is True
    assert userkwargs.id == 8
    assert userkwargs.foo == "bar"

    assert user_pos_args.uid == 123
    assert user_pos_args.active is True

    assert userkw_only.uid == 123
    assert userkw_only.active is True

    assert user_mixed.uid == 123
    assert user_mixed.active is False

    assert user_falsy.uid == 0
    assert user_falsy.active is False


def test_constructor_schema():

    class MyUser(PyonirSchema):
        def __init__(
            self, uid: int, active: bool = lambda: "True", **foo
        ):
            super().__init__(**foo)
            self.uid = uid
            self.active = active

    userkwargs = MyUser(uid="123", id="8")
    user_pos_args = MyUser("123")
    userkw_only = MyUser(uid="123", active="true")
    user_mixed = MyUser("123", active="false")
    user_falsy = MyUser(uid=0, active=False)

    assert userkwargs.uid == 123
    assert userkwargs.active is True
    assert userkwargs.id == 8

    assert user_pos_args.uid == 123
    assert user_pos_args.active is True

    assert userkw_only.uid == 123
    assert userkw_only.active is True

    assert user_mixed.uid == 123
    assert user_mixed.active is False

    assert user_falsy.uid == 0
    assert user_falsy.active is False


def test_constructor_schema_without_kwargs():

    class MyUser(PyonirSchema):
        def __init__(self, uid: int, active: bool = lambda: "True"):
            self.uid = uid
            self.active = active

    userkwargs = MyUser(uid="123", id="8")
    user_pos_args = MyUser("123")
    userkw_only = MyUser(uid="123", active="true")
    user_mixed = MyUser("123", active="false")
    user_falsy = MyUser(uid=0, active=False)

    assert userkwargs.uid == 123
    assert userkwargs.active is True
    assert userkwargs.id == 8

    assert user_pos_args.uid == 123
    assert user_pos_args.active is True

    assert userkw_only.uid == 123
    assert userkw_only.active is True

    assert user_mixed.uid == 123
    assert user_mixed.active is False

    assert user_falsy.uid == 0
    assert user_falsy.active is False

def test_convert_dto():
    @dataclass
    class Page:
        title: str
        count: int = 0
        template: str = "page.html"

    PageDTO = UnwrappedType.convert_dto(Page)

    page = PageDTO(
        title="Homepage",
        count="123",
        foo="bar"
    )

    assert page.title == "Homepage"
    assert page.count == 123
    assert page.template == "page.html"
    assert page.foo == "bar"

    assert isinstance(page, Page)
    assert isinstance(page, PyonirDTO)
    assert not issubclass(Page, PyonirDTO)

    assert PageDTO is UnwrappedType.convert_dto(Page)
    assert PageDTO is UnwrappedType.convert_dto(PageDTO)

def test_empty_dto():
    class MyDTO(PyonirDTO):
        pass

    dto = MyDTO()

    assert isinstance(dto, PyonirDTO)

def test_empty_constructor_with_defaults():
    class MyUser(PyonirDTO):
        uid: int = lambda: "123"
        active: bool = lambda: "True"

    user = MyUser()

    assert user.uid == 123
    assert user.active is True

def test_strict_empty_constructor_required_fields():
    class MyUser(PyonirDTO, strict=True):
        uid: int

    with pytest.raises(TypeError):
        MyUser()

def test_empty_constructor_non_strict():
    class MyUser(PyonirDTO):
        uid: int

    user = MyUser()

    assert hasattr(user, "uid")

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
