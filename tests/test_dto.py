from dataclasses import dataclass, field
from unittest.mock import patch

from pyonir import Pyonir
from pyonir.core.mappers import UnwrappedType
from pyonir.schemas.schemas import PyonirDTO


def test_schema_normalization_cache():
    with patch.object(
        UnwrappedType,
        "setup_type_contract",
        wraps=UnwrappedType.setup_type_contract
    ) as normalize:

        class MyUser(PyonirDTO):
            uid: int
            active: bool = True

        MyUser.fields()
        MyUser.fields()

        for i in range(100):
            MyUser(uid=str(i))

        assert normalize.call_count == 1


def test_set_app(mock_app: Pyonir):
    dto = PyonirDTO()
    dto.set_app(mock_app)

    assert dto.pyonir_app is mock_app
    assert dto._pyonir_app is mock_app

def test_set_file_name():
    # @dataclass
    # class MyUser(PyonirDTO):
    #     uid: int
    #     active: bool = lambda: "True"

    @dataclass
    class MyUser(PyonirDTO):
        uid: int
        active: bool = lambda: "True"
        roles: list[str] = field(default_factory=list)

    # class MyUser(PyonirDTO):
    #     def __init__(self, uid: int, active: bool = lambda: "True"):
    #         self.uid = uid
    #         self.active = active

    dto = MyUser(uid="123", active=True)


    assert dto.uid == 123
    assert dto.active is True

