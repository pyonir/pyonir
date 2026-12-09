from __future__ import annotations

import inspect, json
from collections.abc import Iterable as ABCIterable, Mapping as ABCMapping, Generator as ABCGenerator
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum, StrEnum, EnumType
from functools import lru_cache
from types import NoneType, UnionType
from typing import (
    Annotated,
    Any,
    Callable,
    Type,
    Union,
    get_args,
    get_origin,
    get_type_hints, Set,
)

# from pyonir.schemas.schemas import PyonirSchema
from pyonir.types.common import AppCtx
from pyonir.utils import coerce_bool

is_sqlmodel_field = lambda t: callable(getattr(t,'default_factory', None))
MISSING = object()

@dataclass(kw_only=True)
class UnwrappedType:
    base: Any = None
    args: tuple | None = None
    optional: bool = False
    kind: str = "scalar"
    union: tuple | None = None
    mapper_fn: Callable | None = None
    default_fn: Callable | None = None
    column_name: str | None = None
    is_schema: bool = False
    is_graphiti: bool = False
    is_scalar: bool = False
    is_generated: bool = False
    constraints: tuple = field(default_factory=tuple)
    _default_value: Any = inspect.Parameter.empty
    _is_fk: bool = False

    def __repr__(self) -> str:
        from ..schemas.column_types import PyonirPrimaryKeyConstraint, PyonirIndexConstraint, PyonirUniqueConstraint, PyonirForeignKeyConstraint
        base = getattr(self.base, "__name__", str(self.base))

        unique = any(
            isinstance(c, PyonirUniqueConstraint)
            for c in self.constraints
        )
        index = any(
            isinstance(c, PyonirIndexConstraint)
            for c in self.constraints
        )
        fk = any(
            isinstance(c, PyonirForeignKeyConstraint)
            for c in self.constraints
        )
        pk = any(
            isinstance(c, PyonirPrimaryKeyConstraint)
            for c in self.constraints
        )
        return (
        f"UnwrappedType("
        f"name={self.column_name!r}, "
        f"base={base}, "
        f"pk={pk}, "
        f"fk={fk}, "
        f"unique={unique}, "
        f"index={index}"
        f")"
        )

    @property
    def is_private(self):
        return self.column_name[0] == '_' if self.is_schema else False

    @property
    def is_empty(self):
        return inspect.Parameter.empty in (self._default_value, self.default_fn)

    @property
    def is_object(self) -> bool:
        return self.kind == "object"

    @property
    def is_iterable(self) -> bool:
        return self.kind == "iterable"

    @property
    def is_mapping(self) -> bool:
        return self.kind == "mapping"

    @property
    def is_union(self) -> bool:
        return self.kind == "union"

    @property
    def is_fk(self) -> bool:
        from ..schemas import PyonirSchema
        return self._is_fk or issubclass(self.base, PyonirSchema)

    @property
    def is_datetime(self) -> bool:
        return self.kind == "datetime"

    @property
    def default_value(self):
        if self.is_empty: return None
        return self.default_fn() if self.default_fn else self._default_value

    def coerce_value(self, value: Any, enforce_type: bool = False, skip_coerce: bool = False) -> Any:
        from ..utils import deserialize_datestr
        from ..schemas import PyonirDTO

        if skip_coerce: return value
        ft = self.base
        ft_params = self.args

        if is_sqlmodel_field(value):
            return value.default_factory()

        if self.is_union:
            last_error = None
            for ut in self.union:
                try:
                    return ut.coerce_value(value, enforce_type=True)
                except Exception as e:
                    last_error = e
            raise TypeError(f"Value {value} does not match any union types") from last_error

        has_container_type = isinstance(value, ft)
        if (has_container_type and self.is_scalar) or (self.optional and value is None):
            return value

        if self.optional and (value is None or value == ''):
            return None

        if self.is_datetime:
            return deserialize_datestr(value)

        if self.is_scalar:
            if not has_container_type and enforce_type:
                raise TypeError(f"{self.column_name} Expected type {ft} for value {value}, got {type(value)}")
            if not has_container_type and self.mapper_fn:
                return self.mapper_fn(value)
            if self.base is bool and value is not None:
                return coerce_bool(value)
            return self.base(value) if value is not None else None

        if self.is_graphiti:
            pass
        if self.is_object:
            if self.is_fk and isinstance(value, str):
                from ..core.parser import LookupFileReference
                v = value
                is_kinda_json = value.strip().startswith(('{','['))
                is_lfr = LookupFileReference.has_ref(v)
                if is_lfr:
                    lfr = LookupFileReference.from_ref(v)
                    v = lfr.resolve(skip_params=bool(lfr.lookup_field))
                elif is_kinda_json:
                    try:
                        v = json.loads(v)
                    except Exception as e:
                        pass
                cls_ins = dto_mapper(v, self.base)
                if is_lfr and self.is_schema: cls_ins.set_file_path(lfr.path)
                return cls_ins

            return value #if has_container_type else dto_mapper(value, self.base)

        if self.is_mapping:
            if not ft_params and has_container_type: return value
            if not has_container_type:
                if enforce_type:
                    raise TypeError(f"Expected type {ft} for value {value}, got {type(value)}")
                return value

            coerced_value = ft()
            key_type, value_type = ft_params
            for k, v in value.items():
                has_key_type = key_type.coerce_value(k)
                has_value_type = value_type.coerce_value(v)
                coerced_value[has_key_type] = has_value_type

            return coerced_value

        if self.is_iterable:
            is_tuple = self.base is tuple
            if not ft_params and has_container_type: return value
            if not is_tuple and not has_container_type:
                if enforce_type:
                    raise TypeError(f"Expected parameter '{self.column_name}' type {ft} for value {value}, got {type(value)}")
                return value or self.default_value
            coerced_value = [] if is_tuple else ft()
            for v in value:
                value_type: UnwrappedType = ft_params[0] if ft_params else any
                _v = value_type.coerce_value(v, enforce_type=enforce_type)
                coerced_value.append(_v)

            return ft(coerced_value) if is_tuple else coerced_value

    @staticmethod
    def extract_metadata(tp):
        """Unwrap Annotated[T, ...] and collect metadata."""
        metadata = []

        while get_origin(tp) is Annotated:
            tp, *extras = get_args(tp)
            metadata.extend(extras)

        return tp, tuple(metadata)

    @classmethod
    def normalize_params(
        cls,
        func: Callable,
        skip_types: list | None = None,
    ) -> list["UnwrappedType"]:
        sig = inspect.signature(func)
        hints = get_type_hints(func, include_extras=True)

        return [
            cls.from_type(
                hints.get(
                    name,
                    param.annotation
                    if param.annotation is not inspect.Parameter.empty
                    else Any,
                ),
                column_name=name,
                default=param.default,
                skip_types=skip_types,
            )
            for name, param in sig.parameters.items()
        ]


    @classmethod
    def normalize_return(
        cls,
        func: Callable,
        skip_types: list | None = None,
    ) -> "UnwrappedType | None":
        sig = inspect.signature(func)
        hints = get_type_hints(func, include_extras=True)

        return_type = hints.get(
            "return",
            sig.return_annotation,
        )

        if return_type is inspect.Signature.empty:
            return None

        return cls.from_type(
            return_type,
            column_name="return",
            skip_types=skip_types,
        )

    @classmethod
    def from_type(
        cls,
        tp,
        column_name: str | None = None,
        default: Any = inspect.Parameter.empty,
        skip_types: list | None = None,
    ) -> "UnwrappedType":

        from ..core.query import Graphiti
        from ..schemas import PyonirSchema

        # --- Metadata ---
        tp, constraints = cls.extract_metadata(tp)

        # --- Type inspection ---
        origin = get_origin(tp) or tp
        is_union = origin in (Union, UnionType)
        skip_type_args = (
            tp in skip_types if skip_types else False
        )

        is_cls = is_custom_class(tp)
        is_scalar = is_scalar_type(tp)
        is_graphiti = isinstance(tp, Graphiti)
        is_schema = (
            issubclass(tp, PyonirSchema)
            if is_cls and not is_union
            else False
        )

        is_date = tp is datetime and not is_union

        # --- Arguments ---
        if skip_type_args:
            args = ()
        elif is_schema:
            args = tp.table_columns()
        elif hasattr(tp, "__params__"):
            args = tp.__params__
        elif is_cls:
            args = cls.normalize_types(tp, skip_types=skip_types)
        else:
            args = get_args(tp)

        # --- Mapper ---
        mapper_fn = getattr(
            tp, f"map_to_{column_name}", None
        )

        if mapper_fn is None:
            mapper_fn = getattr(origin, "from_value", None)

        # --- Defaults ---
        is_empty = default is inspect.Parameter.empty

        if not is_empty and hasattr(default, "default_factory"):
            default = default.default_factory

        default_fn = (
            default
            if not is_empty and callable(default)
            else None
        )

        default_value = (
            inspect.Parameter.empty
            if is_empty
            else None if default_fn else default
        )

        has_defaults = not is_empty

        optional = (
            is_optional_type(tp)
            or NoneType in args
            or has_defaults
        )

        # --- Shared properties ---
        common = dict(
            optional=optional,
            mapper_fn=mapper_fn,
            default_fn=default_fn,
            column_name=column_name,
            is_schema=is_schema,
            is_graphiti=is_graphiti,
            is_scalar=is_scalar,
            constraints=constraints,
            _default_value=default_value,
        )

        # --- Union / Optional ---
        if is_union:
            union_args = tuple(
                cls.from_type(
                    arg,
                    column_name=column_name,
                    default=default,
                    skip_types=skip_types,
                )
                for arg in args
                if arg is not NoneType
            )

            if len(union_args) == 1:
                single = union_args[0]
                single.optional = optional
                single.union = single.args
                single.constraints = (
                    *single.constraints,
                    *constraints,
                )
                return single

            return cls(
                base=None,
                args=None,
                kind="union",
                union=union_args,
                **common,
            )

        # --- Classification ---
        kind = (
            "scalar"
            if is_scalar
            else f"unknown unwrapped type {type(tp)}"
        )

        if is_mappable_type(tp):
            kind = "mapping"
            args = tuple(cls.from_type(a) for a in args)

        elif is_iterable(tp):
            kind = "iterable"
            args = tuple(cls.from_type(a) for a in args)

        elif is_generator(tp):
            kind = "generator"

        elif is_date:
            kind = "datetime"

        elif not is_scalar and (
            is_graphiti or is_schema or is_cls
        ):
            kind = "object"

            if not is_graphiti:
                setattr(origin, "__params__", args)

        return cls(
            base=origin,
            args=args,
            kind=kind,
            union=None,
            **common,
        )

    @classmethod
    def normalize_types(
        cls,
        schema: Type,
        skip_types: list | None = None
    ) -> tuple["UnwrappedType", ...]:
        from ..schemas import PyonirSchema, PyonirDTO
        from typing import ClassVar, get_origin

        params = {}
        skip_types = tuple(skip_types or [PyonirSchema, PyonirDTO])
        empty = inspect.Parameter.empty

        # Discover class-level fields.
        for base in reversed(schema.__mro__):
            if base in skip_types:
                continue

            for name, tp in get_declared_type_hints(base).items():
                if name.startswith("_"):
                    continue

                if get_origin(tp) is ClassVar:
                    params.pop(name, None)
                    continue

                params[name] = (tp, getattr(base, name, empty))

        # Discover constructor-level fields.
        sig = cls.constructor_signature(schema)
        hints = get_type_hints(schema.__init__, include_extras=True)

        for name, param in sig.parameters.items():
            if name == "self" or name.startswith("_"):
                continue

            if param.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD
            ):
                continue

            tp = hints.get(name, param.annotation)

            if tp is empty:
                continue

            params[name] = (tp, param.default)

        # Normalize each discovered field once.
        return tuple(
            cls.from_type(
                tp,
                column_name=name,
                default=default,
                skip_types=skip_types
            )
            for name, (tp, default) in params.items()
        )


    def has_constraint(self, constraint_type: type) -> bool:
        return any(
            isinstance(c, constraint_type)
            for c in self.constraints
        )

    @staticmethod
    @lru_cache(maxsize=512)
    def constructor_signature(cls: PyonirSchema) -> inspect.Signature:
        """Return the cached signature of the target class constructor."""
        return inspect.signature(cls.__init__)

    @staticmethod
    @lru_cache(maxsize=512)
    def field_lookup(schema: PyonirSchema) -> frozenset[str]:
        """Return a cached lookup of declared field names."""
        return frozenset(f.column_name for f in schema.fields())

    @staticmethod
    @lru_cache(maxsize=512)
    def convert_dto(schema: type) -> type[PyonirDTO]:
        from ..schemas import PyonirDTO

        if issubclass(schema, PyonirDTO):
            return schema

        return type(
            schema.__name__,
            (schema, PyonirDTO),
            {
                "__module__": schema.__module__,
                "__doc__": schema.__doc__,
                "__qualname__": schema.__qualname__,
            }
        )


@dataclass
class UnwrappedFunction:
    name: str
    func: Callable
    params: list[UnwrappedType] = field(default_factory=list)
    returns: UnwrappedType | None = None

    @classmethod
    def from_callable(
        cls,
        func: Callable,
        skip_types: list | None = None,
    ) -> "UnwrappedFunction":

        return cls(
            name=getattr(func, "__name__", type(func).__name__),
            func=func,
            params=UnwrappedType.normalize_params(
                func,
                skip_types=skip_types,
            ),
            returns=UnwrappedType.normalize_return(
                func,
                skip_types=skip_types,
            ),
        )

    @property
    def param_map(self) -> dict[str, UnwrappedType]:
        return {
            param.column_name: param
            for param in self.params
        }


def is_iterable(tp):
    origin = get_origin(tp) or tp
    return isinstance(origin, type) and issubclass(origin, ABCIterable) and not issubclass(origin, (str, bytes))

def is_generator(tp):
    origin = get_origin(tp) or tp
    return isinstance(origin, type) and issubclass(origin, ABCGenerator)

def is_mappable_type(tp):
    if tp == dict: return True
    origin = get_origin(tp)
    return isinstance(origin, type) and issubclass(origin, ABCMapping)

def is_scalar_type(tp):
    sclrs = (int, float, str, bool, EnumType)
    return tp in sclrs or (isinstance(tp, type) and issubclass(tp, sclrs)) or isinstance(tp, sclrs)

def is_integer_enum(enum_tp):
    return issubclass(enum_tp, IntEnum)

def is_string_enum(enum_tp):
    return issubclass(enum_tp, StrEnum)

def is_custom_class(tp):
    return isinstance(tp, type) and not tp.__module__ == "builtins"

def is_optional_type(tp):
    return get_origin(tp) is Union and type(None) in get_args(tp)


def lookup_fk(value: str, app_ctx: AppCtx | None = None):
    from ..core.parser import LookupFileReference
    is_str = isinstance(value, str)
    is_json = value.strip().startswith(('{','[')) if is_str else False
    if is_str and LookupFileReference.has_ref(value):
        lfr = LookupFileReference.from_ref(value=value, app_ctx=app_ctx)
        ...
    if is_json:
        try:
            return json.loads(value)
        except Exception:
            pass
    return value

def dto_mapper(input_value: Any, cls: type) -> object:
    from ..core.parser import PyonirFile
    from ..core.query import Graphiti

    is_file = isinstance(input_value, PyonirFile)
    data = input_value.data if is_file else input_value
    if isinstance(cls, Graphiti):
        return cls.create(data)
    dto = UnwrappedType.convert_dto(cls)
    res = dto(**data)
    return res

def xdto_mapper(input_value: Union[Any, PyonirFile], cls: Union['BaseSchema', UnwrappedType, type]) -> object:
    from ..schemas import PyonirSchema
    from ..utils import get_attr, set_attr
    from ..core.parser import PyonirFile

    is_file = isinstance(input_value, PyonirFile)

    # Normalize output type
    unwrapped_type: UnwrappedType = cls if isinstance(cls, UnwrappedType) else UnwrappedType.from_type(cls)

    if unwrapped_type.mapper_fn:
        return unwrapped_type.mapper_fn(input_value)

    if unwrapped_type.is_scalar:
        return unwrapped_type.coerce_value(input_value)

    if unwrapped_type.is_graphiti:
        gres = unwrapped_type.base.create(input_value.data if is_file else input_value)
        return gres.__as_scalr__ or gres

    if unwrapped_type.is_schema or unwrapped_type.is_object:
        # assign primary fields
        processed = set()

        cls_args = {"_skip_coerce":True} if unwrapped_type.is_schema else {}
        field_hints: tuple[UnwrappedType] = unwrapped_type.args
        alias_keymap = unwrapped_type.base.__alias__ if hasattr(unwrapped_type.base, '__alias__') else {}
        is_frozen = unwrapped_type.base.__frozen__ if hasattr(unwrapped_type.base, '__frozen__') else False

        # normalize data source
        nested_key = getattr(cls, '__nested_field__', None)
        nested_data = get_attr(input_value, nested_key) if nested_key else {}
        data = get_attr(input_value, 'data') or {}
        vectors = (nested_data, data, input_value)

        for hint in field_hints:
            name = hint.column_name
            if hint.is_private: continue
            value = None
            alias_key = get_attr(alias_keymap, name, None)
            for vector in vectors:
                value = get_attr(vector, alias_key or name)
                if value is not None: break
            value = hint.coerce_value(value, enforce_type=False)
            set_attr(cls_args, name, value)
            processed.add(name)

        res: PyonirSchema = unwrapped_type.base(**cls_args)

        if not is_frozen:
            for key, value in data.items():
                if isinstance(getattr(cls, key, None), property): continue  # skip properties
                if not value or key in processed or key[0] == '_': continue  # skip private or declared attributes
                setattr(res, key, value)
    else:
        raise TypeError(f"Unknown mapper type {unwrapped_type}")
    return res

def dict_to_class(data: dict, name: Union[str, callable] = None, deep: bool = True) -> object:
    """
    Converts a dictionary into a class object with the given name.

    Args:
        data (dict): The dictionary to convert.
        name (str): The name of the class.
        deep (bool): If True, convert all dictionaries recursively.
    Returns:
        object: An instance of the dynamically created class with attributes from the dictionary.
    """
    # Dynamically create a new class
    cls = type(name or 'T', (object,), {}) if not callable(name) and deep!='update' else name

    # Create an instance of the class
    instance = cls() if deep!='update' else cls
    setattr(instance, 'update', lambda d: dict_to_class(d, instance, 'update') )
    # Assign dictionary keys as attributes of the instance
    for key, value in data.items():
        if isinstance(getattr(cls, key, None), property): continue
        if deep and isinstance(value, dict):
            value = dict_to_class(value, key)
        setattr(instance, key, value)

    return instance



def get_declared_type_hints(cls: type) -> dict:
    annotations = cls.__dict__.get("__annotations__", {})
    import sys

    if not annotations:
        return {}

    module = sys.modules[cls.__module__]

    class _AnnotationHolder:
        pass

    _AnnotationHolder.__annotations__ = annotations
    try:
        return get_type_hints(
            _AnnotationHolder,
            globalns=vars(module),
            localns=dict(vars(cls)),
            include_extras=True,
        )

    except Exception as e:
        raise e