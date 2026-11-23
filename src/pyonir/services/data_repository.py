from __future__ import annotations
import logging
import os
import sqlite3
from abc import abstractmethod, ABC
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Dict, Optional, Type, Union, Iterator, Generator, List, Callable, Tuple, Iterable, T
from urllib.parse import quote_plus

from ..core.query import query_fs
from ..core.mappers import dto_mapper, UnwrappedType
from ..schemas.schema_base import PyonirSchema


class EnvConfig:
    """Application configuration values loaded from environment variables.

    This class defines all required configuration fields for the application,
    including feature flags and database connection settings.
    """
    salt: str
    """Secret salt value used for hashing and security operations."""
    use_ssl: bool
    """Enable or disable SSL for the application."""
    use_themes: bool
    """Enable or disable application theme support."""

    def add(self, key: str, value: Any, is_nested: bool = False) -> None:
        """Adds a configuration value to the environment settings."""
        from ..utils import set_attr
        set_attr(self, key, value)

    @classmethod
    def from_path(cls, path=".env") -> 'DynamicDictObject':
        from ..utils import load_env
        return load_env(path)

class Driver(StrEnum):
    MEMORY = ':memory:'
    SQLITE = 'sqlite'
    FILE_SYSTEM = 'fs'
    POSTGRES = 'postgres'
    MYSQL = 'mysql'
    ORACLE = 'ora'

@dataclass
class DatabaseConfig:
    """Configuration settings for database connections."""
    name: str
    """Logical name for the database."""

    url: str
    """Database connection path or URL.

    For PostgreSQL and MySQL, this is the database name.
    For SQLite, this is the database file path.

    Examples:
        "app_prod"        # PostgreSQL / MySQL database
        "app_dev"         # PostgreSQL / MySQL database
        "data/app.db"     # SQLite file path
    """

    host: str
    """Database server directory path or hostname or IP address.

    Required for networked databases such as PostgreSQL and MySQL.
    Ignored when using SQLite.

    Examples:
        "localhost"
        "127.0.0.1"
        "/path/to/sqlite/dbfile"
        "db.internal"
    """

    port: int | None
    """Port number used to connect to the database server.

    Common default ports:
        5432  # PostgreSQL
        3306  # MySQL

    Ignored when using SQLite.

    Examples:
        5432
        3306
    """

    username: str | None
    """Username for database authentication.

    Required for PostgreSQL and MySQL.
    Not used for SQLite connections.

    Examples:
        "app_user"
        "readonly_user"
    """

    password: str | None
    """Password for database authentication.

    Required for PostgreSQL and MySQL.
    Not used for SQLite connections.

    This value should be provided securely (e.g., environment variables
    or a secrets manager).

    Examples:
        "supersecretpassword"
        "change_me"
    """

    driver: Driver = lambda: Driver.FILE_SYSTEM
    """Database backend / driver identifier.

    Used to determine which database engine to connect to and how to build
    the connection URL.

    Examples:
        "sqlite"
        "postgresql"
        "mysql"
    """


class PyonirDBQuery:
    """Builds SQL string"""

    def __init__(self, db_service: 'PyonirDatabaseService'):
        self.db_service = db_service
        self.sql: str = ""
        self._model: Union[PyonirSchema, Callable] = None
        self._model_aliases = {}
        self._table = None
        self._alias = None
        self._use_transaction: bool = False
        self._delete = []
        self._columns = []
        self._joins = []
        self._where = []
        self._where_filters = []
        self._where_func: Tuple[Callable, Any] = None
        self._params = []
        self._order_by = []
        self._limit = None

    def table(self, model: PyonirSchema, alias: Optional[str] = None):
        self._model = model
        self._table = model.__table_name__
        self._alias = alias or self._table[0]
        self._model_aliases[model] = self._alias
        return self

    def select(self, columns: Optional[Iterable[str]] = None):
        prefix = (self._alias or self._table)
        columns: List[str|UnwrappedType] = columns or self._model.schema_columns()
        for col in columns:
            if col.is_fk or col.is_private: continue
            self._columns.append(f"{prefix}.{col.column_name}")
        return self

    def join_all(self, kind="INNER"):
        from ..utils import get_attr

        fks = self._model.fks()
        root_table_alias = self._model_aliases[self._model]
        for fk_type in fks:
            fk_name = fk_type.column_name
            fk_model = fk_type.base #fk_type if isinstance(fk_type, type) and issubclass(fk_type, PyonirSchema) else None
            if not fk_model: continue
            fk_columns = [col.column_name for col in fk_model.schema_columns()]
            fk_alias = f"{root_table_alias}_{fk_model.__table_name__[0]}"
            fk_pk = get_attr(fk_model,'__primary_key__') or 'id'
            on_expr = f"{root_table_alias}.{fk_name} = {fk_alias}.{fk_pk}"
            self.join(fk_model, on=on_expr, json_object=(fk_name,) + tuple(fk_columns), alias=fk_alias, kind=kind)
        return self

    def join(self, model: PyonirSchema, on: str, kind="INNER", alias: str = None, json_object: tuple[str] = None):
        table_alias = alias or model.__table_name__[0]
        self._model_aliases[model] = table_alias
        self._joins.append(
            f"{kind} JOIN {model.__table_name__} {table_alias} ON {on}"
        )
        # Optional JSON object projection
        if json_object:
            json_alias, *json_cols = json_object
            parts = []
            for col in json_cols:
                parts.append(f"'{col}', {table_alias}.{col}")

            json_sql = f"json_object({', '.join(parts)}) AS {json_alias}"
            self._columns.append(json_sql)
        return self

    def where(self, conditions: Union[List[str], Callable], params: Dict = None):
        if not conditions:
            return self
        nw = [normalize_where_expression(ex) if isinstance(ex, str) else ex for ex in conditions]
        self._where_filters.extend(nw)
        if callable(conditions):
            # conditions param arguments will always contain the list item and executed during mapping
            self._where_func = (conditions, params)
        else:
            if not isinstance(conditions, list):
                raise TypeError("Where expects a list of conditions")
            for condition in conditions:
                self._where.append(condition)
        return self

    def order_by(self, column: str, direction="ASC"):
        prefix = self._alias or self._table
        self._order_by.append(f"{prefix}.{column.name} {direction}")
        return self

    def limit(self, value: int):
        self._limit = value
        return self

    def build(self):
        sql = self._delete if self._delete else ["SELECT", ", ".join(self._columns), "FROM",
               f"{self._table} {self._alias}" if self._alias else self._table]

        if self._joins:
            sql.extend(self._joins)

        if self._where and len(self._where):
            sql.append("WHERE")
            sql.append(" AND ".join(self._where))

        if self._order_by:
            sql.append("ORDER BY")
            sql.append(", ".join(self._order_by))

        if self._limit is not None:
            sql.append("LIMIT ?")
            self._params.append(self._limit)

        self.sql = " ".join(sql)
        return self

    def reset(self):
        self._model_aliases = {}
        self._table = None
        self._alias = None
        self._delete = []
        self._columns = []
        self._joins = []
        self._where = []
        self._params = []
        self._order_by = []
        self._limit = None
        self.sql = ""
        return self

    def delete(self, model: PyonirSchema):
        self.table(model)
        self._delete.append(f"""DELETE FROM {self._table}""")
        return self

    def execute(self) -> Iterator[any]:
        self.db_service.connect()
        if not self.db_service.connection:
            raise RuntimeError("Database connection is not established.")
        if not self.sql:
            self.build()
        cursor = self.db_service.connection.cursor()
        cursor.execute(self.sql, self._params)
        if self._delete:
            self.db_service.connection.commit()
            yield cursor.rowcount
            return
        for row in cursor.fetchall():
            v = dict(row)
            if self._where_func:
                func, fparams = self._where_func
                is_valid = func(v, fparams)
                if not is_valid: continue
            yield self._model(**v)

class PyonirDatabaseService:
    """Database service with env-based config."""
    _drivers = Driver

    def __init__(self, app: Pyonir) -> None:
        from ..utils import get_attr

        db_env_configs = get_attr(app.env, 'database') or {}
        dc = dto_mapper(db_env_configs, DatabaseConfig)

        self.pyonir_app = app
        self.connection: sqlite3.Connection | None = None
        self._query: PyonirDBQuery | None = None
        self._datastore_dirpath: str = ""
        self._dbconfig: DatabaseConfig = dc
        self._schemas = set()
        self._parent_db: 'PyonirDatabaseService' = None

    @property
    def query(self) -> PyonirDBQuery:
        """Get a new query builder instance."""
        if not self._query:
            self._query = PyonirDBQuery(self)
        else:
            self._query.reset()
        return self._query

    @property
    def datastore_path(self):
        """Path to the app datastore directory"""
        return self._datastore_dirpath or self.pyonir_app.datastore_dirpath

    @property
    def db_name(self) -> str:
        return self._dbconfig.name or self.pyonir_app.name

    @property
    def driver(self) -> str:
        return self._dbconfig.driver or Driver.SQLITE.value

    @property
    def host(self) -> str:
        return self._dbconfig.host

    @property
    def port(self) -> Optional[int]:
        return self._dbconfig.port

    @property
    def username(self) -> Optional[str]:
        return self._dbconfig.username

    @property
    def password(self) -> Optional[str]:
        return self._dbconfig.password

    @property
    def url(self) -> str:
        """Return the SQLAlchemy database URL."""
        if self.driver == Driver.SQLITE or self.driver == Driver.FILE_SYSTEM:
            # File-based or in-memory SQLite
            if self.db_name == ":memory:":
                return "sqlite:///:memory:"
            database_dirpath = os.path.join(self.datastore_path, self.db_name)
            return f"{database_dirpath}.db"

        # Networked databases
        auth_creds = ""
        if self.username:
            pwd = quote_plus(self.password or "")
            auth_creds = f"{self.username}:{pwd}@"

        host = self.host or "localhost"
        port = f":{self.port}" if self.port else ""

        return f"{self.driver}://{auth_creds}{host}{port}/{self.db_name}"

    def use(self, db_url: str) -> "PyonirDatabaseService":
        """Creates New database service instance using the given database URL."""
        db_type, database, host, port, username, password = self.parse_db_url(db_url)
        dbc = PyonirDatabaseService(self.pyonir_app)
        dbc.set_driver(db_type)
        dbc.set_dbname(os.path.basename(database))
        dbc.set_datastore_path(os.path.dirname(database))
        dbc.connect()
        dbc._parent_db = self
        return dbc

    def enable_wal(self):
        """Enable WAL (Write-Ahead Logging) for concurrent reads and writes"""
        self.connection.execute("PRAGMA journal_mode=WAL;")
        self.connection.close()
        return self

    def enable_sync(self):
        """Optimize disk synchronization (safe and much faster when combined with WAL)"""
        self.connection.execute("PRAGMA synchronous=NORMAL;")
        self.connection.close()
        return self

    def enable_fks_constraints(self):
        """foreign key constraints are enforced (disabled by default in SQLite)"""
        self.connection.execute("PRAGMA foreign_keys=ON;")
        self.connection.close()
        return self

    def enable_timeout(self):
        """Wait up to 5 seconds (5000ms) for write locks to clear before raising an error"""
        self.connection.execute("PRAGMA busy_timeout=5000;")
        return self

    def set_driver(self, driver: str) -> "PyonirDatabaseService":
        self._dbconfig.driver = Driver(driver)
        return self

    def set_dbname(self, name: str) -> "PyonirDatabaseService":
        self._dbconfig.name = name
        return self

    def set_datastore_path(self, path: str) -> "PyonirDatabaseService":
        self._datastore_dirpath = path
        return self

    # --- Database operations ---
    def exists(self) -> bool:
        """Check if the database exists."""
        if self.driver == Driver.SQLITE or self.driver == Driver.FILE_SYSTEM:
            return os.path.exists(self.url)
        else:
            raise NotImplementedError("Existence check is only implemented for SQLite and File System in this stub.")

    def build_tables_from_models(self, models: List[Type[PyonirSchema]]):
        """Create tables in the database from a list of models."""
        self.connect()
        for model in models:
            self.build_table_from_model(model)
        self.disconnect()
        return self

    def save_schemas_sql(self, dir_path: str):
        for model in self._schemas:
            model.save_sql(model._sql_create_table, "create", dir_path=dir_path)
            model.save_sql(model._sql_upsert, "upsert", dir_path=dir_path)
            model.save_sql(model._sql_insert, "insert", dir_path=dir_path)

    def build_table_from_model(self, model: Type[PyonirSchema]):
        """Create a table in the database."""
        self.execute_sql(model._sql_create_table)
        for fk_type in model.fks():
            # fk_model = fk_type if isinstance(fk_type, type) and issubclass(fk_type, PyonirSchema) else None
            fk_model: UnwrappedType = fk_type.base
            if not fk_model: continue
            self.build_table_from_model(fk_model)
        model.sql_after_create(dbc=self)
        self._schemas.add(model)
        return self

    def get_existing_columns(self, table_name: str) -> Dict[str, str]:
        cursor = self.connection.cursor()
        cursor.execute(f"PRAGMA table_info({table_name});")
        return {row[1]: row[2] for row in cursor.fetchall()}

    def rename_table_columns(self, table_name: str, rename_map: dict):
        """
        Renames columns in database schema table
        :param table_name: database table
        :param rename_map: dict with key as existing column name and value as the new name
        :return:
        """
        cursor = self.connection.cursor()
        existing_cols = self.get_existing_columns(table_name)

        for old_name, new_name in rename_map.items():
            if old_name in existing_cols and new_name not in existing_cols:
                sql = f"ALTER TABLE {table_name} RENAME COLUMN {old_name} TO {new_name};"
                cursor.execute(sql)
                print(f"[RENAME] {old_name} → {new_name}")
        self.connection.commit()

    def add_table_columns(self, table_name: str, column_map: dict):
        """
        Adds new table column in database schema table
        :param table_name: database table
        :param column_map: dict with key as column name and value as the type
        :return:
        """
        cursor = self.connection.cursor()
        existing_cols = self.get_existing_columns(table_name)

        for col, dtype in column_map.items():
            if col not in existing_cols:
                sql = f"ALTER TABLE {table_name} ADD COLUMN {col} {dtype};"
                cursor.execute(sql)
                print(f"[ADD] Column '{col}' added ({dtype})")
        self.connection.commit()

    def get_pk(self, table: str, with_columns: bool = False):
        """Returns the primary key column name of the table."""

        cursor = self.connection.cursor()
        cursor.execute(f"PRAGMA table_info('{table}')")
        pk = "id"
        columns = {}
        for col in cursor.fetchall():
            cid, name, type_, notnull, dflt_value, pk = col
            columns[name] = type_
            if pk == 1:
                pk = name
                if not with_columns: break
        columns.update({"__pk__": pk})
        return pk if not with_columns else columns

    def has_table(self, entity: Type[PyonirSchema]) -> bool:
        """checks if table exists"""
        table_name = entity.__table_name__ if hasattr(entity, '__table_name__') else str(entity)
        if not self.connection:
            raise RuntimeError('Database service has not been initialized')
        cursor = self.connection.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
        v = bool(cursor.fetchone())
        cursor.close()
        return v


    @staticmethod
    def parse_db_url(db_url: str) -> tuple[str, str, str | None, int | None, str | None, str | None]:
        """
        Parse a database URL into its components.
        """
        from urllib.parse import urlparse, unquote
        parsed = urlparse(db_url)

        db_type = parsed.scheme

        # SQLite special cases
        if db_type == Driver.SQLITE:
            if parsed.path == "/:memory:":
                database = Driver.MEMORY
            else:
                # Remove leading slash for relative paths
                database, ext = os.path.splitext(parsed.path)
            return db_type, database, None, None, None, None

        username = unquote(parsed.username) if parsed.username else None
        password = unquote(parsed.password) if parsed.password else None
        host = parsed.hostname
        port = parsed.port
        database = parsed.path.lstrip("/") if parsed.path else None

        return db_type, database, host, port, username, password

    def migrate(self):
        """Executes all sql files within the sqlbase directory or custom directory"""
        sql_files = query_fs(os.path.join(self.pyonir_app.backend_dirpath, 'sqlbase'),
                             model='path',
                             name_pattern="*.sql",
                             exclude_dirs=('@migrated','@schemas'))
        for sql_file in sql_files:
            self.sql_migrate(os.path.basename(sql_file), os.path.dirname(sql_file))
        pass

    def seed(self, entity: Type[PyonirSchema]):
        """Gathers entity json from storage and seeds into local database"""
        json_data_path = os.path.join(str(self.pyonir_app.datastore_dirpath), entity.__table_name__)
        models: Iterator[PyonirSchema] = query_fs(str(json_data_path), name_pattern=entity._file_name or "*.json", model=entity)
        for json_model in models:
            self.upsert(json_model)
        pass

    def sql_migrate(self, sql: str, sql_dirpath: str = None):
        """Executes a sql file and creates a migrated directory of executed sql file names"""
        from ..utils import open_file
        self.connect()
        if not self.connection:
            raise RuntimeError("Database connection is not established.")

        cursor = self.connection.cursor()
        sql_dirpath = os.path.join(self.pyonir_app.backend_dirpath, 'sqlbase') if not sql_dirpath else sql_dirpath
        os.makedirs(os.path.join(sql_dirpath, '@migrated'), exist_ok=True)
        sql_file_path = os.path.join(sql_dirpath, sql)
        disabled_sql_file_path = os.path.join(sql_dirpath, '@migrated', sql)
        if os.path.exists(disabled_sql_file_path) or not os.path.exists(sql_file_path): return
        if os.path.exists(sql_file_path):
            sql = open_file(sql_file_path)
        try:
            cursor.executescript(sql)
        except Exception as e:
            self.connection.rollback()
            logging.error(e)
            # raise e
        finally:
            cursor.close()
            self.connection.commit()
            open(disabled_sql_file_path, "w").close()

    def execute_sql(self, sql: str, params: tuple = None, fetch_one: bool = False, fetch_all: bool = False):
        """
        Execute a raw SQL query safely against the SQLite database.
        Does not return results; ensures the cursor is closed for the next execution.
        """
        self.connect()
        if not self.connection:
            raise RuntimeError("Database connection is not established.")

        cursor = self.connection.cursor()
        try:
            cursor.execute(sql, params or ())

            result = None
            if fetch_one:
                result = cursor.fetchone()
            elif fetch_all:
                result = cursor.fetchall()
            else:
                result = cursor.rowcount

            self.connection.commit()
            return result

        except Exception as e:
            self.connection.rollback()
            raise e
        finally:
            cursor.close()

    def destroy(self):
        """Destroy the database or datastore."""
        self.disconnect()
        if self.driver == Driver.SQLITE:
            if os.path.exists(self.url): os.remove(self.url)
            print(f"[DEBUG] SQLite database at {self.url} has been destroyed.")
        elif self.driver == Driver.FILE_SYSTEM and self.url and os.path.exists(self.url):
            import shutil
            shutil.rmtree(self.url)
            print(f"[DEBUG] File system datastore at {self.url} has been destroyed.")
        else:
            raise ValueError(f"Cannot destroy unknown driver or non-existent database: {self.driver}:{self.url}")

    def connect(self):
        if self.connection:
            return self
        if not self.url:
            raise ValueError("Database must be set before connecting")

        if self.driver.startswith(Driver.SQLITE):
            Path(os.path.dirname(self.url)).mkdir(parents=True, exist_ok=True)
            print(f"[DEBUG] Connecting to SQLite database at {self.url}")
            self.connection = sqlite3.connect(self.url)
            self.connection.row_factory = sqlite3.Row
        elif self.driver == Driver.FILE_SYSTEM:
            print(f"[DEBUG] Using file system path at {self.url}")
            Path(self.url).mkdir(parents=True, exist_ok=True)
        else:
            raise ValueError(f"Unknown driver: {self.driver}")
        return self

    def disconnect(self):
        print(f"[DEBUG] Disconnecting from {self.url}")
        if self.driver == Driver.SQLITE and self.connection:
            self.connection.close()
            self.connection = None
        return self

    @staticmethod
    def save_to_file_system(
        entity: PyonirSchema,
        filepath: Path | None = None,
        update: bool = False,
    ) -> str:

        if not isinstance(entity, PyonirSchema):
            raise TypeError(
                f"entity must be PyonirSchema, got "
                f"{type(entity).__name__}: {entity}"
            )
        if filepath:
            entity.set_file_path(filepath)

        if not update and entity.file_path.exists():
            raise FileExistsError(f"File already exists: {entity.file_path}")

        return entity.save_to_file()

    def schema_params(self, entity: PyonirSchema, as_upsert: bool = False):
        """Returns all schema columns with parameter values"""
        import json
        from ..utils import get_attr, json_serial

        def process_column(field: UnwrappedType):
            col = field.column_name
            _v = get_attr(entity, col)
            is_nullable = field.is_optional and _v is None
            if field in fkeys and _v is not None:
                _v.created_by = entity.created_by
                return self.insert(_v, as_upsert) if not is_nullable else None
            is_scalr = _v is None or isinstance(_v, (str, int, float, bool))
            v = json.dumps(_v, default=json_serial) if not is_scalr else _v #if isinstance(_v,(PyonirSchema, datetime, dict, list, tuple, set)) else _v
            return v

        fkeys = entity.fks()
        column_params: list[UnwrappedType] = entity.schema_columns()
        keys = [c.column_name for c in column_params if not c.is_private]
        values = [process_column(c) for c in column_params if not c.is_private]
        return keys, values

    @abstractmethod
    def upsert(self, entity: PyonirSchema) -> Any:
        return self.insert(entity, as_upsert=True)

    @abstractmethod
    def insert(self, entity: PyonirSchema, as_upsert: bool = False) -> Optional[int]:
        from ..utils import get_attr

        if not isinstance(entity, PyonirSchema):
            raise TypeError(f"entity must be PyonirSchema: {type(entity)}: {entity} was provided.")
        self.connect()

        keys, values = self.schema_params(entity, as_upsert)
        sql = entity.sql_upsert if as_upsert else entity.sql_insert

        cursor = self.connection.cursor()
        try:
            cursor.execute(sql, values)
            r = cursor.fetchone()
            if r:
                r = r[0]
            elif entity._unique_keys:
                table_pk = get_attr(entity,'__primary_key__') or 'id'
                ukey = entity._unique_keys[0]
                uval = getattr(entity, ukey, None)
                q = f"""SELECT (id) FROM {entity.__table_name__} WHERE {ukey} = "{uval}";"""
                r = dict(cursor.execute(q).fetchone()).get(table_pk)
            entity.set_primary_key(r)
        except Exception as e:
            raise e
        finally:
            cursor.close()
            self.connection.commit()
        return entity.__pk__

    @abstractmethod
    def find(self, entity: Type[PyonirSchema], options: dict = None) -> Iterator[Any]:
        """Find entity rows using entity's table name and options."""
        if not options:
            options = {}
        where: Union[Callable, str] = options.get('where')
        kind: str = options.get('join_kind', 'LEFT')
        select: Optional[tuple] = options.get('select')
        self.query.reset()
        return self.query.table(entity).select(select).join_all(kind=kind).where(where).execute()

    @abstractmethod
    def delete(self, entity: Type[PyonirSchema], options: dict = None) -> bool:
        """Delete entity rows using entity's table name and options."""
        where: Union[Callable, str] = options.get('where')
        result = self.query.delete(entity).where(where).execute()
        return any(result)

    @abstractmethod
    def patch(self, entity: Type[PyonirSchema], data: Dict) -> Iterator[Any]:
        """Patch entity row using table primary key."""
        if not entity.id:
            raise ValueError(f"Entity {entity} does not have a primary key defined.")
        columns, _values = self.schema_params(entity)
        for k,v in data.items():
            if k not in columns: continue
            setattr(entity, k, v)
        return self.upsert(entity)

    @abstractmethod
    def update(self, entity: PyonirSchema, id: Any, data: Dict) -> bool:
        """Update entity row using table primary key."""
        table = entity.__table_name__ if hasattr(entity, '__table_name__') else str(entity)
        if self.driver == Driver.SQLITE:
            pk = self.get_pk(table)
            columns = list(data.keys())
            columnq = ', '.join(['?' for i in range(len(columns))])
            query = f"UPDATE {table} SET {', '.join(columns)} = {columnq} WHERE {pk} = ?"
            values = list(data.values()) + [id]
            cursor = self.connection.cursor()
            cursor.execute(query, values)
            self.connection.commit()
            return cursor.rowcount > 0
        return False

def normalize_where_expression(param: str) -> dict:
    from ..utils import coerce_bool
    k, _, v = param.partition(' ')
    op = '='
    is_eq = lambda x: x[1]=='='
    if v.startswith('>'):
        eqs = is_eq(v)
        op = '>=' if eqs else '>'
        v = v[1:] if not eqs else v[2:]
    elif v.startswith('<'):
        eqs = is_eq(v)
        op = '<=' if eqs else '<'
        v = v[1:] if not eqs else v[2:]
        pass
    elif v[0]=='=':
        v = v[1:]
    else:
        pass
    return {"attr": k.strip(), "op":op, "value": coerce_bool(v)}
