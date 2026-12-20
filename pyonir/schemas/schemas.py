from __future__ import annotations

from dataclasses import dataclass, replace, is_dataclass
from pathlib import Path
from typing import Any, ClassVar

from pyonir.core.mappers import UnwrappedType
from pyonir.types import PyonirProtocol

PK_ATTR: str = "__pk__"
MISSING = object()

@dataclass(frozen=True)
class PyonirMetaConfig:
    coerce: bool = True
    """Modifies input into annotated field type"""
    strict: bool = False
    """Field value must match annotated type"""

class PyonirMeta(type):

    __meta_config__: PyonirMetaConfig = PyonirMetaConfig()

    def __new__(mcls, name, bases, namespace, *, coerce=None, strict=None, **kwargs):
        cls = super().__new__(mcls, name, bases, namespace, **kwargs)

        config = cls.__meta_config__

        cls.__meta_config__ = replace(
            config,
            coerce=config.coerce if coerce is None else coerce,
            strict=config.strict if strict is None else strict,
        )
        # cls = dataclass(cls)
        return cls

    def __call__(cls, *args, **kwargs):
        # args, kwargs, extra_kwargs = cls.normalize_constructor_args(cls, *args, **kwargs)
        args, kwargs, extra_kwargs = UnwrappedType.normalize_constructor_args(cls, *args, **kwargs)

        instance = super().__call__(*args, **kwargs)
        for name, value in extra_kwargs.items():
            setattr(instance, name, value)
        return instance

    @staticmethod
    def normalize_constructor_args(schema, *args, **kwargs) -> tuple[tuple, dict, dict]:
        """Normalize constructor arguments before instance initialization.

        Bind positional and keyword arguments to the target class's constructor
        signature, coerce and validate supplied field values according to the
        class configuration, and resolve omitted Pyonir-managed default factories.

        Preserve the author's constructor signature, argument requirements,
        native defaults, and dataclass configuration.

        Returns:
            A tuple containing the normalized positional and keyword arguments.

        Raises:
            TypeError: If argument binding or field type validation fails.
        """
        from inspect import Parameter
        from ..utils import get_attr
        config = schema.__meta_config__
        sig = UnwrappedType.constructor_signature(schema)
        field_columns: list[UnwrappedType] = schema.fields()
        field_names = UnwrappedType.field_lookup(schema)
        if not args and not kwargs and not field_columns:
            sig.bind(None)
            return (), {}, {}

        _args = []
        _kwargs = {}
        _extra_kwargs = {}
        _max = len(args)
        _default_param = Parameter("missing", kind=Parameter.VAR_KEYWORD)
        indx = -1
        coerce_mode = config.coerce or config.strict
        enforce_type = config.strict
        nested_key = getattr(schema, '__nested_key__', None) # access path to nested target data
        nested_target = get_attr(kwargs, nested_key) or {}
        is_frozen = schema.is_frozen()

        for field in field_columns:
            name = field.column_name
            param = sig.parameters.get(name) or _default_param
            _value = kwargs.get(name, MISSING)
            # indx = field.parameter_index
            if field.is_generated and _value is MISSING: continue
            if not field.is_generated:
                indx+=1
                if _value is MISSING:
                    # _value = (args[indx] if args and indx is not None else MISSING)
                    _value = (args[indx] if args and indx<_max else MISSING)
                if _value is MISSING:
                    _value = nested_target.get(name, MISSING)
                if field.optional and _value is MISSING:
                    _value = field.default_value
            if _value is MISSING:
                if enforce_type:
                    raise TypeError(
                        f"{schema.__name__}() missing required field: {name!r}"
                    )
                continue
            value = field.coerce_value(_value, enforce_type=enforce_type) if coerce_mode else _value

            if param.kind in (Parameter.VAR_POSITIONAL, Parameter.POSITIONAL_ONLY, Parameter.POSITIONAL_OR_KEYWORD):
                _args.append(value)
            elif param.kind in (Parameter.VAR_KEYWORD, Parameter.KEYWORD_ONLY):
                if field.is_generated:
                    _extra_kwargs[name] = value
                else:
                    _kwargs[name] = value
        if not is_frozen:
            _extra_kwargs.update({
                name: value
                for name, value in kwargs.items()
                if name not in field_names
                and name not in sig.parameters
            })
        bound = sig.bind(None, *_args, **_kwargs)

        return bound.args[1:], bound.kwargs, _extra_kwargs

class PyonirDTO(metaclass=PyonirMeta):
    _pyonir_app: PyonirProtocol | None = None
    """pyonir application"""
    _fields: ClassVar[tuple[UnwrappedType, ...] | None] = ()
    _file_directory: ClassVar[tuple[str, ...]] = ()
    _file_name: str | None = None
    _file_path: Path | None = None
    """absolute file path to write schema instance on disk"""
    _is_frozen: bool = False

    def __init_subclass__(cls,*,
                          coerce: bool | None = None,
                          strict: bool | None = None,
                          frozen: bool | None = None,
                          file_name: str|None = None, **kwargs):
        super().__init_subclass__(**kwargs)
        cls._is_frozen = frozen or cls._is_frozen
        cls._file_name = file_name or cls._file_name
        cls._fields = None

    def __init__(self, *args, **data):
        for field in self.fields():
            name = field.column_name
            value = data[name] if name in data else None
            setattr(self, name, value)

    @property
    def file_path(self): return self._file_path

    @property
    def pyonir_app(self) -> PyonirProtocol:
        from ..core.context import get_current_app
        if self._pyonir_app is not None:
            return self._pyonir_app
        return get_current_app()

    def set_app(self, app: PyonirProtocol) -> None:
        self._pyonir_app = app

    def set_file_path(self, file_path: str | Path):
        self._file_path = Path(file_path)

    def set_file_name(self, file_name: str):
        self._file_name = file_name

    def to_dict(self, **kwargs) -> dict[str, Any]:
        """Serialize the user, excluding sensitive fields by default."""
        from ..utils import to_dict
        return to_dict(self, **kwargs)

    @classmethod
    def is_frozen(cls):
        return cls._is_frozen

    @classmethod
    def file_name(cls):
        return cls._file_name

    @classmethod
    def fields(cls):
        if cls._fields is None:
            cls._fields = UnwrappedType.setup_type_contract(cls)
        return cls._fields

    @classmethod
    def from_file(cls, file_path: str, app_ctx=None) -> PyonirDTO:
        """Create an instance from a file path."""
        from ..core.parser import PyonirFile
        dto_data_file = PyonirFile(file_path, app_ctx=app_ctx)
        dto_ins = dto_data_file.to_schema(cls)
        dto_ins.set_file_path(file_path)
        return dto_ins

    @staticmethod
    def generate_uuid(from_string: str = None) -> str:
        import base64
        import hashlib
        import uuid
        if from_string:
            keys = from_string.encode("utf-8")
            hkeys = hashlib.sha256(keys).hexdigest().encode()
            return base64.urlsafe_b64encode(hkeys).decode()[:9]
        return uuid.uuid4().hex


class PyonirSchema(PyonirDTO):

    _table_name: str | None = None
    """schema table name"""
    _fk_columns: list[UnwrappedType] = []
    _unique_keys: list[tuple[str, ...]] | None = []
    _pk_columns: tuple[str, ...] = ()
    _pk_column: str = "id"
    _index_column: list[str] | None = None
    _sqla_table = None

    def __init__(self, *args, **data):
        pkv = data.pop(PK_ATTR, None)
        super().__init__(**data)
        if pkv is not None:
            self.set_primary_key(pkv)

    def __init_subclass__(cls,*,
                        table_name: str|None = None,
                        lookup_key: str|None = None,
                        unique: list[tuple[str, ...] | str] | None = None,
                        **kwargs):

        super().__init_subclass__(**kwargs)
        from .column_types import (
            PyonirForeignKeyConstraint,
            PyonirIndexConstraint,
            PyonirPrimaryKeyConstraint,
            PyonirUniqueConstraint,
        )
        cls._lookup_key = lookup_key
        cls.assign_pk_id_column()
        cls.assign_lookup_key_constraint()
        cls._table_name =  table_name or cls.__dict__.get("_table_name") or cls.__name__.lower()
        unique_keys = dict.fromkeys(
            (key,) if isinstance(key, str) else tuple(key)
            for key in (unique or ())
        )
        fk_columns = []
        indexes = []
        primary_keys = []
        # slots = []
        for column in cls.table_columns():
            # slots.append(column.column_name)
            if column.column_name == cls._lookup_key:
                unique_keys[(column.column_name,)] = None

            if issubclass(column.base, PyonirSchema):
                fk_columns.append(column)

            for constraint in column.constraints:

                if isinstance(constraint, PyonirUniqueConstraint):
                    unique_keys[(column.column_name,)] = None

                elif isinstance(constraint, PyonirIndexConstraint):
                    indexes.append(column.column_name)

                elif isinstance(constraint, PyonirPrimaryKeyConstraint):
                    primary_keys.append(column.column_name)

                elif isinstance(constraint, PyonirForeignKeyConstraint):
                    fk_columns.append(column)

        cls._unique_keys = list(unique_keys)
        cls._index_column = indexes
        cls._fk_columns = fk_columns
        cls._pk_columns = tuple(primary_keys)
        cls._pk_column = "_".join(cls._pk_columns).lower()
        # cls.__slots__ = tuple(slots)

        if cls._lookup_key:
            if (cls._lookup_key,) not in cls._unique_keys:
                raise ValueError(
                    f"Lookup field {cls._lookup_key!r} "
                    "must be individually unique"
                )

    @classmethod
    def fks(cls):
        return cls._fk_columns

    @classmethod
    def index_column(cls):
        """Return the schema's configured index column."""
        return cls._index_column

    @classmethod
    def lookup_key(cls) -> str | None:
        """Return the schema's unique lookup key."""
        return cls._lookup_key

    @classmethod
    def pk_column(cls):
        """Return the schema's primary key column."""
        return cls._pk_column

    @classmethod
    def pk_columns(cls):
        """Return all primary key columns."""
        return cls._pk_columns

    @classmethod
    def table_columns(cls) -> tuple[UnwrappedType, ...]:
        """Return all registered table columns."""
        return cls.fields()

    @classmethod
    def table_name(cls):
        """Return the schema's database table name."""
        return cls._table_name

    @classmethod
    def unique_keys(cls):
        """Return the schema's unique key definitions."""
        return cls._unique_keys

    @classmethod
    def sql_after_create_table(cls, dbc: PyonirDatabaseService) -> None:
        """Execute custom SQL operations after table initialization.

        Override this lifecycle hook to configure database-specific
        indexes, triggers, views, or other SQL operations not managed
        by the schema generator.

        Implementations should be idempotent because this hook may
        execute more than once.
        """

    @classmethod
    def assign_lookup_key_constraint(cls) -> None:
        from .column_types import PyonirUniqueConstraint
        if cls._lookup_key is not None:
            for tc in cls.table_columns():
                if tc.column_name != cls._lookup_key: continue
                if PyonirUniqueConstraint not in tc.constraints:
                    tc.constraints = (
                        *tc.constraints,
                        PyonirUniqueConstraint,
                    )
                tc.is_generated = True

    @classmethod
    def assign_pk_id_column(cls) -> None:
        """Assign a default auto-incrementing integer primary key.

        Adds an integer `id` column when the schema does not declare
        a primary key. Existing primary-key declarations are preserved,
        including composite primary keys.

        Raises:
            ValueError: If an existing id column is not a primary key.
        """
        from pyonir.core.mappers import UnwrappedType

        from .column_types import PyonirPrimaryKeyConstraint, pk

        columns = cls.table_columns()

        if any(
            isinstance(constraint, PyonirPrimaryKeyConstraint)
            for column in columns
            for constraint in column.constraints
        ):
            return

        if any(column.column_name == "id" for column in columns):
            raise ValueError(
                f"{cls.__name__}.id exists but is not a primary key"
            )

        id_column = UnwrappedType.from_type(tp=pk[int | None], column_name="id")
        id_column.is_generated = True
        cls._fields = (id_column,) + cls._fields

    def primary_key(self) -> tuple[str, ...]:
        """returns the primary key field value"""
        return tuple(getattr(self, pk, "") for pk in self._pk_columns)

    def set_primary_key(self, pk_column_integer: int):
        """sets primary key"""
        setattr(self, self._pk_column, pk_column_integer)

    def save_to_file(self, file_path: Path | None = None):
        """Saves schema to file system"""
        from ..utils import create_file

        self._file_path = Path(file_path) if file_path is not None else self._file_path or self.resolve_file_path()
        exclude_keys = ["id"] if self._lookup_key else None
        file_data = self.to_dict(obfuscate=False, exclude=exclude_keys)

        for fk in self.fks():
            name = fk.column_name
            related = getattr(self, name, None)

            if related is None:
                file_data[name] = None
                continue

            if not isinstance(related, PyonirSchema):
                # Existing scalar FK or stored reference.
                file_data[name] = related
                continue

            if related._lookup_key:
                # Static lookup records are not rewritten.
                reference = str(related._lookup_table_ref_url())

            else:
                # Recursively persist related object.
                # use main schema pk value as the fk file name to show relationship
                fk_file_path = related.resolve_file_path()
                related.save_to_file(fk_file_path)
                reference = str(related._lookup_table_ref_url())

            file_data[name] = reference

        return create_file(str(self.file_path), file_data)

    def resolve_file_path(self) -> Path:
        root = Path(self.pyonir_app.datastore_dirpath) / self._table_name

        # Partition directory
        directory_keys = self._file_directory

        if directory_keys:
            values = tuple(
                getattr(self, key)
                for key in directory_keys
            )
            root /= self._storage_key(*values)

        # Filename
        if self._file_name is not None:
            filename = self._file_name

            # A fixed filename must be a single path component
            if (
                not filename
                or filename in {".", ".."}
                or Path(filename).name != filename
                or "/" in filename
                or "\\" in filename
            ):
                raise ValueError("Invalid fixed filename")

        else:
            pk = self.primary_key()

            if pk is None:
                raise ValueError(
                    f"{type(self).__name__} requires a "
                    "primary key or fixed filename"
                )

            values = pk if isinstance(pk, tuple) else (pk,)
            filename = f"{self._storage_key(*values)}.json"

        return root / filename

    def _lookup_table_ref_url(self) -> LookupFileReference | None:
        from ..core.parser import LookupFileReference
        lookup_key = self._lookup_key

        if lookup_key is not None:
            value = getattr(self, lookup_key, None)

            if value is None or value == "":
                raise ValueError(
                    f"{type(self).__name__}.{lookup_key} "
                    "must have a value"
                )

            _fn = getattr(self, lookup_key, '').lower().replace(',','').replace(' ','_')
            self.set_file_name(f"{_fn}.json")
            path = self._file_path or self.resolve_file_path()
            self.set_file_path(path)

            if not path.exists():
                self.save_to_file()

        return LookupFileReference(
            app_ctx=self.pyonir_app.app_ctx,
            table=self._table_name,
            filename=self.file_path.name,
            lookup_field=self._lookup_key,
        )

    @staticmethod
    def _storage_key(*values) -> str:
        """
        Create a deterministic, filesystem-safe key.
        """
        import hashlib
        import json
        import re

        if any(v is None for v in values):
            raise ValueError("Storage key cannot contain None")

        # Keep simple identifiers human-readable
        if len(values) == 1:
            value = str(values[0])
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", value):
                return value

        # Canonical encoding for composite or unsafe values.
        payload = json.dumps(
            values,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
            default=str,
        ).encode("utf-8")

        return hashlib.blake2b(payload,
                            digest_size=16,
                            person=b"pyonir-pk-v1",).hexdigest()