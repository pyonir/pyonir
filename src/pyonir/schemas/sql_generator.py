"""SQLAlchemy Core SQL compiler for normalized schema classes (SQLAlchemy 2.x)."""

import inspect
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects import sqlite, postgresql, mysql
from sqlalchemy.schema import CreateTable, CreateIndex


TYPES = {
    int: sa.Integer,
    str: sa.String(255),
    float: sa.Float,
    bool: sa.Boolean,
    bytes: sa.LargeBinary,
    dict: sa.JSON,
    list: sa.JSON,
    datetime: sa.DateTime,
    date: sa.Date,
    Decimal: sa.Numeric,
    UUID: sa.Uuid,
}
DIALECTS = {
    "sqlite": (sqlite.dialect, sqlite.insert),
    "postgresql": (postgresql.dialect, postgresql.insert),
    "mysql": (mysql.dialect, mysql.insert),
}


def groups(items=()):
    """Normalize ['email', ('tenant', 'name')] to grouped column tuples."""
    if isinstance(items, str):
        items = [items]
    return tuple(dict.fromkeys(
        (item,) if isinstance(item, str) else tuple(item)
        for item in (items or ())
    ))


class SQLGenerator:
    def __init__(self):
        self.metadata = sa.MetaData(naming_convention={
            "pk": "pk_%(table_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        })
        self._models = {}

    @staticmethod
    def name(model):
        return getattr(model, "_table_name", None) or getattr(model, "__table_name__", None)

    @staticmethod
    def columns(model):
        return [c for c in model._table_columns if not getattr(c, "is_private", False)]

    @staticmethod
    def primary_keys(model):
        pk = getattr(model, "_pk_columns", None) or getattr(model, "__primary_key__", None)
        if pk:
            return (pk,) if isinstance(pk, str) else tuple(pk)
        return tuple(c.column_name for c in SQLGenerator.columns(model)
                     if getattr(c, "is_pk", False)) or ("id",)

    @staticmethod
    def sql_type(col):
        override = getattr(col, "column_type", None)
        if override is not None:
            return override
        try:
            return TYPES[col.base]
        except (KeyError, TypeError):
            raise TypeError(f"No SQL type for {col.column_name!r}: {col.base!r}") from None

    def table(self, model):
        name = self.name(model)
        if not name:
            raise ValueError(f"{model.__name__}: table name is missing")
        if name in self.metadata.tables:
            if self._models[name] is not model:
                raise ValueError(f"Duplicate table name: {name!r}")
            return self.metadata.tables[name]

        fields = self.columns(model)
        pk = self.primary_keys(model)
        columns, references = [], []
        names = {c.column_name for c in fields}

        if pk == ("id",) and "id" not in names:
            columns.append(sa.Column("id", sa.Integer, primary_key=True, autoincrement=True))
        elif any(key not in names for key in pk):
            raise ValueError(f"Missing primary-key columns in {name}: {pk}")

        for col in fields:
            key = col.column_name
            is_pk = key in pk
            is_fk = bool(getattr(col, "is_fk", False))
            sql_type = self.sql_type(col) if not is_fk else None
            fk = None

            if is_fk:
                target = col.base
                ref_pk = self.primary_keys(target)
                if len(ref_pk) != 1:
                    raise NotImplementedError("Composite foreign keys require ForeignKeyConstraint")
                ref_column = next((c for c in self.columns(target) if c.column_name == ref_pk[0]), None)
                sql_type = self.sql_type(ref_column) if ref_column else sa.Integer
                opts = (getattr(model, "__fk_options__", {}) or {}).get(key, {})
                fk = sa.ForeignKey(f"{self.name(target)}.{ref_pk[0]}", **opts)
                references.append(target)

            options = {
                "primary_key": is_pk,
                "nullable": not is_pk and bool(getattr(col, "is_nullable", getattr(col, "optional", False))),
            }
            factory = getattr(col, "default_fn", None)
            default = getattr(col, "_default_value", inspect.Parameter.empty)
            if factory is not None:
                options["default"] = factory
            elif default is not inspect.Parameter.empty:
                options["default"] = default

            if (key in (getattr(model, "_timestamp_keys", ()) or ())
                    and not is_pk and not is_fk and "default" not in options):
                options["server_default"] = sa.func.current_timestamp()

            columns.append(sa.Column(key, sql_type, *([fk] if fk else []), **options))

        uniques = list(groups(getattr(model, "_unique_keys", ())))
        uniques += [(c.column_name,) for c in fields
                    if getattr(c, "unique", False) and (c.column_name,) not in uniques]
        constraints = [sa.UniqueConstraint(*keys) for keys in uniques]
        table = sa.Table(name, self.metadata, *columns, *constraints)
        self._models[name] = model

        indexes = list(groups(getattr(model, "_index_column", ())))
        indexes += [(c.column_name,) for c in fields
                    if getattr(c, "index", False) and (c.column_name,) not in indexes]
        for keys in indexes:
            sa.Index(f"ix_{name}_{'_'.join(keys)}", *(table.c[k] for k in keys))

        for target in references:
            self.table(target)
        return table

    def create_sql(self, model, dialect="sqlite"):
        table = self.table(model)
        d = DIALECTS[dialect][0]()
        ddl = [CreateTable(table, if_not_exists=True)]
        # MySQL does not support IF NOT EXISTS on CREATE INDEX.
        ddl.extend(CreateIndex(idx, if_not_exists=(dialect != "mysql"))
                   for idx in sorted(table.indexes, key=lambda x: x.name))
        return [str(stmt.compile(dialect=d)) for stmt in ddl]

    def _insert(self, model, dialect, insert_cols=None):
        table = self.table(model)
        if insert_cols is None:
            pk = list(table.primary_key)
            insert_cols = [
                c.name for c in table.columns
                if c.default is None and c.server_default is None
                and not (len(pk) == 1 and c.primary_key
                         and isinstance(c.type, sa.Integer)
                         and c.autoincrement is not False)
            ]
        for key in insert_cols:
            if key not in table.c:
                raise ValueError(f"Unknown insert column: {key}")
        stmt = DIALECTS[dialect][1](table).values({key: sa.bindparam(key) for key in insert_cols})
        return stmt, table, list(insert_cols)

    @staticmethod
    def _returning(stmt, table, dialect, returning_cols):
        if returning_cols is None:
            returning_cols = [] if dialect == "mysql" else [c.name for c in table.primary_key]
        if returning_cols and dialect == "mysql":
            raise NotImplementedError("MySQL INSERT RETURNING is unsupported")
        return stmt.returning(*(table.c[key] for key in returning_cols)) if returning_cols else stmt

    def insert(self, model, *, dialect="sqlite", insert_cols=None,
               ignore_conflicts=False, returning_cols=None):
        stmt, table, _ = self._insert(model, dialect, insert_cols)
        if ignore_conflicts:
            stmt = (stmt.prefix_with("IGNORE") if dialect == "mysql"
                    else stmt.on_conflict_do_nothing())
        return self._returning(stmt, table, dialect, returning_cols)

    def upsert(self, model, *, dialect="sqlite", insert_cols=None,
               conflict_cols=None, update_cols=None, toggle_cols=(), returning_cols=None):
        stmt, table, inserted = self._insert(model, dialect, insert_cols)
        target = list(conflict_cols) if conflict_cols is not None else [c.name for c in table.primary_key]
        defaults = getattr(model, "_mutable_columns", None)
        update = (list(update_cols) if update_cols is not None
                  else list(defaults) if defaults is not None
                  else [c for c in inserted if not table.c[c].primary_key and c not in target])

        if not set(update).issubset(inserted):
            raise ValueError("Update columns must be included in the insert")
        if any(table.c[c].primary_key for c in update):
            raise ValueError("Cannot update primary-key columns")
        if not set(toggle_cols).issubset(update):
            raise ValueError("Toggle columns must be updatable")
        if any(not isinstance(table.c[c].type, sa.Integer) for c in toggle_cols):
            raise TypeError("Toggle columns must be integer columns")

        incoming = stmt.inserted if dialect == "mysql" else stmt.excluded
        changes = {c: (1 - table.c[c] if c in toggle_cols else incoming[c]) for c in update}

        if dialect == "mysql":
            # MySQL has no conflict-target selection; any UNIQUE/PK conflict triggers UPDATE.
            stmt = stmt.on_duplicate_key_update(changes) if changes else stmt.prefix_with("IGNORE")
        elif changes:
            stmt = stmt.on_conflict_do_update(index_elements=target, set_=changes)
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=target)
        return self._returning(stmt, table, dialect, returning_cols)

    @staticmethod
    def compile(stmt, dialect="sqlite"):
        return str(stmt.compile(dialect=DIALECTS[dialect][0]()))
