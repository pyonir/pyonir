
from __future__ import annotations

import logging
import os
import sqlite3

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    Iterable,
    Iterator,
    List,
    Optional,
    Tuple,
    Type,
    Union,
    TYPE_CHECKING,
)
from urllib.parse import quote_plus, urlparse, unquote

import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

from ..core.query import query_fs
from ..core.mappers import dto_mapper, UnwrappedType
from ..schemas.schema_base import PyonirSchema
from ..schemas.sql_generator import SQLGenerator
from ..utils import create_file

if TYPE_CHECKING:
    from .. import Pyonir

class Driver(StrEnum):
    MEMORY = ":memory:"
    SQLITE = "sqlite"
    FILE_SYSTEM = "fs"
    POSTGRES = "postgres"
    MYSQL = "mysql"
    ORACLE = "ora"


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
    """

    username: str | None
    """Username for database authentication.

    Required for PostgreSQL and MySQL.
    Not used for SQLite connections.
    """

    password: str | None
    """Password for database authentication.

    Required for PostgreSQL and MySQL.
    Not used for SQLite connections.

    This value should be provided securely (e.g., environment variables
    or a secrets manager).
    """

    driver: Driver = Driver.FILE_SYSTEM
    """Database backend / driver identifier.

    Used to determine which database engine to connect to and how to build
    the connection URL.
    """


class PyonirDBQuery:
    """Builds SQL string."""

    def __init__(self, db_service: PyonirDatabaseService):
        self.db_service = db_service
        self.reset()

    def reset(self):
        """Reset all query state for subsequent query construction."""
        self.sql: str = ""
        self._model: Type[PyonirSchema] | None = None
        self._model_aliases = {}
        self._table = None
        self._alias = None
        self._use_transaction = False
        self._delete = []
        self._columns: list[str] | None = None
        self._joins: list[str] = []
        self._join_projections: dict[str, str] = {}
        self._where = []
        self._where_filters = []
        self._where_func = None
        self._params = []
        self._order_by = []
        self._limit = None

        return self

    def table(self, model: Type[PyonirSchema], alias: Optional[str] = None):
        """Select the root schema and its table alias."""
        model = type(model)
        self._model = model
        self._table = self.db_service.sqla.name(model)
        self._alias = alias or self._table[0]
        self._model_aliases[model] = self._alias
        return self

    def select(self, columns: Optional[Iterable[str]] = None):
        """Select public columns from the root schema."""
        fields = self.db_service.sqla.columns(self._model)

        available = {
            field.column_name: field
            for field in fields
        }

        selected = available if columns is None else columns

        self._columns = []

        for column in selected:
            name = (
                column
                if isinstance(column, str)
                else column.column_name
            )

            if name not in available:
                raise ValueError(f"Unknown column: {name}")

            if available[name].is_private:
                continue

            if name not in self._columns:
                self._columns.append(name)

        return self

    def join(
        self,
        model: Type[PyonirSchema],
        *,
        on: str,
        alias: str | None = None,
        kind: str = "LEFT",
        json_object: tuple[str, ...] | None = None,
    ):
        """Register a SQL join and an optional JSON projection."""
        table_name = self.db_service.sqla.name(model)
        alias = alias or table_name[0]
        kind = kind.upper()

        if kind not in {"LEFT", "INNER", "RIGHT", "FULL"}:
            raise ValueError(f"Unsupported join kind: {kind}")

        if json_object:
            primary_keys = self.db_service.sqla.primary_keys(model)

            if len(primary_keys) != 1:
                raise NotImplementedError(
                    "JSON relationship projections require "
                    "a single-column primary key"
                )

            name = json_object[0]

            self._join_projections[name] = self._build_json_object(
                alias=alias,
                primary_key=primary_keys[0],
                json_object=json_object,
            )

        join_expr = f"{kind} JOIN {table_name} {alias} ON {on}"

        if join_expr not in self._joins:
            self._joins.append(join_expr)

        return self

    def join_all(self, kind: str = "LEFT", *, depth: int | None = None):
        """Recursively expand foreign-key relationships."""

        if depth is not None and (type(depth) is not int or depth < 0):
            raise ValueError(
                "Relationship depth must be a non-negative integer or None"
            )

        if depth == 0:
            return self

        selected = self._columns

        for field in self._model.fks():
            name = field.column_name

            if field.is_private or not field.base:
                continue

            if selected is not None and name not in selected:
                continue

            projection = self._expand_relationship(
                field=field,
                parent_alias=self._alias,
                kind=kind,
                depth=depth,
                ancestors=(self._model,),
            )

            if projection is not None:
                self._join_projections[name] = (
                    f"{projection} AS {name}"
                )

        return self

    def where(
        self,
        conditions: Union[List[str], Callable, str, None],
        params: Dict | tuple | None = None,
    ):
        """Apply SQL conditions or a Python result-filtering callable.

        SQL expressions should contain parameter placeholders rather
        than interpolated user-provided values.
        """
        if not conditions:
            return self

        if callable(conditions):
            self._where_func = (conditions, params)
            return self

        if isinstance(conditions, str):
            conditions = [conditions]

        if not isinstance(conditions, (list, tuple)):
            raise TypeError(
                "Where expects SQL conditions or a callable"
            )

        self._where.extend(conditions)

        if params:
            if isinstance(params, dict):
                raise TypeError(
                    "Query builder expects positional parameters"
                )

            self._params.extend(params)

        return self

    def order_by(self, column: str, direction="ASC"):
        """Order query results by a selected column."""
        prefix = self._alias or self._table
        name = column if isinstance(column, str) else column.name
        direction = direction.upper()

        if direction not in {"ASC", "DESC"}:
            raise ValueError(f"Invalid order direction: {direction}")

        columns = {
            c.column_name
            for c in self.db_service.sqla.columns(self._model)
        }

        if name not in columns:
            raise ValueError(f"Unknown order column: {name}")

        self._order_by.append(
            f"{prefix}.{name} {direction}"
        )

        return self

    def limit(self, value: int):
        """Limit the number of returned rows."""
        if type(value) is not int or value < 0:
            raise ValueError("Limit must be a non-negative integer")

        self._limit = value
        return self

    def build(self):
        """Build the SQL statement from the current query state."""
        if not self._table:
            raise ValueError("A query table must be selected")

        if self._delete:
            if self._joins:
                raise ValueError(
                    "DELETE does not support relationship joins"
                )

            sql = list(self._delete)

        else:
            sql = [
                "SELECT",
                self._build_select(),
                "FROM",
                (
                    f"{self._table} {self._alias}"
                    if self._alias
                    else self._table
                ),
            ]

            if self._joins:
                sql.extend(self._joins)

        if self._where:
            sql.extend([
                "WHERE",
                " AND ".join(self._where),
            ])

        if self._order_by:
            sql.extend([
                "ORDER BY",
                ", ".join(self._order_by),
            ])

        if self._limit is not None:
            sql.append("LIMIT ?")

        self.sql = " ".join(sql)

        return self

    def delete(self, model: Type[PyonirSchema]):
        """Build a DELETE statement for the selected schema."""
        self.table(model)
        self._alias = None
        self._delete = [f"DELETE FROM {self._table}"]

        return self

    def execute(self) -> Iterator[Any]:
        """Execute the query and yield schema instances or affected rows."""
        self.build()

        params = list(self._params)

        if self._limit is not None:
            params.append(self._limit)

        if self._delete:
            if self._where_func:
                raise ValueError(
                    "DELETE requires SQL conditions, not a Python callable"
                )

            yield self.db_service.execute_sql(
                self.sql,
                params=tuple(params),
            )

            return

        rows = self.db_service.execute_sql(
            self.sql,
            params=tuple(params),
            fetch_all=True,
        )

        for row in rows:
            values = dict(row)

            if self._where_func:
                func, arguments = self._where_func

                if not func(values, arguments):
                    continue

            yield self._model(**values)

    def _expand_relationship(self, *,
                             field,
                             parent_alias: str,
                             kind: str,
                             depth: int | None,
                             ancestors: tuple,
                             ) -> str | None:
        """Expand a foreign key into a nested JSON expression."""

        target = field.base
        name = field.column_name

        if not target or depth == 0:
            return None

        # Prevent infinite recursion during unlimited expansion.
        if depth is None and target in ancestors:
            return None

        primary_keys = self.db_service.sqla.primary_keys(target)

        if len(primary_keys) != 1:
            raise NotImplementedError(
                "Composite foreign-key joins are unsupported"
            )

        primary_key = primary_keys[0]
        alias = f"{parent_alias}_{name}"

        # Register the parent join before its descendants.
        self.join(
            target,
            on=(
                f"{parent_alias}.{name} = "
                f"{alias}.{primary_key}"
            ),
            alias=alias,
            kind=kind,
        )

        next_depth = (
            None if depth is None else depth - 1
        )

        next_ancestors = (*ancestors, target)

        fields: dict[str, str] = {}

        for column in self.db_service.sqla.columns(target):
            if column.is_private:
                continue

            column_name = column.column_name

            if column.is_fk:
                expression = self._expand_relationship(
                    field=column,
                    parent_alias=alias,
                    kind=kind,
                    depth=next_depth,
                    ancestors=next_ancestors,
                )

                if expression is not None:
                    fields[column_name] = f"JSON({expression})"

            else:
                fields[column_name] = (
                    f"{alias}.{column_name}"
                )

        return self._build_json_expression(
            alias=alias,
            primary_key=primary_key,
            fields=fields,
        )

    @staticmethod
    def _build_json_expression(
            *,
            alias: str,
            primary_key: str,
            fields: dict[str, str],
        ) -> str:
        """Build a nullable JSON object expression."""

        arguments = []

        for name, expression in fields.items():
            key = name.replace("'", "''")

            arguments.extend([
                f"'{key}'",
                expression,
            ])

        json_object = (
            f"JSON_OBJECT({', '.join(arguments)})"
        )

        return (
            f"CASE WHEN {alias}.{primary_key} IS NULL "
            f"THEN NULL "
            f"ELSE {json_object} "
            f"END"
        )

    def _build_select(self) -> str:
        """Resolve selected columns into SQL projections."""
        fields = {
            field.column_name: field
            for field in self.db_service.sqla.columns(self._model)
            if not field.is_private
        }

        selected = (
            tuple(fields)
            if self._columns is None
            else self._columns
        )

        prefix = self._alias or self._table
        projections = []

        for name in selected:
            field = fields[name]

            if name in self._join_projections:
                projections.append(
                    self._join_projections[name]
                )
            elif field.is_fk:
                continue
            else:
                projections.append(f"{prefix}.{name}")

        if not projections:
            raise ValueError("No selectable columns or relationships")

        return ", ".join(projections)

    @staticmethod
    def _build_json_object(
        alias: str,
        primary_key: str,
        json_object: tuple[str, ...],
    ) -> str:
        """Build a nullable JSON projection for a joined record."""
        name, *columns = json_object

        if not columns:
            raise ValueError(
                f"JSON projection '{name}' requires at least one column"
            )

        fields = ", ".join(
            f"'{column.replace(chr(39), chr(39) * 2)}', "
            f"{alias}.{column}"
            for column in columns
        )

        return (
            f"CASE WHEN {alias}.{primary_key} IS NULL "
            f"THEN NULL "
            f"ELSE JSON_OBJECT({fields}) "
            f"END AS {name}"
        )



class PyonirDatabaseService:
    """Database service with env-based config.

    Uses SQLAlchemy Core for schema and statement generation while
    retaining sqlite3 for database connections and execution.
    """

    _drivers = Driver

    def __init__(self, app: Pyonir) -> None:
        from ..utils import get_attr

        db_env_configs = get_attr(app.env, "database") or {}

        self.pyonir_app = app
        self.sqla = SQLGenerator()

        self.connection: sqlite3.Connection | None = None
        self._query: PyonirDBQuery | None = None
        self._datastore_dirpath: str = ""
        self._dbconfig = dto_mapper(
            db_env_configs,
            DatabaseConfig,
        )

        self._schemas = set()
        self._parent_db: PyonirDatabaseService | None = None
        self._migrations_dirpath: Path = app.backend_dirpath / 'sqlbase'

    @property
    def migrations_dirpath(self):
        """Directory path to sql migration scripts"""
        return self._migrations_dirpath

    @property
    def query(self) -> PyonirDBQuery:
        """Get a new query builder instance."""
        return PyonirDBQuery(self)

    @property
    def datastore_path(self):
        """Path to the app datastore directory."""
        return (
            self._datastore_dirpath
            or self.pyonir_app.datastore_dirpath
        )

    @property
    def db_name(self) -> str:
        """Return the configured logical database name."""
        return self._dbconfig.name or self.pyonir_app.name

    @property
    def driver(self) -> str:
        """Return the configured database driver."""
        return self._dbconfig.driver or Driver.SQLITE

    @property
    def dialect(self) -> str:
        """Return the corresponding SQLAlchemy dialect identifier."""
        return {
            Driver.MEMORY: "sqlite",
            Driver.SQLITE: "sqlite",
            Driver.FILE_SYSTEM: "sqlite",
            Driver.POSTGRES: "postgresql",
            Driver.MYSQL: "mysql",
            Driver.ORACLE: "oracle",
        }[self.driver]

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
    def is_memory(self) -> bool:
        """Determine whether the service uses an in-memory database."""
        return (
            self.driver == Driver.MEMORY
            or (
                self.driver == Driver.SQLITE
                and self.db_name == ":memory:"
            )
        )

    @property
    def url(self) -> str:
        """Return the database connection URL or filesystem path."""
        if self.is_memory:
            return ":memory:"

        if self.driver in (
            Driver.SQLITE,
            Driver.FILE_SYSTEM,
        ):
            path = Path(self.datastore_path) / self.db_name

            if self.driver == Driver.SQLITE:
                if path.suffix != ".db":
                    path = Path(f"{path}.db")

            return str(path)

        auth_creds = ""

        if self.username:
            username = quote_plus(self.username)
            password = quote_plus(self.password or "")
            auth_creds = f"{username}:{password}@"

        host = self.host or "localhost"
        port = f":{self.port}" if self.port else ""

        return (
            f"{self.dialect}://"
            f"{auth_creds}{host}{port}/{self.db_name}"
        )

    def use(self, db_url: str) -> PyonirDatabaseService:
        """Creates New database service instance using the given database URL."""
        driver, database, host, port, username, password = (
            self.parse_db_url(db_url)
        )

        dbc = PyonirDatabaseService(self.pyonir_app)
        dbc.set_driver(driver)

        dbc._dbconfig.host = host
        dbc._dbconfig.port = port
        dbc._dbconfig.username = username
        dbc._dbconfig.password = password

        if driver in (
            Driver.SQLITE,
            Driver.MEMORY,
            Driver.FILE_SYSTEM,
        ):
            dbc.set_dbname(os.path.basename(database))
            dbc.set_datastore_path(os.path.dirname(database))
        else:
            dbc.set_dbname(database)

        dbc.connect()
        dbc._parent_db = self

        return dbc

    def _pragma(self, statement: str):
        """Apply a SQLite connection configuration statement."""
        connection = self._require_connection()
        cursor = connection.execute(statement)

        cursor.fetchall()
        cursor.close()

        return self

    def enable_wal(self):
        """Enable WAL (Write-Ahead Logging) for concurrent reads and writes."""
        if not self.is_memory:
            self._pragma("PRAGMA journal_mode=WAL")

        return self

    def enable_sync(self):
        """Optimize disk synchronization (safe and much faster when combined with WAL)."""
        return self._pragma("PRAGMA synchronous=NORMAL")

    def enable_fks_constraints(self):
        """foreign key constraints are enforced (disabled by default in SQLite)."""
        connection = self._require_connection()

        if connection.in_transaction:
            raise RuntimeError(
                "Foreign-key enforcement must be configured "
                "outside an active transaction"
            )

        return self._pragma("PRAGMA foreign_keys=ON")

    def enable_timeout(self):
        """Wait up to 5 seconds (5000ms) for write locks to clear before raising an error."""
        return self._pragma("PRAGMA busy_timeout=5000")

    def set_driver(self, driver: str) -> PyonirDatabaseService:
        """Set the active database driver."""
        driver = Driver(
            "postgres" if driver == "postgresql" else driver
        )

        if driver != self.driver:
            self.disconnect()
            self._dbconfig.driver = driver

        return self

    def set_dbname(self, name: str) -> PyonirDatabaseService:
        """Set the logical database name."""
        if name != self.db_name:
            self.disconnect()
            self._dbconfig.name = name

        return self

    def set_datastore_path(self, path: str) -> PyonirDatabaseService:
        """Set the directory used for database persistence."""
        if path != self._datastore_dirpath:
            self.disconnect()
            self._datastore_dirpath = path

        return self

    # --- Database operations ---

    def exists(self) -> bool:
        """Check if the database exists."""
        if self.is_memory:
            return self.connection is not None

        if self.driver in (
            Driver.SQLITE,
            Driver.FILE_SYSTEM,
        ):
            return os.path.exists(self.url)

        raise NotImplementedError(
            "Existence check is only implemented for SQLite "
            "and File System."
        )

    def build_tables_from_models(
        self,
        models: Iterable[Type[PyonirSchema]],
    ):
        """Create tables in the database from a list of models."""
        self._require_connection()
        visited = set()

        for model in models:
            self.build_table_from_model(
                model,
                _visited=visited,
            )

        return self

    def build_table_from_model(self, model: Type[PyonirSchema], *, _visited: set | None = None):
        """Create a table in the database.

        Recursively creates referenced tables and executes all
        generated table and index creation statements.
        """
        self._require_connection()

        visited = set() if _visited is None else _visited

        if model in visited:
            return self

        visited.add(model)

        for field in model.fks():
            if field.base:
                self.build_table_from_model(
                    field.base,
                    _visited=visited,
                )

        for statement in self.sqla.create_sql(model, dialect=self.dialect):
            self.execute_sql(statement)

        model.sql_after_create_table(dbc=self)
        self._schemas.add(model)

        return self

    def save_schema_sql(self, model: Type[PyonirSchema], dir_path: str | None = None):
        """Export generated table, insert and upsert SQL statements.

        Composite unique constraints are exported independently
        using their participating column names.
        """
        from ..utils import create_file
        if dir_path is None:
            dir_path = self._migrations_dirpath / '@schemas'

        ddl = self.sqla.create_sql(model, dialect=self.dialect,)
        sql_create = ";\n\n".join(sql.strip().rstrip(";") for sql in ddl) + ";"
        sql_insert = str(self.sqla.insert(model, dialect=self.dialect))
        sql_upsert = str(self.sqla.upsert(model, dialect=self.dialect))
        create_file(f'{dir_path}/create_{model.table_name().lower()}.sql', sql_create)
        create_file(f'{dir_path}/insert_{model.table_name().lower()}.sql', sql_insert)
        create_file(f'{dir_path}/upsert_{model.table_name().lower()}.sql', sql_upsert)

    def save_schemas_sql(self, dir_path: str | None = None):
        if dir_path is None:
            dir_path = self._migrations_dirpath / '@schemas'
        for model in sorted(self._schemas, key=self.sqla.name):
            self.save_schema_sql(model, dir_path=dir_path)
        return self

    def get_existing_columns(self, table_name: str) -> Dict[str, str]:
        """Return existing table columns and their SQL types."""
        rows = self.execute_sql(
            "SELECT * FROM pragma_table_info(?)",
            params=(table_name,),
            fetch_all=True,
        )

        return {
            row["name"]: row["type"]
            for row in rows
        }

    @staticmethod
    def _quote_identifier(name: str) -> str:
        """Quote a SQLite table or column identifier."""
        if not isinstance(name, str) or not name or "\x00" in name:
            raise ValueError(f"Invalid SQL identifier: {name!r}")

        return '"' + name.replace('"', '""') + '"'

    def rename_table_columns(
        self,
        table_name: str,
        rename_map: dict,
    ):
        """
        Renames columns in database schema table
        :param table_name: database table
        :param rename_map: dict with key as existing column name and value as the new name
        :return:
        """
        existing = self.get_existing_columns(table_name)
        table = self._quote_identifier(table_name)

        for old_name, new_name in rename_map.items():
            if old_name not in existing or new_name in existing:
                continue

            old = self._quote_identifier(old_name)
            new = self._quote_identifier(new_name)

            self.execute_sql(
                f"ALTER TABLE {table} "
                f"RENAME COLUMN {old} TO {new}"
            )

            existing[new_name] = existing.pop(old_name)

            logging.info(
                "[RENAME] %s → %s",
                old_name,
                new_name,
            )

    def add_table_columns(
        self,
        table_name: str,
        column_map: dict,
    ):
        """
        Adds new table column in database schema table
        :param table_name: database table
        :param column_map: dict with key as column name and value as the type
        :return:
        """
        existing = self.get_existing_columns(table_name)
        table = self._quote_identifier(table_name)

        for name, dtype in column_map.items():
            if name in existing:
                continue

            column = self._quote_identifier(name)

            # dtype must be trusted schema metadata, not request input.
            self.execute_sql(
                f"ALTER TABLE {table} "
                f"ADD COLUMN {column} {dtype}"
            )

            logging.info(
                "[ADD] Column '%s' added (%s)",
                name,
                dtype,
            )

    def get_pk(
        self,
        table: str,
        with_columns: bool = False,
    ):
        """Returns the primary key column name of the table.

        Composite primary keys are returned as ordered tuples.
        """
        rows = self.execute_sql(
            "SELECT * FROM pragma_table_info(?)",
            params=(table,),
            fetch_all=True,
        )

        if not rows:
            raise ValueError(f"Unknown table: {table}")

        keys = tuple(
            row["name"]
            for row in sorted(rows, key=lambda row: row["pk"])
            if row["pk"]
        )

        primary_key = (
            keys[0]
            if len(keys) == 1
            else keys or None
        )

        if not with_columns:
            return primary_key

        return {
            **{
                row["name"]: row["type"]
                for row in rows
            },
            "__pk__": primary_key,
        }

    def has_table(
        self,
        entity: Type[PyonirSchema] | str,
    ) -> bool:
        """checks if table exists"""
        name = (
            entity
            if isinstance(entity, str)
            else self.sqla.name(entity)
        )

        return bool(
            self.execute_sql(
                "SELECT 1 FROM sqlite_master "
                "WHERE type='table' AND name=?",
                params=(name,),
                fetch_one=True,
            )
        )

    @staticmethod
    def parse_db_url(
        db_url: str,
    ) -> tuple[str, str, str | None, int | None, str | None, str | None,]:
        """
        Parse a database URL into its components.
        """
        if db_url == ":memory:":
            return Driver.MEMORY, db_url, None, None, None, None

        parsed = urlparse(db_url)
        driver = parsed.scheme

        if driver == Driver.SQLITE:
            if parsed.path == "/:memory:":
                return (driver, ":memory:", None, None, None, None,)

            if db_url.startswith("sqlite:////"):
                database = "/" + parsed.path.lstrip("/")
            else:
                database = parsed.path.lstrip("/")

            return (driver, unquote(database), None, None, None, None,)

        username = (unquote(parsed.username) if parsed.username else None)

        password = (
            unquote(parsed.password)
            if parsed.password
            else None
        )

        database = unquote(parsed.path.lstrip("/"))

        return (driver, database, parsed.hostname, parsed.port, username, password,)

    def migrate(self):
        """Executes all sql files within the sqlbase directory or custom directory"""
        sql_files = query_fs(
            os.path.join(
                self.pyonir_app.backend_dirpath,
                "sqlbase",
            ),
            model="path",
            name_pattern="*.sql",
            exclude_dirs=("@migrated", "@schemas"),
        )

        for sql_file in sql_files:
            self.sql_migrate(
                os.path.basename(sql_file),
                os.path.dirname(sql_file),
            )

        return self

    def seed(self, entity: Type[PyonirSchema]):
        """Gathers entity json from storage and seeds into local database"""
        data_path = (
            Path(self.pyonir_app.datastore_dirpath)
            / self.sqla.name(entity)
        )

        models = query_fs(
            str(data_path),
            name_pattern=entity._file_name or "*.json",
            model=entity,
        )

        for model in models:
            self.upsert(model)

        return self

    def sql_migrate(
        self,
        sql: str,
        sql_dirpath: str | None = None,
    ):
        """Executes a sql file and creates a migrated directory of executed sql file names"""
        from ..utils import open_file

        connection = self._require_connection()

        directory = Path(
            sql_dirpath
            or (
                Path(self.pyonir_app.backend_dirpath)
                / "sqlbase"
            )
        )

        migrated = directory / "@migrated"
        source = directory / sql
        marker = migrated / sql

        if marker.exists() or not source.exists():
            return self

        migrated.mkdir(parents=True, exist_ok=True)

        script = open_file(str(source))
        cursor = connection.cursor()

        try:
            # Migration scripts should not contain their own
            # transaction-control statements.
            cursor.executescript(
                "BEGIN;\n" + script + "\n;COMMIT;"
            )

        except Exception:
            connection.rollback()
            logging.exception(
                "Migration failed: %s",
                source,
            )
            raise

        finally:
            cursor.close()

        # Mark only successfully completed migrations.
        marker.touch()

        return self

    def _require_connection(self) -> sqlite3.Connection:
        """Return an established SQLite connection."""
        self.connect()

        if self.connection is None:
            raise RuntimeError(
                "Database connection is not established."
            )

        return self.connection

    def execute_sql(
        self,
        sql: str,
        params: tuple | dict | None = None,
        fetch_one: bool = False,
        fetch_all: bool = False,
    ):
        """
        Execute a raw SQL query safely against the SQLite database.

        Returns a single row, multiple rows, or the affected row count.
        Ensures the cursor is closed for the next execution.
        """
        connection = self._require_connection()
        cursor = connection.cursor()

        try:
            cursor.execute(
                sql,
                params if params is not None else (),
            )

            if fetch_one:
                result = cursor.fetchone()

                # Finalize statements using RETURNING before commit.
                if cursor.description:
                    cursor.fetchall()

            elif fetch_all:
                result = cursor.fetchall()

            else:
                if cursor.description:
                    cursor.fetchall()

                result = cursor.rowcount

            connection.commit()

            return result

        except Exception:
            connection.rollback()
            raise

        finally:
            cursor.close()

    @staticmethod
    def _execute_statement(
        cursor: sqlite3.Cursor,
        statement,
        params: dict | None = None,
    ):
        """Execute a SQLAlchemy Core statement using a SQLite cursor.

        Applies positional parameter ordering and dialect-specific
        bind processors before executing the compiled statement.
        """
        dialect = sqlite.dialect()

        compiled = statement.compile(dialect=dialect)
        bound = compiled.construct_params(params or {})

        values = []

        for key in compiled.positiontup or ():
            value = bound[key]
            bind = compiled.binds[key]

            processor = (
                bind.type
                .dialect_impl(dialect)
                .bind_processor(dialect)
            )

            values.append(
                processor(value)
                if processor
                else value
            )

        return cursor.execute(
            str(compiled),
            values,
        )

    def destroy(self):
        """Destroy the database or datastore."""
        self.disconnect()

        if self.is_memory:
            return

        if self.driver == Driver.SQLITE:
            Path(self.url).unlink(missing_ok=True)

            logging.debug(
                "SQLite database at %s has been destroyed.",
                self.url,
            )

        elif self.driver == Driver.FILE_SYSTEM:
            import shutil

            if os.path.exists(self.url):
                shutil.rmtree(self.url)

            logging.debug(
                "File system datastore at %s has been destroyed.",
                self.url,
            )

        else:
            raise ValueError(
                f"Cannot destroy unknown driver: {self.driver}"
            )

    def connect(self):
        """Establish a connection using the configured database driver."""
        if self.connection is not None:
            return self

        if self.driver in (
            Driver.SQLITE,
            Driver.MEMORY,
        ):
            database = self.url

            if not self.is_memory:
                Path(database).parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )

            self.connection = sqlite3.connect(database)
            self.connection.row_factory = sqlite3.Row

            self.connection.execute(
                "PRAGMA foreign_keys=ON"
            ).close()

            self.connection.execute(
                "PRAGMA busy_timeout=5000"
            ).close()

            logging.debug(
                "Connected to SQLite database at %s",
                database,
            )

        elif self.driver == Driver.FILE_SYSTEM:
            Path(self.url).mkdir(
                parents=True,
                exist_ok=True,
            )

        else:
            raise NotImplementedError(
                f"Database driver is unsupported: {self.driver}"
            )

        return self

    def disconnect(self):
        """Close the active database connection and clear its reference."""
        if self.connection is not None:
            self.connection.close()
            self.connection = None

            logging.debug(
                "Disconnected from %s",
                self.url,
            )

        return self

    @staticmethod
    def save_to_file_system(
        entity: PyonirSchema,
        filepath: Path | None = None,
        update: bool = False,
    ) -> str:
        """Persist an entity to filesystem storage."""
        if not isinstance(entity, PyonirSchema):
            raise TypeError(
                f"entity must be PyonirSchema, got "
                f"{type(entity).__name__}: {entity}"
            )

        if filepath:
            entity.set_file_path(filepath)

        if not update and entity.file_path.exists():
            raise FileExistsError(
                f"File already exists: {entity.file_path}"
            )

        return entity.save_to_file()

    def schema_params(
        self,
        entity: PyonirSchema,
        as_upsert: bool = False,
    ):
        """Returns all schema columns with parameter values.

        Parameter extraction does not perform database writes.
        Foreign-key objects are resolved during persistence.
        """
        columns = self.sqla.columns(entity)

        keys = [
            column.column_name
            for column in columns
        ]

        values = [
            getattr(entity, key, None)
            for key in keys
        ]

        return keys, values

    @staticmethod
    def _identity(row, table: sa.Table):
        """Extract a scalar or composite primary key from a result row."""
        keys = tuple(
            column.name
            for column in table.primary_key
        )

        values = []

        for index, key in enumerate(keys):
            column = table.c[key]
            value = row[index]

            if isinstance(column.type, sa.Uuid) and value is not None:
                from uuid import UUID

                if column.type.as_uuid:
                    value = UUID(str(value))
                else:
                    value = str(UUID(str(value)))

            values.append(value)

        return values[0] if len(values) == 1 else tuple(values)

    def _find_identity(
        self,
        cursor: sqlite3.Cursor,
        table: sa.Table,
        columns: Iterable[str],
        params: dict,
    ):
        """Resolve an existing primary key using a complete constraint.

        Used when an UPSERT produces no RETURNING row because
        the conflict action was DO NOTHING.
        """
        keys = tuple(columns)

        if not keys:
            raise ValueError("A conflict target is required")

        if any(
            key not in params or params[key] is None
            for key in keys
        ):
            raise ValueError(
                f"Incomplete conflict-target values: {keys}"
            )

        statement = (
            sa.select(*table.primary_key.columns)
            .where(
                *(
                    table.c[key] == params[key]
                    for key in keys
                )
            )
        )

        self._execute_statement(cursor, statement)

        row = cursor.fetchone()

        if row is None:
            raise RuntimeError(
                f"Could not resolve persisted identity for "
                f"{table.name}: {keys}"
            )

        return self._identity(row, table)

    def _persist(self, cursor: sqlite3.Cursor, entity: PyonirSchema, *, as_upsert: bool = False, conflict_cols: Iterable[str] | None = None, identities: list, active: set, persisted: dict):
        """Persist an entity within an existing database transaction.

        Recursively persists foreign-key objects, resolves defaults,
        generates a SQLAlchemy statement and collects primary keys
        for assignment after the transaction commits.
        """
        object_id = id(entity)

        if object_id in persisted:
            return persisted[object_id]

        if object_id in active:
            raise ValueError(
                "Circular schema instance relationship detected"
            )

        active.add(object_id)

        try:
            model = type(entity)
            table = self.sqla.table(model)
            # is_lookup = model._lookup_key is not None
            keys, values = self.schema_params(entity)
            params = dict(zip(keys, values))

            for field in entity.fks():
                name = field.column_name
                value = params.get(name)

                if isinstance(value, PyonirSchema):
                    params[name] = self._persist(
                        cursor,
                        value,
                        as_upsert=as_upsert,
                        identities=identities,
                        active=active,
                        persisted=persisted,
                    )

            primary_keys = tuple(
                column.name
                for column in table.primary_key
            )

            target = (
                tuple(conflict_cols)
                if conflict_cols is not None
                else primary_keys
            )

            if as_upsert:
                statement = self.sqla.upsert(
                    model,
                    dialect=self.dialect,
                    insert_cols=list(params),
                    conflict_cols=primary_keys,
                )

            else:
                statement = self.sqla.insert(
                    model,
                    dialect=self.dialect,
                    insert_cols=list(params),
                )

            self._execute_statement(
                cursor,
                statement,
                params,
            )

            row = cursor.fetchone()
            cursor.fetchall()

            if row is not None:
                identity = self._identity(row, table)

            elif as_upsert:
                identity = self._find_identity(
                    cursor,
                    table,
                    target,
                    params,
                )

            else:
                raise RuntimeError(
                    f"No primary key returned for {table.name}"
                )

            identities.append((entity, identity))
            persisted[object_id] = identity

            return identity

        finally:
            active.remove(object_id)

    def upsert(self, entity: PyonirSchema, *, conflict_cols: Iterable[str] | None = None) -> Any:
        """Insert or update an entity using a primary or unique constraint.

        Defaults to the primary key when conflict columns are
        not explicitly provided.
        """
        return self.insert(
            entity,
            as_upsert=True,
            conflict_cols=conflict_cols,
        )

    def insert(self, entity: PyonirSchema, as_upsert: bool = False, *, conflict_cols: Iterable[str] | None = None,) -> Any:
        """Persist an entity and its foreign-key relationships.

        All nested writes share the same database transaction.
        Returns a scalar primary key or a composite primary-key tuple.
        """
        if not isinstance(entity, PyonirSchema):
            raise TypeError(
                f"entity must be PyonirSchema: "
                f"{type(entity)}: {entity} was provided."
            )

        if isinstance(conflict_cols, str):
            conflict_cols = (conflict_cols,)

        if conflict_cols is not None and not as_upsert:
            raise ValueError(
                "Conflict columns are only supported for UPSERT"
            )

        connection = self._require_connection()
        cursor = connection.cursor()

        identities = []

        try:
            identity = self._persist(
                cursor,
                entity,
                as_upsert=as_upsert,
                conflict_cols=conflict_cols,
                identities=identities,
                active=set(),
                persisted={},
            )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            cursor.close()

        for instance, primary_key in identities:
            instance.set_primary_key(primary_key)

        return identity

    def find(
        self,
        entity: Type[PyonirSchema],
        options: dict | None = None,
    ) -> Iterator[Any]:
        """Find entity rows using entity's table name and options."""
        options = options or {}

        query = (
            self.query
            .table(entity)
            .select(options.get("select"))
            .join_all(
                kind=options.get("join_kind", "LEFT")
            )
            .where(
                options.get("where"),
                params=options.get("params"),
            )
        )

        if options.get("limit") is not None:
            query.limit(options["limit"])

        return query.execute()

    def delete(
        self,
        entity: Type[PyonirSchema],
        options: dict | None = None,
    ) -> bool:
        """Delete entity rows using entity's table name and options."""
        options = options or {}
        conditions = options.get("where")

        if not conditions and not options.get("allow_all"):
            raise ValueError(
                "DELETE requires conditions or allow_all=True"
            )

        result = (
            self.query
            .delete(entity)
            .where(
                conditions,
                params=options.get("params"),
            )
            .execute()
        )

        return any(result)

    def patch(
        self,
        entity: PyonirSchema,
        data: Dict,
    ) -> Any:
        """Patch entity row using table primary key.

        Updates supplied fields without inserting a new record.
        """
        keys = self.sqla.primary_keys(entity)

        values = tuple(
            getattr(entity, key, None)
            for key in keys
        )

        if any(value is None for value in values):
            raise ValueError(
                f"Entity {entity} does not have a "
                f"complete primary key defined."
            )

        identity = (
            values[0]
            if len(values) == 1
            else values
        )

        if self.update(entity, identity, data):
            for key, value in data.items():
                setattr(entity, key, value)

            return entity

        return None

    def update(
        self,
        entity: PyonirSchema | Type[PyonirSchema],
        id: Any,
        data: Dict,
    ) -> bool:
        """Update entity row using table primary key.

        Supports single and composite primary keys.
        Primary-key columns cannot be updated.
        """
        model = (
            entity
            if isinstance(entity, type)
            else type(entity)
        )

        table = self.sqla.table(model)

        keys = tuple(
            column.name
            for column in table.primary_key
        )

        values = id if isinstance(id, tuple) else (id,)

        if len(keys) != len(values):
            raise ValueError(
                "Invalid number of primary-key values"
            )

        if any(value is None for value in values):
            raise ValueError(
                "Primary-key values cannot be None"
            )

        if not data:
            return False

        unknown = set(data) - set(table.c.keys())

        if unknown:
            raise ValueError(f"Unknown columns: {unknown}")

        if set(keys).intersection(data):
            raise ValueError(
                "Cannot update primary-key columns"
            )

        params = dict(data)

        for key, value in params.items():
            if isinstance(value, PyonirSchema):
                foreign_keys = table.c[key].foreign_keys

                if not foreign_keys:
                    raise TypeError(
                        f"{key} is not a foreign-key column"
                    )

                target_keys = self.sqla.primary_keys(type(value))

                if len(target_keys) != 1:
                    raise NotImplementedError(
                        "Composite foreign keys are unsupported"
                    )

                params[key] = getattr(value, target_keys[0])

        statement = (
            sa.update(table)
            .where(
                *(
                    table.c[key] == value
                    for key, value in zip(keys, values)
                )
            )
            .values(**params)
        )

        connection = self._require_connection()
        cursor = connection.cursor()

        try:
            self._execute_statement(
                cursor,
                statement,
            )

            affected = cursor.rowcount

            connection.commit()

            return affected > 0

        except Exception:
            connection.rollback()
            raise

        finally:
            cursor.close()
