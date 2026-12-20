from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from collections.abc import Generator as ABCGenerator
from collections.abc import Iterable as ABCIterable
from collections.abc import Mapping as ABCMapping
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime
from enum import EnumType, IntEnum, StrEnum
from functools import lru_cache
from types import NoneType, UnionType
from typing import (
    Annotated,
    Any,
    Union,
    get_args,
    get_origin,
    get_type_hints,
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
    is_init: bool = False
    is_constructor_arg: bool = False
    parameter_kind: Any = None
    parameter_index: int | None = None
    is_scalar: bool = False
    is_generated: bool = False
    constraints: tuple = field(default_factory=tuple)
    _default_value: Any = inspect.Parameter.empty
    _is_fk: bool = False

    def __repr__(self) -> str:
        from ..schemas.column_types import (
            PyonirForeignKeyConstraint,
            PyonirIndexConstraint,
            PyonirPrimaryKeyConstraint,
            PyonirUniqueConstraint,
        )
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

        if self.is_object:
            if self.is_fk and isinstance(value, str):
                cls_ins = UnwrappedType.verify_lookup_reference(value, cls=self.base, is_schema=self.is_schema)
                return cls_ins

            return value if has_container_type else dto_mapper(value, self.base)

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
    def verify_lookup_reference(value, cls, is_schema: bool = False):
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
            except Exception:
                pass
        cls_ins = dto_mapper(v, cls)
        if is_lfr and is_schema: cls_ins.set_file_path(lfr.path)
        return cls_ins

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
    ) -> list[UnwrappedType]:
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
    ) -> UnwrappedType | None:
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
    ) -> UnwrappedType:

        # from ..core.query import Graphiti
        from ..schemas import PyonirSchema

        # --- Metadata ---
        tp, constraints = cls.extract_metadata(tp)

        # --- Type inspection ---
        origin = get_origin(tp) or tp
        is_union = origin in (Union, UnionType)
        skip_type_args = (
            tp in skip_types if skip_types else False
        )

        is_date = tp is datetime and not is_union
        is_cls = not is_date and is_custom_class(tp)
        is_scalar = is_scalar_type(tp)
        is_schema = (
            issubclass(tp, PyonirSchema)
            if is_cls and not is_union
            else False
        )


        # --- Arguments ---
        if skip_type_args:
            args = ()
        elif is_schema:
            args = tp.table_columns()
        elif hasattr(tp, "__params__"):
            args = tp.__params__
        elif is_cls:
            args = cls.setup_type_contract(tp, skip_types=skip_types)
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
            is_schema or is_cls
        ):
            kind = "object"

            origin.__params__ = args

        return cls(
            base=origin,
            args=args,
            kind=kind,
            union=None,
            **common,
        )

    @staticmethod
    def normalize_constructor_args(schema, *args, **kwargs) -> tuple[tuple, dict, dict]:
        from inspect import Parameter

        from ..utils import get_attr


        field_columns = schema.fields()
        field_names = UnwrappedType.field_lookup(schema)

        if not args and not kwargs and not field_columns:
            return (), {}, {}

        config = schema.__meta_config__
        sig = schema.__constructor_signature__


        _args = list()
        _kwargs = {}
        _extra_kwargs = {}

        accepts_var_keyword = schema.__accepts_var_keyword__

        nested_key = getattr(schema, "__nested_key__", None)
        nested_target = get_attr(kwargs, nested_key) or {}

        is_frozen = schema.__dataclass_params__.frozen if is_dataclass(schema) else schema.is_frozen()

        coerce_mode = config.coerce or config.strict
        enforce_type = config.strict

        for field in field_columns:
            name = field.column_name
            param = schema.__constructor_parameters__.get(name)
            positional_index = field.parameter_index
            has_positional = positional_index is not None and positional_index < len(args)

            value = kwargs.get(name) or (args[positional_index] if has_positional else MISSING)

            # --------------------------------------------------
            # Resolve nested values and defaults.
            # --------------------------------------------------
            if value is MISSING and field.is_init:
                value = nested_target.get(name, MISSING)

            if value is MISSING and field.optional:
                value = field.default_value

            if value is MISSING:
                if enforce_type and field.is_init:
                    raise TypeError(
                        f"{schema.__name__}() missing required field: {name!r}"
                    )
                continue

            # --------------------------------------------------
            # Coerce the resolved value.
            # --------------------------------------------------
            if coerce_mode:
                value = field.coerce_value(value, enforce_type=enforce_type)

            # --------------------------------------------------
            # Generated fields are assigned after construction.
            # --------------------------------------------------
            if field.is_generated:
                if value is not MISSING:
                    _extra_kwargs[name] = value
                continue

            if param is not None:
                if param.kind in (
                    Parameter.POSITIONAL_OR_KEYWORD,
                    Parameter.KEYWORD_ONLY,
                ):
                    _kwargs[name] = value

                elif param.kind == Parameter.POSITIONAL_ONLY:
                    # A positional-only value supplied by a nested source
                    # or default must be inserted positionally.
                    if positional_index is not None:
                        if positional_index < len(_args):
                            _args[positional_index] = value
                        elif positional_index == len(_args):
                            _args.append(value)
                        else:
                            raise TypeError(
                                f"Cannot resolve positional parameter {name!r}"
                            )

                elif param.kind == Parameter.VAR_KEYWORD:
                    _kwargs[name] = value

            elif accepts_var_keyword:
                if field.is_constructor_arg:
                    _extra_kwargs[name] = value
                else:
                    _kwargs[name] = value

        # ------------------------------------------------------
        # Preserve additional keyword attributes.
        # ------------------------------------------------------
        if not is_frozen:
            _extra_kwargs.update({
                name: value
                for name, value in kwargs.items()
                if name not in field_names
                and name not in sig.parameters
            })

        # ------------------------------------------------------
        # Validate the final constructor call.
        # ------------------------------------------------------
        bound = sig.bind(None, *_args, **_kwargs)

        return bound.args[1:], bound.kwargs, _extra_kwargs

    @classmethod
    def setup_type_contract(cls, schema: type, skip_types: list | None = None) -> tuple[UnwrappedType, ...]:
        import inspect

        from typing import ClassVar, get_origin, get_type_hints

        from ..schemas import PyonirDTO, PyonirSchema
        from ..core.app import PyonirBase

        empty = inspect.Parameter.empty
        skip_types = tuple(skip_types or (PyonirSchema, PyonirDTO, PyonirBase))

        # --------------------------------------------------
        # 1. Resolve constructor metadata.
        # --------------------------------------------------
        sig = cls.constructor_signature(schema)
        hints = get_type_hints(schema.__init__, include_extras=True)

        signature_params = sig.parameters

        # Keep every explicit parameter, regardless of annotation.
        constructor_params = {
            name: param
            for name, param in signature_params.items()
            if name != "self"
            and param.kind not in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            )
        }

        # Detect variadic constructor parameters.
        var_positional = next(
            (
                param
                for param in signature_params.values()
                if param.kind == inspect.Parameter.VAR_POSITIONAL
            ),
            None,
        )

        var_keyword = next(
            (
                param
                for param in signature_params.values()
                if param.kind == inspect.Parameter.VAR_KEYWORD
            ),
            None,
        )

        # Positional indexes follow the actual constructor signature.
        positional_parameters = tuple(
            name
            for name, param in constructor_params.items()
            if param.kind in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
        )

        positional_indexes = {
            name: index
            for index, name in enumerate(positional_parameters)
        }

        # --------------------------------------------------
        # 2. Discover class annotations across the MRO.
        # --------------------------------------------------
        params = {}

        for base in reversed(schema.__mro__):
            if base in skip_types:
                continue

            for name, tp in get_declared_type_hints(base).items():
                if name.startswith("_"):
                    continue

                if get_origin(tp) is ClassVar:
                    params.pop(name, None)
                    continue

                params[name] = (
                    tp,
                    getattr(base, name, empty),
                )
                if name not in positional_indexes:
                    positional_indexes[name] = len(positional_indexes)

        # --------------------------------------------------
        # 3. Merge typed constructor-only parameters.
        # --------------------------------------------------
        for name, param in constructor_params.items():
            tp = hints.get(name, param.annotation)

            # Constructor parameters without annotations can still
            # describe existing schema fields, but cannot introduce
            # new typed schema fields.
            if tp is empty:
                continue

            params[name] = (tp, param.default)

        # --------------------------------------------------
        # 4. Normalize fields and attach constructor metadata.
        # --------------------------------------------------
        normalized = []

        for name, (tp, default) in params.items():
            field = cls.from_type(
                tp,
                column_name=name,
                default=default,
                skip_types=skip_types,
            )
            param = constructor_params.get(name)
            field.parameter_index = positional_indexes.get(name)
            field.is_constructor_arg = param is not None

            # Explicit constructor parameter.
            if param is not None:
                field.is_init = True
                field.parameter_kind = param.kind

            # Fields can be passed through **kwargs.
            elif var_keyword is not None:
                field.is_init = True
                field.parameter_kind = inspect.Parameter.VAR_KEYWORD

            # Otherwise this is a schema field, not a constructor field.
            else:
                field.is_init = False
                field.parameter_kind = None

            normalized.append(field)

        # --------------------------------------------------
        # 5. Store the constructor contract on the schema.
        # --------------------------------------------------
        schema.__constructor_signature__ = sig
        schema.__constructor_parameters__ = constructor_params
        schema.__positional_parameters__ = positional_parameters
        schema.__accepts_var_positional__ = var_positional is not None
        schema.__accepts_var_keyword__ = var_keyword is not None

        return tuple(normalized)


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
    ) -> UnwrappedFunction:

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
    # if is_str and LookupFileReference.has_ref(value):
    #     lfr = LookupFileReference.from_ref(value=value, app_ctx=app_ctx)
    if is_json:
        try:
            return json.loads(value)
        except Exception:
            pass
    return value

def dto_mapper(input_value: Any, cls: type) -> object:
    from ..core.graphiti import Graphiti
    from ..core.parser import PyonirFile

    is_file = isinstance(input_value, PyonirFile)
    data = input_value.data if is_file else input_value
    if isinstance(cls, Graphiti):
        return cls.create(data)
    dto = UnwrappedType.convert_dto(cls)
    res = dto(**data)
    return res

def dict_to_class(data: dict, name: str | callable = None, deep: bool = True) -> object:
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
    instance.update = lambda d: dict_to_class(d, instance, 'update')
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