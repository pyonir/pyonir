from __future__ import annotations
import os
from pathlib import Path
from typing import ClassVar

# from pyonir import Pyonir
from ..core.context import get_current_app
from ..types import PyonirProtocol

PK_ATTR: str = "__pk__"

class PyonirDTO:
    _pyonir_app: PyonirProtocol | None = None
    """pyonir application"""
    _file_directory: ClassVar[tuple[str, ...]] = ()
    _file_name: str | None = None
    _file_path: Path | None = None
    """absolute file path to write schema instance on disk"""

    def __init_subclass__(cls,*, file_name: str|None = None, **kwargs):
        super().__init_subclass__(**kwargs)
        cls._file_name = file_name

    @classmethod
    def from_file(cls, file_path: str, app_ctx=None) -> 'PyonirDTO':
        """Create an instance from a file path."""
        from ..core.parser import PyonirFile
        dsr_file = PyonirFile(file_path, app_ctx=app_ctx)
        return dsr_file.to_schema(cls)

    @staticmethod
    def generate_uuid(from_string: str = None) -> str:
        import uuid, base64, hashlib
        if from_string:
            keys = from_string.encode("utf-8")
            hkeys = hashlib.sha256(keys).hexdigest().encode()
            return base64.urlsafe_b64encode(hkeys).decode()[:9]
        return uuid.uuid4().hex

class PyonirSchema(PyonirDTO):

    _table_name: str | None = None
    """schema table name"""
    _table_columns: list[UnwrappedType] = []
    _fk_columns: list[UnwrappedType] = []
    _unique_keys: list[str] = []
    _pk_columns: tuple[str] = ()
    _pk_column: str = "id"
    _index_column: list[str] | None = None

    def __init_subclass__(cls,*, table_name: str|None = None, lookup_key: str|None = None, **kwargs):
        super().__init_subclass__(**kwargs)
        from .column_types import PyonirForeignKeyConstraint, PyonirUniqueConstraint, PyonirIndexConstraint, PyonirPrimaryKeyConstraint
        from pyonir.core.mappers import UnwrappedType
        cls._lookup_key = lookup_key
        cls._table_columns = UnwrappedType.normalize_types(cls)
        cls._table_name =  table_name or cls.__dict__.get("_table_name") or cls.__name__.lower()
        unique_keys = []
        fk_columns = []
        indexes = []
        primary_keys = []

        for column in cls._table_columns:
            if column.column_name == cls._lookup_key:
                unique_keys.append(cls._lookup_key)

            if issubclass(column.base, PyonirSchema):
                fk_columns.append(column)

            for constraint in column.constraints:

                if isinstance(constraint, PyonirUniqueConstraint):
                    unique_keys.append(column.column_name)

                elif isinstance(constraint, PyonirIndexConstraint):
                    indexes.append(column.column_name)

                elif isinstance(constraint, PyonirPrimaryKeyConstraint):
                    primary_keys.append(column.column_name)

                elif isinstance(constraint, PyonirForeignKeyConstraint):
                    fk_columns.append(column)

        cls._unique_keys = unique_keys
        cls._index_column = indexes
        cls._fk_columns = fk_columns
        cls._pk_columns = tuple(primary_keys or ['id'])
        cls._pk_column = "_".join(cls._pk_columns).lower()

        if cls._lookup_key:
            if cls._lookup_key not in cls._unique_keys:
                raise ValueError(
                    f"Lookup field {cls._lookup_key!r} "
                    "must be individually unique"
                )

    @classmethod
    def table_columns(cls):
        return cls._table_columns

    @classmethod
    def fks(cls):
        return cls._fk_columns

    @property
    def file_path(self): return self._file_path

    @property
    def pyonir_app(self) -> PyonirProtocol:
        if self._pyonir_app is not None:
            return self._pyonir_app

        return get_current_app()

    def primary_key(self, value = None):
        if value:
            self._pk_column = value
        return getattr(self, self._pk_column, None)

    def set_app(self, app: "Pyonir") -> None:
        self._pyonir_app = app

    def set_file_path(self, file_path: str | Path):
        self._file_path = Path(file_path)

    def set_file_name(self, file_name: str):
        self._file_name = file_name

    def save_to_file(self, file_path: Path | None = None):
        """Saves schema to file system"""
        from ..utils import create_file, to_dict
        from ..core.parser import LookupFileReference

        self._file_path = Path(file_path) if file_path is not None else self._file_path or self.resolve_file_path()
        file_data = to_dict(self, obfuscate=False)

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
                fk_file_path = os.path.join(data_path, related._file_name)
                related.save_to_file(fk_file_path)
                reference = LookupFileReference(table=related._table_name, filename=related._file_name)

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
    
        if lookup_key is None:
            return None
    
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
            value='',
            app_ctx=self.pyonir_app.app_ctx,
            table=self._table_name,
            filename=Path(path).name,
            lookup_field=lookup_key,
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
            default=str,
        ).encode("utf-8")

        return hashlib.sha256(payload).hexdigest()
