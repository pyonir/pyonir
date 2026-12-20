
import inspect
from dataclasses import dataclass, field, is_dataclass

import pytest

from pyonir.core.mappers import UnwrappedType
from pyonir import PyonirSchema


def get_dict_fields(schema):
    return {
        item.column_name: item
        for item in schema.fields()
    }

def get_normalized_fields(schema):
    fields = UnwrappedType.setup_type_contract(schema)

    return {
        item.column_name: item
        for item in fields
    }

def test_normalize_contract():

    @dataclass
    class MyUser(PyonirSchema):
        uid: int
        active: bool = lambda: "True"
    pass

# def test_positional_only_nested_default_gap():
#     class User(PyonirSchema):
#         first: str = "A"
#         second: str = "B"
#
#         def __init__(self, first="A", second="B"):
#             self.first = first
#             self.second = second
#
#     user = User(__nested__={"second": "C"})
#
#     assert user.first == "A"
#     assert user.second == "C"

def test_pass_positional_only_nested_default_gap():
    class User(PyonirSchema):
        first: str = "A"
        second: str = "B"

        def __init__(self, first="A", second="B", /):
            self.first = first
            self.second = second

    normalized = User(second="C")

    assert normalized.first == "A"
    assert normalized.second == "C"


def test_normalize_type_contract_uses_constructor_order():
    class User(PyonirSchema):
        name: str
        uid: int

        def __init__(self, uid: int, name: str):
            pass

    fields = UnwrappedType.setup_type_contract(User)
    lookup = {field.column_name: field for field in fields}

    assert lookup["uid"].parameter_index == 0
    assert lookup["name"].parameter_index == 1


def test_normalize_type_contract_keyword_only():
    class User(PyonirSchema):
        name: str

        def __init__(self, *, name: str):
            pass

    fields = UnwrappedType.setup_type_contract(User)
    field = next(f for f in fields if f.column_name == "name")

    assert field.is_init is True
    assert field.parameter_kind is inspect.Parameter.KEYWORD_ONLY
    assert field.parameter_index is 0


def test_normalize_type_contract_unannotated_explicit_parameter():
    class User(PyonirSchema):
        uid: int

        def __init__(self, uid):
            pass

    fields = UnwrappedType.setup_type_contract(User)
    field = next(f for f in fields if f.column_name == "uid")

    assert field.is_init is True
    assert field.parameter_kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert field.parameter_index == 0


def test_normalize_type_contract_variadic_parameters():
    class User(PyonirSchema):
        uid: int

        def __init__(self, uid: int, *args, **kwargs):
            pass

    UnwrappedType.setup_type_contract(User)

    assert User.__accepts_var_positional__ is True
    assert User.__accepts_var_keyword__ is True




def test_normalize_explicit_constructor_parameters():

    class User(PyonirSchema):
        uid: int
        active: bool

        def __init__(self, uid: int, active: bool = True):
            self.uid = uid
            self.active = active

    fields = get_normalized_fields(User)

    assert fields["uid"].is_init is True
    assert fields["uid"].parameter_kind == (
        inspect.Parameter.POSITIONAL_OR_KEYWORD
    )

    assert fields["active"].is_init is True
    assert fields["active"].parameter_kind == (
        inspect.Parameter.POSITIONAL_OR_KEYWORD
    )


def test_normalize_keyword_only_parameters():

    class User(PyonirSchema):
        uid: int
        role: str

        def __init__(self, uid: int, *, role: str = "user"):
            self.uid = uid
            self.role = role

    fields = get_normalized_fields(User)

    assert fields["uid"].parameter_kind == (
        inspect.Parameter.POSITIONAL_OR_KEYWORD
    )

    assert fields["role"].parameter_kind == (
        inspect.Parameter.KEYWORD_ONLY
    )


def test_normalize_var_keyword_parameters():

    class User(PyonirSchema):
        uid: int
        active: bool

        def __init__(self, **kwargs):
            pass

    fields = get_normalized_fields(User)

    assert fields["uid"].is_init is True
    assert fields["uid"].parameter_kind == (
        inspect.Parameter.VAR_KEYWORD
    )

    assert fields["active"].is_init is True
    assert fields["active"].parameter_kind == (
        inspect.Parameter.VAR_KEYWORD
    )


def test_normalize_dataclass_fields():

    @dataclass
    class User:
        uid: int
        active: bool = True
        internal: str = field(default="private", init=False)

    fields = get_normalized_fields(User)

    assert fields["uid"].is_init is True
    assert fields["active"].is_init is True

    assert fields["internal"].is_init is False
    assert fields["internal"].parameter_kind is None


def test_normalize_inherited_dataclass_fields():

    @dataclass
    class BaseUser(PyonirSchema):
        uid: int

    # @dataclass
    class User(BaseUser):
        active: bool = True

    user = User(active=False, uid=4)
    fields = get_dict_fields(User)

    assert fields["uid"].is_init is True
    assert fields["active"].is_init is False


def test_normalize_constructor_parameter_order():

    class User(PyonirSchema):
        uid: int
        active: bool
        role: str

        def __init__(
            self,
            uid: int,
            active: bool,
            role: str = "user",
        ):
            pass

    fields = get_normalized_fields(User)

    assert fields["uid"].parameter_index == 0
    assert fields["active"].parameter_index == 1
    assert fields["role"].parameter_index == 2


def test_normalize_keyword_only_parameter_index():

    class User(PyonirSchema):
        uid: int
        role: str

        def __init__(self, uid: int, *, role: str = "user"):
            pass

    fields = get_normalized_fields(User)

    assert fields["uid"].parameter_index == 0
    assert fields["role"].parameter_index is 1
