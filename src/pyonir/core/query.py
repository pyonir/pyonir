from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Generator, Any, Iterator, Generic, TypeVar
import re

from sortedcontainers import SortedList


T = TypeVar("T")

@dataclass
class BasePagination:
    limit: int = 0
    max_count: int = 0
    curr_page: int = 0
    page_nums: list[int] = field(default_factory=list)
    items: list[PyonirFile|PyonirMedia] = field(default_factory=list)

    def __iter__(self) -> Iterator[PyonirFile]:
        return iter(self.items)

    def to_dict(self, **kwargs) -> dict:
        from pyonir.utils import json_serial
        return {
            "limit": self.limit,
            "max_count": self.max_count,
            "curr_page": self.curr_page,
            "page_nums": self.page_nums,
            "items": [json_serial(item) for item in self.items]
        }

@dataclass
class PyonirPagination(BasePagination, Generic[T]):
    items: Iterator[T] = field(default_factory=iter)


class Graphiti:
    """
    Graphiti is a Graphql like method for modeling an object from strings
    """
    QUERY_KEY = "@graphiti"
    """Query parameter key that signals the system to execute logic based on URL query arguments."""

    def __init__(self, query: str = None, from_data: object = None, app_ctx: list = None):
        self.__query__ = Graphiti.parse_query(query) if isinstance(query, str) else query
        self.__as_dict__: dict = {}
        self.__as_scalr__ = None
        self.__app_ctx__ = app_ctx or (None, None, None, None, None)
        if query and from_data:
            self._hydrate(from_data)

    def create(self, data: Any):
        if isinstance(data, list):
            return [Graphiti(self.__query__, from_data=itm, app_ctx=self.__app_ctx__) for itm in data]
        res = Graphiti(self.__query__, app_ctx=self.__app_ctx__, from_data=data)
        return res

    def _hydrate(self, data: Any):
        from ..core.mappers import lookup_fk
        from ..utils import get_attr
        _, _, _, _, data_dir = self.__app_ctx__
        for alias_key, src_key, rt_ref_key, nested in self.__query__:
            v = get_attr(data, rt_ref_key or src_key)
            if nested:
                v = lookup_fk(v, self.__app_ctx__) if data_dir else v
                outer_value = nested.create(v)
                self._add(alias_key, outer_value)
            else:
                lv = lookup_fk(v, self.__app_ctx__) if data_dir else v
                outer_value = get_attr(lv, src_key) if v != lv else v
                self._add(alias_key, outer_value)

        return self

    @staticmethod
    def get_alias(v: str, gobj: 'Graphiti' = None):
        """Returns a tuple of strings where the left value is the alias and right is the source"""
        src_alias, src_key = v.split(':',1) if ':' in v else (v,v)
        if gobj: gobj.set_alias(src_alias, src_key)
        return src_alias, src_key

    @staticmethod
    def parse_query(query_model: str):
        """deserialize query model"""
        has_obj = query_model.startswith('{') and query_model.endswith('}')
        if query_model[0] == '.' and not has_obj:
            return [(None, query_model[1:], None, None)]
        query_model = query_model[1:len(query_model)-1] if has_obj else query_model
        src_keys = re.split(r',\s*(?![^{}]*\})', query_model )
        res = []
        for src_key in src_keys:
            has_nested = re.findall(r'([\w:]*|[\w.]*|[\w]){(\s?.*)}', src_key)
            if has_nested:
                for src_key, inner_keys in has_nested:
                    alias_key, src_key = Graphiti.get_alias(src_key)
                    rt_ref_key = src_key.split('.',1)[0] if '.' in src_key else None
                    res.append((alias_key, src_key, rt_ref_key, Graphiti(inner_keys)))
            else:
                alias_key, src_key = Graphiti.get_alias(src_key)
                rt_ref_key = src_key.split('.',1)[0] if '.' in src_key else None
                res.append((alias_key, src_key, rt_ref_key, None))
        return res

    def set_alias(self, src_alias: str, src_key: str):
        if src_alias != src_key:
            self.__alias__[src_alias] = src_key

    def _add(self, key, value):
        if not key:
            self.__as_scalr__ = value
            return
        self.__as_dict__[key] = value
        setattr(self, key, value)

    def to_dict(self, **kwargs):
        return self.__as_dict__ or self.__as_scalr__

    def value(self) -> Any:
        return self.__as_dict__ or self.__as_scalr__

class CollectionQuery:
    """Base class for querying files and directories"""
    _cache: dict[str, Any] = {}

    def __init__(self, query_path: str,
                app_ctx: AppCtx = None,
                model: object = None,
                query_filter: QueryOptions | None = None,) -> None:

        self.query_path = query_path
        self.order_by: str = 'file_created_on' # column name to order items by
        self.order_dir: str = 'asc' # asc or desc
        self.limit: int = 0
        self.max_count: int = 0
        self.curr_page: int = 0
        self.page_nums: list[int, int] = None
        self.where_key: str = None
        self.sorted_files: SortedList = None
        self.query_fs: Generator[PyonirFile] = query_fs(query_path,
                              app_ctx = app_ctx,
                              model = model,
                              options=query_filter)

    def set_curr_page(self, pg: int):
        self.curr_page = int(pg) if pg else 0
        return self

    def set_limit(self, limit: int):
        self.limit = int(limit) if limit else 0
        return self

    def set_order_by(self, *, order_by: str, order_dir: str = 'asc'):
        self.order_by = order_by
        self.order_dir = order_dir
        return self

    def set_params(self, params: dict):
        for k in ['limit', 'curr_page','max_count','page_nums','order_by','order_dir','where_key']:
            if k in params:
                if k in ('limit', 'curr_page', 'max_count') and params[k]:
                    try:
                        params[k] = int(params[k])
                    except ValueError:
                        params[k] = 0
                setattr(self, k, params[k])
        return self

    def sorting_key(self, x: any):
        from ..utils import get_attr
        if self.order_dir not in ("asc", "desc"):
            raise ValueError("order_dir must be 'asc' or 'desc'")

        def _invert(val):
            # For numbers and timestamps
            if isinstance(val, (int, float)):
                return -val
            # For strings: reverse lexicographic order
            if isinstance(val, str):
                return "".join(chr(255 - ord(c)) for c in val)
            # Fallback
            return val

        value = get_attr(x, self.order_by)

        # If sorting by datetime-like values
        if isinstance(value, datetime):
            value = value.timestamp()

        # If value is None, push it to the end consistently
        if value is None:
            return float("inf") if self.order_dir == "asc" else float("-inf")

        return value if self.order_dir == "asc" else _invert(value)

    def paginated_collection(self, reverse_order=True)-> BasePagination:
        """Paginates a list into smaller segments based on curr_pg and display limit"""
        from sortedcontainers import SortedList
        self.order_dir = 'desc' if reverse_order else 'asc'
        if not self.sorted_files:
            if self.order_by:
                self.sorted_files = SortedList(self.query_fs, self.sorting_key)
            if self.where_key:
                where_key = [self.parse_params(ex) for ex in self.where_key.split(',')]
                self.sorted_files = SortedList(self.where(**where_key[0]), self.sorting_key)

        force_all = not self.limit

        self.max_count = self.max_count or len(self.sorted_files)
        page_num = 0 if force_all else self.curr_page or 1
        start = (page_num * self.limit) - self.limit
        end = (self.limit * page_num)
        pg = (self.max_count // self.limit) + (self.max_count % self.limit > 0) if self.limit > 0 else 0
        pag_data = self.paginate(start=start, end=end, reverse_order=reverse_order) if not force_all else self.sorted_files

        return BasePagination(
            curr_page = page_num,
            page_nums = [n for n in range(1, pg + 1)] if pg else [],
            limit = self.limit,
            max_count = self.max_count,
            items = list(reversed(pag_data)) if reverse_order and force_all else list(pag_data)
        )

    def paginate(self, start: int, end: int, reverse_order: bool = False):
        """Returns a slice of the items list"""
        sl = self.sorted_files.islice(start, end, reverse=reverse_order) if end else self.sorted_files
        return sl

    def find(self, value: any, from_attr: str = 'file_name') -> PyonirFile:
        """Returns the first item where attr == value"""
        return next((item for item in self.sorted_files if getattr(item, from_attr, None) == value), None)

    def where(self, attr, op="=", value=None) -> 'AbstractFSQuery':
        """Returns a list of items where attr == value"""
        from pyonir.core.utils import get_attr

        def match(item):
            actual = get_attr(item, attr)
            if not hasattr(item, attr):
                return False
            if actual and not value:
                return True # checking only if item has an attribute
            elif op == "=":
                return actual == value
            elif op == "in" or op == "contains":
                return actual in value if actual is not None else False
            elif op == ">":
                return actual > value
            elif op == "<":
                return actual < value
            elif op == ">=":
                return actual >= value
            elif op == "<=":
                return actual <= value
            elif op == "!=":
                return actual != value
            return False
        if callable(attr): match = attr
        if not self.sorted_files:
            self.sorted_files = SortedList(self.query_fs, lambda x: get_attr(x, self.order_by) or x)
        target = list(self.sorted_files)
        self.max_count = sum(1 for _ in filter(match, target))
        self.sorted_files = SortedList(filter(match, target))
        return self

    def __len__(self):
        return self.sorted_files and len(self.sorted_files) or 0

    def __iter__(self):
        return iter(self.sorted_files)

    @staticmethod
    def parse_params(param: str) -> dict:
        k, _, v = param.partition(':')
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
        return {"attr": k.strip(), "op":op, "value": CollectionQuery.coerce_bool(v)}

    @staticmethod
    def coerce_bool(value: str) -> bool | str:
        d = ['false', 'true']
        try:
            i = d.index(value.lower().strip())
            return True if i else False
        except ValueError as e:
            return value.strip()

    @staticmethod
    def prev_next(input_file: 'PyonirFile'):
        """Returns the previous and next files relative to the input file"""
        from pyonir.core.mapper import dict_to_class
        from pyonir.core.database import query_fs
        prv = None
        nxt = None
        _collection: Generator[PyonirFile] = query_fs(input_file.file_dirpath)
        for cfile in _collection:
            if cfile.file_status == 'hidden': continue
            if cfile.file_path == input_file.file_path:
                nxt = next(_collection, None)
                break
            else:
                prv = cfile
        return dict_to_class({"next": nxt, "prev": prv})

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

    from ..core.parser import PyonirFile
    from ..services.page_repository import BasePage
    from ..services.media_repository import PyonirMedia
    from ..core.mappers import dto_mapper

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

        schema = model or (BasePage if pf.is_page else None)
        return dto_mapper(pf, schema) if schema else pf

    for path in Path(abs_dirpath).rglob("*"):
        if path.is_file() and not skip_file(path):
            yield to_model(path)