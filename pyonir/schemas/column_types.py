from typing import Annotated, TypeVar

T = TypeVar("T")

class PyonirConstraint: pass
class PyonirUniqueConstraint: pass
class PyonirIndexConstraint: pass
class PyonirPrimaryKeyConstraint: pass
class PyonirForeignKeyConstraint: pass

pk = Annotated[T, PyonirPrimaryKeyConstraint()]
fk = Annotated[T, PyonirForeignKeyConstraint()]
unique = Annotated[T, PyonirUniqueConstraint()]
index = Annotated[T, PyonirIndexConstraint()]
lookup_key = Annotated[T, PyonirConstraint()]