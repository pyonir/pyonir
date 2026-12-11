
from collections import defaultdict
from collections.abc import Callable, Generator, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sortedcontainers import SortedList

from .pagination import PyonirPagination
from ..parser import PyonirFile
from ...types.common import AppCtx


@dataclass(frozen=True, slots=True)
class QueryOptions:
    extensions: tuple[str, ...] | None = None
    include_names: tuple[str, ...] = ()
    exclude_names: tuple[str, ...] = ()
    exclude_dirs: tuple[str, ...] = ()
    force_all: bool = True


def query_fs(
    abs_dirpath: str,
    app_ctx: AppCtx = None,
    model: object | str | None = None,
    options: QueryOptions | None = None,
    ) -> Generator:
    """Recursively yield matching files."""

    from ..mappers import dto_mapper
    from ..page import PyonirPage
    from ..parser import PyonirFile
    from ...services.media_repository import PyonirMedia

    opts = options or QueryOptions()

    hidden_prefixes = (".", "_", "<", ">", "(", ")", "$", "!")
    default_extensions = {".md", ".json", ".yaml"}

    extensions = (
        {f".{ext.lstrip('.').lower()}" for ext in opts.extensions}
        if opts.extensions is not None
        else default_extensions
    )

    def skip_file(path: Path) -> bool:
        if opts.force_all:
            return False

        # Check every ancestor, including the file itself.
        if any(part.startswith(hidden_prefixes) for part in path.parts):
            return True

        if any(part in opts.exclude_dirs for part in path.parent.parts):
            return True

        if path.name in opts.exclude_names:
            return True

        if opts.include_names and path.name not in opts.include_names:
            return True

        if path.suffix.lower() not in extensions:
            return True

        return False

    def to_model(path: Path):
        if model == "path":
            return str(path)

        if model == PyonirMedia:
            return PyonirMedia(path)

        pf = PyonirFile(str(path), app_ctx=app_ctx)

        if model == "file":
            return pf

        schema = model or (PyonirPage if pf.is_page else None)
        return dto_mapper(pf, schema) if schema else pf

    for path in Path(abs_dirpath).rglob("*"):
        if path.is_file() and not skip_file(path):
            yield to_model(path)


class PyonirCollection:
    """Query, filter, sort, group, and paginate files and directories."""

    def __init__(
        self,
        query_path: Path,
        data: list | None = None,
        app_ctx: AppCtx = None,
        model: object = None,
        query_filter: QueryOptions | None = None,
    ) -> None:
        self.query_path = query_path

        self.order_by: str = "file_created_on"
        self.order_dir: str = "asc"

        self.limit: int = 0
        self.max_count: int = 0
        self.curr_page: int = 0
        self.page_nums: list[int] = []
        self.where_key: str | None = None

        self.sorted_files: SortedList | None = None

        # Materialize once so generators can be reused safely.
        self.query_fs: list[PyonirFile] = list(data or
            query_fs(
                str(query_path),
                app_ctx=app_ctx,
                model=model,
                options=query_filter,
            )
        )

        self._filters: list[Callable] = []

    # ---------------------------------------------------------
    # Configuration
    # ---------------------------------------------------------

    def set_curr_page(self, pg: int):
        self.curr_page = max(0, int(pg or 0))
        return self

    def set_limit(self, limit: int):
        self.limit = max(0, int(limit or 0))
        return self

    def set_order_by(
        self,
        *,
        order_by: str,
        order_dir: str = "asc",
    ):
        if order_dir not in ("asc", "desc"):
            raise ValueError("order_dir must be 'asc' or 'desc'")

        self.order_by = order_by
        self.order_dir = order_dir
        self.sorted_files = None
        return self

    def set_params(self, params: dict):
        for key in (
            "limit",
            "curr_page",
            "max_count",
            "page_nums",
            "order_by",
            "order_dir",
            "where_key",
        ):
            if key not in params:
                continue

            value = params[key]

            if key in ("limit", "curr_page", "max_count"):
                try:
                    value = max(0, int(value or 0))
                except (ValueError, TypeError):
                    value = 0

            setattr(self, key, value)

        if self.order_dir not in ("asc", "desc"):
            raise ValueError("order_dir must be 'asc' or 'desc'")

        self.sorted_files = None
        return self

    # ---------------------------------------------------------
    # Sorting
    # ---------------------------------------------------------

    @staticmethod
    def _normalize_sort_value(value: Any):
        """Normalize values to make sorting predictable."""

        if isinstance(value, datetime):
            return value.timestamp()

        if value is None:
            return None

        if isinstance(value, (int, float)):
            return value

        if isinstance(value, str):
            return value.casefold()

        return str(value).casefold()

    def sorting_key(self, x: Any):
        from ...utils import get_attr

        value = self._normalize_sort_value(
            get_attr(x, self.order_by)
        )

        # Tuple sorting keeps None values at the end in both directions.
        if value is None:
            return (1, 0)

        if self.order_dir == "desc":
            return (0, _Descending(value))

        return (0, value)

    # ---------------------------------------------------------
    # Internal collection handling
    # ---------------------------------------------------------

    def _get_collection(self) -> SortedList:
        """Return the current sorted and filtered collection."""

        if self.sorted_files is None:
            from ...utils import get_attr

            items = self.query_fs

            # Apply chained filters.
            for filter_func in self._filters:
                items = list(filter(filter_func, items))

            self.sorted_files = SortedList(
                items,
                key=self.sorting_key,
            )

            self.max_count = len(self.sorted_files)

        return self.sorted_files

    def _invalidate(self):
        self.sorted_files = None
        return self

    # ---------------------------------------------------------
    # Filtering
    # ---------------------------------------------------------

    def where(
        self,
        attr,
        op: str = "=",
        value=None,
    ):
        """Filter collection items by attribute or callable."""

        from ...utils import get_attr

        if callable(attr):
            self._filters.append(attr)
            return self._invalidate()

        if op not in ("=", "!=", ">", "<", ">=", "<=", "in", "contains"):
            raise ValueError(f"Unsupported operator: {op}")

        def match(item):
            actual = get_attr(item, attr)

            if op == "=":
                return actual == value

            if op == "!=":
                return actual != value

            if op == "in":
                return actual in value if actual is not None else False

            if op == "contains":
                return value in actual if actual is not None else False

            if actual is None or value is None:
                return False

            if op == ">":
                return actual > value

            if op == "<":
                return actual < value

            if op == ">=":
                return actual >= value

            if op == "<=":
                return actual <= value

            return False

        self._filters.append(match)
        return self._invalidate()

    def find(
        self,
        value: Any,
        from_attr: str = "file_name",
    ) -> PyonirFile | None:
        """Return the first item matching an attribute value."""

        from ...utils import get_attr

        return next(
            (
                item
                for item in self._get_collection()
                if get_attr(item, from_attr) == value
            ),
            None,
        )

    # ---------------------------------------------------------
    # Grouping
    # ---------------------------------------------------------

    def group_by(
        self,
        attr: str | Callable,
        *,
        sort: bool = False,
    ) -> dict[Any, list[PyonirFile]]:
        """
        Group collection items by an attribute or callable.

        Args:
            attr: Attribute path or function accepting an item.
            sort: Sort groups by their keys.

        Returns:
            Dictionary mapping group keys to lists of files.

        Examples:
            query.group_by("file_extension")

            query.group_by("file_status")

            query.group_by(
                lambda file: file.file_created_on.year
            )
        """

        from ...utils import get_attr

        groups = defaultdict(list)

        key_func = (
            attr if callable(attr)
            else lambda item: get_attr(item, attr)
        )

        for item in self._get_collection():
            groups[key_func(item)].append(item)

        if sort:
            return dict(
                sorted(
                    groups.items(),
                    key=lambda pair: (
                        pair[0] is None,
                        str(pair[0]).casefold(),
                    ),
                )
            )

        return dict(groups)

    # ---------------------------------------------------------
    # Pagination
    # ---------------------------------------------------------

    def paginated_collection(
        self,
        reverse_order: bool = True,
    ) -> PyonirPagination:
        """Paginate the filtered and sorted collection."""

        # Preserve the original method's reverse_order behavior.
        self.order_dir = "desc" if reverse_order else "asc"
        self.sorted_files = None

        files = self._get_collection()
        total = len(files)

        self.max_count = total

        if not self.limit:
            page_num = 0
            page_nums = []
            items = list(files)

        else:
            total_pages = (
                (total + self.limit - 1) // self.limit
            )

            page_num = self.curr_page or 1
            page_num = min(max(page_num, 1), max(total_pages, 1))

            start = (page_num - 1) * self.limit
            end = start + self.limit

            page_nums = list(range(1, total_pages + 1))
            items = list(files.islice(start, end))

        self.page_nums = page_nums

        return PyonirPagination(
            curr_page=page_num,
            page_nums=page_nums,
            limit=self.limit,
            max_count=total,
            items=items,
        )

    def paginate(
        self,
        start: int,
        end: int,
        reverse_order: bool = False,
    ):
        """Return a slice of the sorted collection."""

        files = self._get_collection()

        return files.islice(
            start,
            end,
            reverse=reverse_order,
        )

    # ---------------------------------------------------------
    # Collection protocol
    # ---------------------------------------------------------

    def __len__(self):
        return len(self._get_collection())

    def __iter__(self):
        return iter(self._get_collection())

    # ---------------------------------------------------------
    # Parameter parsing
    # ---------------------------------------------------------

    @staticmethod
    def parse_params(param: str) -> dict:
        """Parse expressions such as status:active or size:>=100."""

        key, separator, value = param.partition(":")

        if not separator:
            raise ValueError(f"Invalid query parameter: {param}")

        value = value.strip()

        operators = {
            ">=": ">=",
            "<=": "<=",
            ">": ">",
            "<": "<",
            "=": "=",
        }

        op = "="

        for prefix, operator in operators.items():
            if value.startswith(prefix):
                op = operator
                value = value[len(prefix):].strip()
                break

        return {
            "attr": key.strip(),
            "op": op,
            "value": PyonirCollection.coerce_bool(value),
        }

    @staticmethod
    def coerce_bool(value: str) -> bool | str:
        value = value.strip()

        if value.lower() == "true":
            return True

        if value.lower() == "false":
            return False

        return value

    # ---------------------------------------------------------
    # Previous / Next
    # ---------------------------------------------------------

    @staticmethod
    def prev_next(input_file: PyonirFile):
        """Return previous and next visible files."""

        from ...utils import dict_to_class

        files = (
            file
            for file in query_fs(input_file.file_dirpath)
            if file.file_status != "hidden"
        )

        previous = None

        for current in files:
            if current.file_path == input_file.file_path:
                next_file = next(files, None)
                return dict_to_class({
                    "next": next_file,
                    "prev": previous,
                })

            previous = current

        return dict_to_class({
            "next": None,
            "prev": None,
        })


class _Descending:
    """Reverse comparable values without negating strings."""

    def __init__(self, value):
        self.value = value

    def __lt__(self, other):
        return self.value > other.value

    def __eq__(self, other):
        return self.value == other.value
