from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from .query import _UNSET, GraphitiQueryField, GraphitiQueryParser


class Graphiti:
    """
    GraphQL-inspired object projection engine.

    Supports field selection, aliases, nested objects,
    scalar queries and foreign-key resolution.
    """
    QUERY_KEY = "@graphiti"
    """Parameter used to model referenced content objects."""

    HTTP_KEY = "@grf"
    """HTTP query parameter used to model response data."""

    __slots__ = ("_app_ctx", "_data", "_query")

    def __init__(
        self,
        query: str | tuple[GraphitiQueryField, ...] | None = None,
        from_data: Any = _UNSET,
        app_ctx: tuple[Any, ...] | list[Any] | None = None,
    ):
        self._query = (
            self.parse_query(query)
            if isinstance(query, str)
            else query or ()
        )

        self._app_ctx = (
            tuple(app_ctx)
            if app_ctx is not None
            else (None,) * 5
        )

        self._data: Any = {}

        if from_data is not _UNSET:
            self._hydrate(from_data)

    @staticmethod
    @lru_cache(maxsize=512)
    def parse_query(query: str) -> tuple[GraphitiQueryField, ...]:
        """Compile and cache an immutable query model."""
        return GraphitiQueryParser(query).parse()

    def create(self, data: Any) -> Any:
        """Apply the compiled query to another data source."""

        if data is None:
            return None

        if isinstance(data, (list, tuple)):
            return [self.create(item) for item in data]

        return Graphiti(
            query=self._query,
            from_data=data,
            app_ctx=self._app_ctx,
        )

    def _resolve(self, value: Any) -> Any:
        """Resolve foreign-key references when enabled."""
        from ..mappers import lookup_fk

        if self._app_ctx[-1] and value is not None:
            return lookup_fk(value, self._app_ctx)

        return value

    def _get_value(self, data: Any, source: str) -> Any:
        """Read a field or traverse a dotted source path."""
        from ...utils import get_attr

        value = data

        for part in source.split("."):
            if value is None:
                return None

            value = get_attr(value, part)
            value = self._resolve(value)

        return value

    def _hydrate(self, data: Any) -> Graphiti:
        """Project source data using the compiled query."""

        if data is None:
            self._data = None
            return self

        result = {}

        for field in self._query:
            value = self._get_value(data, field.source)

            if field.is_nested:
                nested = type(self)(
                    query=field.children,
                    app_ctx=self._app_ctx,
                )

                value = nested.create(value)

            if field.is_scalar:
                self._data = value
                return self

            result[field.alias] = value

        self._data = result
        return self

    def __getattr__(self, key: str) -> Any:
        """Expose projected fields as object attributes."""

        data = object.__getattribute__(self, "_data")

        if isinstance(data, Mapping) and key in data:
            return data[key]

        raise AttributeError(
            f"{type(self).__name__!r} has no attribute {key!r}"
        )

    def __getitem__(self, key: str) -> Any:
        """Allow dictionary-style field access."""
        if not isinstance(self._data, Mapping):
            raise TypeError("Scalar Graphiti has no fields")

        return self._data[key]

    def __dir__(self) -> list[str]:
        """Expose projected fields to IDEs and debuggers."""
        fields = (
            self._data.keys()
            if isinstance(self._data, Mapping)
            else ()
        )

        return sorted(set(super().__dir__()) | set(fields))

    @classmethod
    def _serialize(cls, value: Any) -> Any:
        """Recursively convert projected objects to plain data."""

        if isinstance(value, Graphiti):
            return value.to_dict()

        if isinstance(value, Mapping):
            return {
                key: cls._serialize(item)
                for key, item in value.items()
            }

        if isinstance(value, (list, tuple)):
            return [cls._serialize(item) for item in value]

        return value

    def to_dict(self) -> Any:
        """Return the recursively serialized projection."""
        return self._serialize(self._data)

    def value(self) -> Any:
        """Return the underlying hydrated value."""
        return self._data

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._data!r})"