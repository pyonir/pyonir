from dataclasses import dataclass, field

from pyonir import Pyonir
from pyonir.core.mappers import UnwrappedType
from pyonir.schemas.schemas import PyonirDTO

from unittest.mock import patch


def test_schema_normalization_cache():
    with patch.object(
        UnwrappedType,
        "normalize_types",
        wraps=UnwrappedType.normalize_types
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
    from pyonir.schemas.schemas import PyonirMeta
    from pyonir.core.mappers import UnwrappedType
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

