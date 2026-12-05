from typing import Annotated, TypeVar

T = TypeVar("T")


class PyonirConstraint:
    """Generic metadata marker for a Pyonir schema constraint.

    Used during schema normalization to identify and register
    constraint metadata associated with an annotated column.
    """


class PyonirUniqueConstraint:
    """Marks a column as subject to a unique constraint.

    Ensures that duplicate non-null values are not permitted
    within the associated database column.
    """


class PyonirIndexConstraint:
    """Marks a column for database index generation.

    An indexed column improves lookup, filtering, and sorting
    performance without necessarily enforcing uniqueness.
    """


class PyonirPrimaryKeyConstraint:
    """Marks a column as part of the schema's primary key.

    Primary key columns uniquely identify database rows.
    Multiple primary key columns may form a composite primary key.
    """


class PyonirForeignKeyConstraint:
    """Marks a column as a foreign key relationship.

    Associates the column with a referenced schema, enabling
    relational integrity, recursive persistence, and relationship
    expansion during query construction.
    """


pk = Annotated[T, PyonirPrimaryKeyConstraint()]
"""Annotate a field as a primary key column.

Example:
    uuid: pk[UUID]
"""


fk = Annotated[T, PyonirForeignKeyConstraint()]
"""Annotate a field as a foreign key relationship.

Example:
    addr: fk[Address]
"""


unique = Annotated[T, PyonirUniqueConstraint()]
"""Annotate a field as a unique column.

Example:
    email: unique[str]
"""


index = Annotated[T, PyonirIndexConstraint()]
"""Annotate a field as an indexed column.

Example:
    username: index[str]
"""


lookup_key = Annotated[T, PyonirConstraint()]
"""Annotate a field as the schema's logical lookup key.

A lookup key identifies records by a unique business value
rather than their primary key. Pyonir promotes the lookup
column to a unique constraint during schema registration.

Only one lookup key is permitted per schema.

Example:
    name: lookup_key[str]
"""