from dataclasses import dataclass, field
from typing import Generic, Iterator

from ...core.parser import PyonirFile
from ...schemas.column_types import T


@dataclass
class PyonirPagination(Generic[T]):
    limit: int = 0
    max_count: int = 0
    curr_page: int = 0
    page_nums: list[int] = field(default_factory=list)
    items: Iterator[T] = field(default_factory=iter)

    def __iter__(self) -> Iterator[PyonirFile]:
        return iter(self.items)

    def to_dict(self, **kwargs) -> dict:
        from ...utils import to_dict
        return {
            "limit": self.limit,
            "max_count": self.max_count,
            "curr_page": self.curr_page,
            "page_nums": self.page_nums,
            "items": (to_dict(item, **kwargs) for item in self.items)
        }

