from __future__ import annotations

import re

from dataclasses import dataclass

_UNSET = object()


@dataclass(frozen=True, slots=True)
class GraphitiQueryField:
    source: str
    alias: str | None
    children: tuple[GraphitiQueryField, ...] = ()

    @property
    def is_scalar(self) -> bool:
        return self.alias is None

    @property
    def is_nested(self) -> bool:
        return bool(self.children)

    @property
    def root(self) -> str:
        return self.source.split(".", 1)[0]

class GraphitiQuerySyntaxError(ValueError):
    """Raised when a Graphiti query is invalid."""


class GraphitiQueryParser:
    TOKEN = re.compile(r"[\w.]+|[,:{}]")

    def __init__(self, query: str):
        self.tokens: list[str] = []
        self.position = 0

        pos = 0

        while pos < len(query):
            if query[pos].isspace():
                pos += 1
                continue

            match = self.TOKEN.match(query, pos)

            if match is None:
                raise GraphitiQuerySyntaxError(
                    f"Invalid character at position {pos}"
                )

            self.tokens.append(match.group())
            pos = match.end()

    def peek(self) -> str | None:
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def consume(self, expected: str | None = None) -> str:
        token = self.peek()

        if token is None:
            raise GraphitiQuerySyntaxError("Unexpected end of query")

        if expected is not None and token != expected:
            raise GraphitiQuerySyntaxError(
                f"Expected {expected!r}, got {token!r}"
            )

        self.position += 1
        return token

    def read_name(self) -> str:
        token = self.consume()

        if not re.fullmatch(r"\w+(?:\.\w+)*", token):
            raise GraphitiQuerySyntaxError(
                f"Invalid field name: {token!r}"
            )

        return token

    def parse(self) -> tuple[GraphitiQueryField, ...]:
        token = self.peek()

        if token is None:
            raise GraphitiQuerySyntaxError("Query cannot be empty")

        if token.startswith("."):
            source = self.consume()[1:]

            if not re.fullmatch(r"\w+(?:\.\w+)*", source):
                raise GraphitiQuerySyntaxError("Invalid scalar query")

            fields = (GraphitiQueryField(source, None),)

        elif token == "{":
            self.consume("{")
            fields = self.parse_fields()
            self.consume("}")

        else:
            fields = self.parse_fields()

        if self.peek() is not None:
            raise GraphitiQuerySyntaxError(
                f"Unexpected token: {self.peek()!r}"
            )

        return fields

    def parse_fields(
        self,
        depth: int = 0,
    ) -> tuple[GraphitiQueryField, ...]:

        if depth > 32:
            raise GraphitiQuerySyntaxError("Maximum nesting exceeded")

        fields = []
        aliases = set()

        while True:
            alias = source = self.read_name()
            children = ()

            if self.peek() == ":":
                self.consume(":")
                source = self.read_name()

            if self.peek() == "{":
                self.consume("{")
                children = self.parse_fields(depth + 1)
                self.consume("}")

            if alias in aliases:
                raise GraphitiQuerySyntaxError(
                    f"Duplicate output field: {alias!r}"
                )

            aliases.add(alias)

            fields.append(
                GraphitiQueryField(
                    source=source,
                    alias=alias,
                    children=children,
                )
            )

            if self.peek() != ",":
                break

            self.consume(",")

        return tuple(fields)