import os, re
from dataclasses import field, dataclass
from typing import Tuple, Dict, List, Any
from urllib.parse import urlsplit, urlencode, parse_qsl
from pathlib import Path

from ..types import PyonirProtocol
from ..types.common import AppCtx
from ..utils import get_file_created, open_file, get_attr, extract_parameters

# Pre-compile regular expressions for better performance
_RE_LEADING_SPACES = re.compile(r'^\s+')

# Constants
DICT_DELIM = ": "
LST_DLM = ":-"
LST_DICT_DLM = "-"
STR_DLM = ":` "
ILN_DCT_DLM = ":: "
BLOCK_DELIM = ":|"
BLOCK_PREFIX_STR = "==="
BLOCK_CODE_FENCE = "````"
SINGLE_LN_COMMENT = '#'
MULTI_LN_COMMENT = '#|'
# LOOKUP_EMBED_PREFIX = '$'
LOOKUP_DIR_PREFIX = '$dir'
LOOKUP_DATA_PREFIX = '$data'
LOOKUP_FILE_PREFIX = '$file' # when self referencing
LOOKUP_CALLER_PREFIX = '$call'
FILTER_KEY = '@filter'
RENDER_KEY = '@render'
DIRECTIVE_PREFIX = '$'
VIRTUAL_ROUTES_FILENAME: str = '.virtual_routes'

# Global cache
VNS: List[str] = []


class FileStatuses(str):
    UNKNOWN = "unknown"
    """Read only by the system often used for temporary and unknown files"""

    PROTECTED = "protected"
    """Requires authentication and authorization. can be READ and WRITE."""

    FORBIDDEN = "forbidden"
    """System only access. READ ONLY"""

    PUBLIC = "public"
    """Access external and internal with READ and WRITE."""


@dataclass(slots=True)
class LookupFileReference:
    table: str
    filename: str
    value: str
    app_ctx: AppCtx | None = None
    lookup_field: str | None = None
    _prefix: str = LOOKUP_DATA_PREFIX
    _query_params: dict = field(default_factory=dict)
    _hash_params: str | None = None
    _path: Path | None = None

    def __post_init__(self):
        if self.app_ctx is None:
            self.app_ctx = self.pyonir_app.app_ctx

    def __str__(self) -> str:
        return self.url

    @property
    def pyonir_app(self):
        from ..core.context import get_current_app
        return get_current_app()

    @property
    def path(self) -> Path:
        if self._path is None:
            self._path = self._resolve_path()
        return self._path

    @property
    def url(self) -> str:
        path = f"{self._prefix}/{self.table}/{self.filename}"

        query = urlencode(self._query_params, doseq=True)

        fragment = self._hash_params
        if fragment is None and self._prefix == LOOKUP_DATA_PREFIX:
            fragment = f"data.{self.lookup_field}" if self.lookup_field else "data"

        if query:
            path += f"?{query}"

        if fragment:
            path += f"#{fragment}"

        return path

    def resolve(self, app_ctx: AppCtx | None = None):
        from ..utils import get_attr, import_module
        from ..core.query import CollectionQuery, Graphiti, QueryOptions
        from ..services.media_repository import PyonirMedia
        # Ref parameters with model will return a generic model to represent the data value
        filepath = self.path
        if filepath is None:
            return

        model = None
        app_ctx = app_ctx or self.app_ctx or self.pyonir_app.app_ctx
        query_params = self._query_params
        generic_model_properties = query_params.get('model')
        graphiti_model_properties = query_params.get(Graphiti.QUERY_KEY)

        if generic_model_properties == 'PyonirMedia':
            model = PyonirMedia

        if not model and generic_model_properties:
            if '.' in generic_model_properties and not graphiti_model_properties:
                pkg, mod = os.path.splitext(generic_model_properties)
                mod = mod[1:]
                model = import_module(pkg, callable_name=mod)
            else:
                model = Graphiti(generic_model_properties, app_ctx=app_ctx)
        if not model and graphiti_model_properties:
            model = Graphiti(graphiti_model_properties, app_ctx=app_ctx)

        if filepath.is_dir():

            include_extensions = tuple(filter(None, query_params.get('include_extensions', 'md').split('|')))
            include_names = tuple(filter(None, query_params.get('include_names', '').split('|')))
            return_all_files = query_params.get('limit','') == '*'
            query_options = QueryOptions(extensions=include_extensions,
                                         include_names=include_names,
                                         exclude_names=(self.filename, 'index.md'),
                                         force_all=return_all_files
                                         )
            collection = CollectionQuery(filepath,
                                         app_ctx=app_ctx,
                                         model=model,
                                         query_filter=query_options)
            _data = collection.set_params(query_params).paginated_collection()
        else:
            _data = PyonirFile.from_cache(str(filepath), app_ctx=app_ctx, model=model)
            if model: _data = _data.to_schema()
        res = get_attr(_data, self._hash_params) or _data
        return res

    def _resolve_path(self) -> Path | None:

        roots = {
            LOOKUP_DATA_PREFIX: self.app_ctx[4],
            LOOKUP_DIR_PREFIX: self.app_ctx[2],
        }

        if self._prefix not in roots:
            raise ValueError(
                f"Unknown lookup prefix: {self._prefix}"
            )

        root = Path(roots[self._prefix]).resolve()

        path = (
            root / self.table / self.filename
        ).resolve()

        # Prevent references from escaping the configured root.
        if not path.is_relative_to(root):
            raise ValueError(
                f"Reference escapes storage root: {self.url}"
            )

        render_function = self.pyonir_app.renderers.get("pyformat")
        path = Path(render_function(str(path)))
        return path if path.exists() else None

    @staticmethod
    def has_ref(value: str):
        prefixes = (LOOKUP_DATA_PREFIX, LOOKUP_DIR_PREFIX)
        return value.startswith(prefixes)

    @classmethod
    def from_ref(cls, value: str, app_ctx: AppCtx | None = None) -> "LookupFileReference":
        prefixes = (LOOKUP_DATA_PREFIX, LOOKUP_DIR_PREFIX)
        parts = urlsplit(value)


        prefix, sep, relative_path = parts.path.partition("/")

        if not sep or prefix not in prefixes:
            raise ValueError(
                f"Invalid lookup reference: {value!r}"
            )

        path = Path(relative_path)

        if (
            not path.name
            or path.is_absolute()
            or ".." in path.parts
        ):
            raise ValueError(
                f"Invalid lookup path: {relative_path!r}"
            )

        table = path.parent.as_posix()
        if table == ".":
            table = ""

        fragment = parts.fragment or None
        lookup_field = (
            fragment.removeprefix("data.")
            if fragment and fragment.startswith("data.")
            else None
        )

        return cls(
            table=table,
            filename=path.name,
            lookup_field=lookup_field,
            value=value,
            app_ctx=app_ctx,
            _prefix=prefix,
            _query_params=dict(
                parse_qsl(
                    parts.query,
                    keep_blank_values=True,
                )
            ),
            _hash_params=fragment,
        )

class PyonirFile:
    _virtual_route_filename: str = f'{VIRTUAL_ROUTES_FILENAME}.md'
    _routes_dirname: str = "pages"
    """Directory name that contains page files served as file based routing"""
    _invalidate_cache: bool = False
    """Flag to invalidate file cache on next access"""
    _private_prefixes: list = ['@']
    app = None

    def __init__(self,
                file_path: str,
                app_ctx: "AppCtx" = None,
                model: object = None,
                text_string: str = None):
        from .cache import file_cache
        name, ext = os.path.splitext(os.path.basename(file_path))
        self.app_ctx = app_ctx
        self._blob_keys = []
        self._filters = {}
        self.schema = model
        self.file_ext = ext
        self.file_name = name
        self._file_path = str(file_path)
        self._file_dirpath = os.path.dirname(file_path)  # path to files contents directory
        self.file_dirname = os.path.basename(self.file_dirpath)
        self.file_contents_dirpath = None
        # file data processing
        self.text_string = text_string
        self.file_lines = None
        self.file_line_count = None
        self.data: dict = {}
        self.is_virtual_route = None
        self.is_virtual_catchall_route = False
        self.is_page = None
        self._retry = []
        # Page specific attributes
        ctx_name, ctx_url, contents_dirpath, ssg_path, datastore_path = app_ctx or (
            "", "", None, None, None
        )
        file_path = Path(file_path)
        if not self.text_string and file_path.is_relative_to(contents_dirpath):

            # Resolve relative path from contents directory
            contents_relpath = (
                file_path.relative_to(contents_dirpath)
                if contents_dirpath is not None
                else None
            )

            contents_dirname = contents_relpath.parts[0] if contents_relpath else ""

            is_page = contents_dirname == self._routes_dirname

            self.file_contents_dirpath = contents_dirpath or file_path.parent
            self.is_page = is_page

            self.is_home = (
                is_page
                and contents_relpath == Path(self._routes_dirname) / "index"
            )

            self.is_virtual_route = (
                file_path.name == PyonirFile._virtual_route_filename
            )

            # Page attributes
            if not self.is_virtual_route:
                if contents_relpath is not None:
                    route_path = (
                        Path(*contents_relpath.parts[1:])
                        if is_page
                        else contents_relpath
                    )

                    # Remove index filename for page routes
                    if is_page and route_path.stem == "index":
                        route_path = route_path.parent
                    else:
                        route_path = route_path.with_suffix("")

                    surl = route_path.as_posix()
                    if surl == ".":
                        surl = ""
                else:
                    surl = ""

                slug = "/".join(
                    part.strip("/")
                    for part in (ctx_url or "", surl)
                    if part and part.strip("/")
                ).lower()

                url = "/" if self.is_home else f"/{slug}"

                self.data["url"] = url
                self.data["slug"] = slug

        # process file data
        self.deserializer()
        # Post-processing
        self.extend_data()
        self.apply_renderer()
        file_cache.add(self)

    @classmethod
    def from_cache(cls, file_path: str, app_ctx: "AppCtx" = None,
                model: object = None,
                text_string: str = None):
        from .cache import file_cache
        cache_file = file_cache.read(file_path)
        if cache_file and model:
            cache_file.schema = model
        return cache_file or cls(file_path=file_path, app_ctx=app_ctx, model=model, text_string=text_string)

    @property
    def file_path(self):
        return self._file_path

    @property
    def file_dirpath(self):
        return self._file_dirpath

    def retry_virtual(self, target_route: str = None):
        """Replays deserializing line with new values"""
        for key, retry_value, context in self._retry:
            route_path = (context or {}).pop("namespace", None)
            route_callback = (context or {}).pop("callback", None)
            v = None
            if route_path != target_route: continue
            if isinstance(retry_value, LookupFileReference):
                v = retry_value.resolve(self.app_ctx)
            if callable(route_callback):
                v = route_callback(retry_value)
            update_nested(key.split('.'), self.data, data_update=v)

        self._retry.clear()

    def extend_data(self):
        """Merges file data from another file"""
        ext = self.data.get('@extends')
        if not ext: return
        self.data = {**ext, **self.data}

    def apply_renderer(self, render_map: list | None = None):
        """Applies render methods to data attributes"""
        file_renderers = self.data.pop(RENDER_KEY, [])
        if file_renderers:
            render_map = [(self.app.renderers.get(r), file_renderers[r], self.app) for r in file_renderers.keys()]
        render_map = render_map or []
        for render_func, render_props, render_app in render_map:
            for prop in render_props:
                prop_value = get_attr(self.data, prop)
                extra_context = {"page": self.data}
                rendered_prop_value = render_func(prop_value, extra_context)
                # assign new value to data
                update_nested(prop, self.data, data_update=rendered_prop_value)

    def deserializer(self):
        """Deserialize file line strings into map object"""
        if self.file_ext == ".md" or self.text_string:
            lines = open_file(self.file_path) or self.text_string
            self.file_lines = lines.strip().split("\n") if lines else []
            self.file_line_count = len(self.file_lines)
            if self.file_line_count > 0:
                # from pyonir.core.parsely import process_lines
                process_lines(self.file_lines, cursor=0, data_container=self.data, file_ctx=self)
        elif self.file_ext == ".json":
            self.data = open_file(self.file_path, rtn_as="json") or {}
        return True

    def __lt__(self, other: 'PyonirFile') -> bool:
        """Compares two PyonirFile instances based on their created_on attribute."""
        if not isinstance(other, PyonirFile):
            return True
        return self.file_created_on < other.file_created_on

    @property
    def file_exists(self):
        return os.path.exists(self.file_path)

    @property
    def file_modified_on(self):  # Datetime
        from datetime import datetime
        import pytz

        return (
            datetime.fromtimestamp(os.path.getmtime(self.file_path), tz=pytz.UTC)
            if self.file_exists
            else None
        )

    @property
    def file_created_on(self):  # Datetime
        return get_file_created(self.file_path) if self.file_exists else None

    @property
    def file_status(self) -> str:  # String
        return (
            FileStatuses.PROTECTED
            if self.file_name.startswith("_")
            else FileStatuses.FORBIDDEN
            if self.file_name.startswith(".")
            else FileStatuses.PUBLIC
        )

    # @staticmethod
    # def process_site_filter(filter_name: str, value: any, kwargs=None):
    #     from pyonir import Site
    #
    #     if not Site or (not Site.SSG_IN_PROGRESS and not Site.server):
    #         return value
    #     site_filter = Site.Parsely_Filters.get(filter_name)
    #     return site_filter(value, kwargs) if site_filter else value

    @classmethod
    def load(cls, json_str: str) -> dict:
        """converts parsely string to python dictionary object"""
        f = cls("", text_string=json_str)
        return f.data

    @staticmethod
    def loads(data: dict) -> str:
        """converts python dictionary object to parsely string"""
        return serializer(data)

    def refresh_data(self):
        """Parses file and update data values"""
        self.data = {}
        self._blob_keys.clear()
        self.deserializer()
        # self.apply_filters()
        self.extend_data()

    def prev_next(self):
        from pyonir.core.query import CollectionQuery

        if self.file_dirname != "pages" or self.is_home:
            return None
        return CollectionQuery.prev_next(self)

    def insert_filter(self, filter_key: str, data_key: str):
        """Adds post processing filters to apply to data value"""
        if not filter_key in self._filters: self._filters[filter_key] = []
        self._filters[filter_key].append(data_key)

    def to_schema(self, schema: object = None) -> 'PyonirPage':
        """Returns a schema representation of the file data"""
        from ..core.mappers import dto_mapper
        from ..core.page import PyonirPage
        if self.is_page and schema is None:
            schema = PyonirPage
        return dto_mapper(self, schema or self.schema) if (schema or self.schema and self.data) else self.data

    def to_named_tuple(self):
        """Returns a tuple representation of the file data"""
        from collections import namedtuple

        file_keys = [
            *self.data.keys(),
            "file_name",
            "file_ext",
            "file_path",
            "file_dirpath",
            "file_dirname",
        ]
        PageTuple = namedtuple("PageTuple", file_keys)
        return PageTuple(
            **self.data,
            file_name=self.file_name,
            file_ext=self.file_ext,
            file_path=self.file_path,
            file_dirpath=self.file_dirpath,
            file_dirname=self.file_dirname,
        )

    def to_dict(self, **kwargs):
        """Returns a dictionary representation of the file data"""
        from ..utils import to_dict
        return to_dict(self, **kwargs) if self.file_exists else self.data

    def render_html(self, req) -> str:
        """Renders and html output"""
        page = self.to_schema()
        app_ctx = req.ctx_app
        app_ctx.apply_globals({"prevNext": self.prev_next, "page": page, "request": req})
        self.apply_renderer(req.file_route_renderers)
        html = app_ctx.template_environment.get_template(page.template).render()
        return html

    def render_json(self, data_value: any = None) -> str:
        """Outputs a json string"""
        from ..utils import to_json
        data = data_value or self
        return to_json(data)

    def generate_static_file(self, page_request: "PyonirASGIRequest" = None, rtn_results=False):
        """Generate target file as html or json. Takes html or json content to save"""
        from ..utils import create_file
        from ..server.request import PyonirASGIRequest
        page_request: PyonirASGIRequest = page_request
        count = 0
        html_data = None
        json_data = None
        ctx_static_path = self.app_ctx[3]
        ctx_static_route = self.app_ctx[1]
        ctx_app = page_request.ctx_app
        slug = self.data.get("slug")

        path_to_static_api = ctx_static_path / ctx_app.api_dirname / slug / "index.json"
        path_to_static_html = ctx_static_path  / slug / "index.html"

        # -- Render Content --
        html_data = self.render_html(page_request)
        json_data = self.render_json({
            "status_code": 200,
            "message": "static",
            "data": self.data,
        })

        # -- Save contents --
        count += create_file(str(path_to_static_html), html_data)
        count += create_file(str(path_to_static_api), json_data)

        # if page_request:
        #     for pgnum in range(1, page_request.paginate):
        #         path_to_static_html = os.path.join(
        #             self.file_ssg_html_dirpath, str(pgnum + 1), "index.html"
        #         )
        #         path_to_static_api = os.path.join(
        #             self.file_ssg_api_dirpath, str(pgnum + 1), "index.json"
        #         )
        #         page_request.query_params["pg"] = pgnum + 1
        #         count += render_save()

        # -- Return contents without saving --
        if rtn_results:
            return html_data, json_data

        return count

def parse_markdown(content, kwargs):
    """Parse markdown string using mistletoe with htmlattributesrenderer"""
    import html, mistletoe

    # from mistletoe.html_attributes_renderer import HTMLAttributesRenderer
    if not content:
        return content
    res = mistletoe.markdown(content)
    # res = mistletoe.markdown(content, renderer=HTMLAttributesRenderer)
    return html.unescape(res)


def count_tabs(str_value: str, tab_width: int = 4) -> int:
    """Returns number of tabs for provided string using cached regex"""
    try:
        match = _RE_LEADING_SPACES.match(str_value.replace('\n', ''))
        return round(len(match.group()) / tab_width) if match else 0
    except Exception:
        return 0

def update_nested(attr_path, data_src: dict, data_merge=None, data_update=None, find=None) -> tuple[bool, dict]:
    """
    Finds or updates target value based on an attribute path.

    Args:
        attr_path (list): Attribute path as list or dot-separated string.
        data_src (dict): Source data to search or update.
        data_merge (Any, optional): Value to merge.
        data_update (Any, optional): Value to replace at path.
        find (bool, optional): If True, only retrieve the value.

    Returns:
        tuple[bool, Any]: (completed, updated data or found value)
    """
    from ..utils import merge_dict
    def update_value(target, val):
        """Mutates target with val depending on type compatibility."""
        if target == val:
            return target
        if isinstance(target, list):
            if isinstance(val, list):
                target.extend(val)
            else:
                target.append(val)
        elif isinstance(target, dict) and isinstance(val, dict):
            if data_merge: merge_dict(val, target)
            if not data_merge: target.update(val)
        elif isinstance(target, str) and isinstance(val, str):
            return val
        return target

    # Normalize attribute path
    if isinstance(attr_path, str):
        attr_path = attr_path.strip().split('.')
    if not attr_path:
        return True, update_value(data_src, data_merge)

    completed = len(attr_path) == 1

    # Handle list source at top-level
    if isinstance(data_src, list):
        _, merged_val = update_nested(attr_path, {}, data_merge)
        return update_nested(None, data_src, merged_val)

    # Navigate deeper if not at last key
    current_data = {}
    if not completed:
        for i, key in enumerate(attr_path):
            if find:
                current_data = (data_src.get(key) if not current_data else current_data.get(key))
            else:
                completed, current_data = update_nested(
                    attr_path[i + 1:],
                    data_src.get(key, current_data),
                    find=find,
                    data_merge=data_merge,
                    data_update=data_update
                )
                update_value(data_src, {key: current_data})
                if completed:
                    break
    else:
        # Last key operations
        key = attr_path[-1].strip()

        if find:
            return True, data_src.get(key)

        if data_update is not None:
            return completed, update_value(data_src, {key: data_update})

        # If key not in dict, wrap merge value in a dict
        if isinstance(data_src, dict) and data_src.get(key) is None:
            data_merge = {key: data_merge}

        if isinstance(data_merge, (str, int, float, bool)):
            data_src[key] = data_merge
        elif isinstance(data_src, dict):
            update_value(data_src.get(key, data_src), data_merge)
        else:
            update_value(data_src, data_merge)

    return completed, (data_src if not find else current_data)

def serializer(json_map: dict, namespace: list = [], inline_mode: bool = False, filter_params=None) -> str:
    """Converts python dictionary into parsely string"""

    if filter_params is None:
        filter_params = {}
    mode = 'INLINE' if inline_mode else 'NESTED'
    lines = []
    multi_line_keys = []
    is_block_str = False

    def pair_map(key, val, tabs):
        is_multiline = isinstance(val, str) and len(val.split("\n")) > 2
        if is_multiline or key in filter_params.get('_blob_keys', []):
            multi_line_keys.append((f"==={key.replace('content', '')}{filter_params.get(key, '')}", val.strip()))
            return
        if mode == 'INLINE':
            ns = ".".join(namespace)
            value = f"{ns}.{key}: {val}" if bool(namespace) else f"{key}: {val.strip()}"
            lines.append(value)
        else:
            if key:
                lines.append(f"{tabs}{key}: {val}")
            else:
                lines.append(f"{tabs}{val}")

    if isinstance(json_map, (str, bool, int, float)):
        tabs = '    ' * len(namespace)
        return f"{tabs}{json_map}"

    for k, val in json_map.items():
        tab_count = len(namespace) if namespace is not None else 0
        tabs = '    ' * tab_count
        if isinstance(val, (str, int, bool, float)):
            pair_map(k, val, tabs)

        elif isinstance(val, (dict, list)):
            delim = ':' if isinstance(val, dict) else ':-'
            if len(namespace) > 0:
                namespace = namespace + [k]
            else:
                namespace = [k]

            if mode == 'INLINE' and isinstance(val, list):
                ns = ".".join(namespace)
                lines.append(f"{ns}{delim}")
            elif mode == 'NESTED':
                lines.append(f"{tabs}{k}{delim}")

            if isinstance(val, dict):
                nested_value = serializer(json_map=val, namespace=namespace, inline_mode=inline_mode)
                lines.append(f"{nested_value}")
            else:
                maxl = len(val) - 1
                has_scalar = any([isinstance(it, (str, int, float, bool)) for it in val])
                for i, item in enumerate(val):
                    list_value = serializer(json_map=item, namespace=namespace, inline_mode=False)
                    lines.append(f"{list_value}")
                    if i < maxl and not has_scalar:
                        lines.append(f"    -")
            namespace.pop()

    if multi_line_keys:
        [lines.append(f"{mlk}\n{mlv}") for mlk, mlv in multi_line_keys]
    return "\n".join(lines)

# def resolve_filepath_ref(filepath: str, file_name: str, app_ctx):
#     from utils import get_attr, import_module
#     from core.query import CollectionQuery, Graphiti, QueryOptions
#     from services.media_repository import PyonirMedia
#     # Ref parameters with model will return a generic model to represent the data value
#     model = None
#     filepath, query_params, attr_path = extract_parameters(filepath)
#     as_dir = os.path.isdir(filepath)
#     generic_model_properties = query_params.get('model')
#     graphiti_model_properties = query_params.get(Graphiti.QUERY_KEY)
#
#     if not os.path.exists(filepath):
#         print(f"File path {filepath} can not be imported.")
#         return None
#     if generic_model_properties in ('PyonirMedia',):
#         model = PyonirMedia
#
#     if not model and generic_model_properties:
#         if '.' in generic_model_properties and not graphiti_model_properties:
#             pkg, mod = os.path.splitext(generic_model_properties)
#             mod = mod[1:]
#             model = import_module(pkg, callable_name=mod)
#         else:
#             model = Graphiti(generic_model_properties, app_ctx=app_ctx)
#     if not model and graphiti_model_properties:
#         model = Graphiti(graphiti_model_properties, app_ctx=app_ctx)
#
#     if as_dir:
#
#         include_extensions = tuple(filter(None, query_params.get('include_extensions', 'md').split('|')))
#         include_names = tuple(filter(None, query_params.get('include_names', '').split('|')))
#         return_all_files = query_params.get('limit','') == '*'
#         query_options = QueryOptions(extensions=include_extensions,
#                                      include_names=include_names,
#                                      exclude_names=(file_name, 'index.md'),
#                                      force_all=return_all_files
#                                      )
#         collection = CollectionQuery(filepath,
#                                      app_ctx=app_ctx,
#                                      model=model,
#                                      query_filter=query_options)
#         _data = collection.set_params(query_params).paginated_collection()
#     else:
#         if not attr_path: attr_path = 'data'
#         _data = PyonirFile(filepath, app_ctx=app_ctx, model=model)
#         if model: _data = _data.to_schema()
#     res = get_attr(_data, attr_path) or _data
#     return res

def normalize_lookup_path(value_path: str, file_ctx: PyonirFile = None):
    """Replace Lookup prefix with actual root path value"""
    # from utils import parse_url_params, extract_parameters

    def find_prefix(path: str, prefixes: tuple[str, ...] = None):
        prefixes = prefixes or (LOOKUP_DIR_PREFIX, LOOKUP_DATA_PREFIX, LOOKUP_CALLER_PREFIX)
        prefix = min(
            (p for p in prefixes if p in path),
            key=path.find,
            default=None
        )

        if prefix is None:
            return None, path

        return prefix, path.replace(prefix+'/', "", 1)

    if value_path.startswith((LOOKUP_DIR_PREFIX, LOOKUP_DATA_PREFIX, LOOKUP_CALLER_PREFIX)):
        prefix, vp = find_prefix(value_path)

        return f"{str(Path(file_ctx.file_contents_dirpath) / vp)}", prefix

    return value_path, None


# def process_lookups(value_str: str, file_ctx: PyonirFile = None, lookup_retry: bool = False) -> str | dict | list:
#     """Process $dir and $data lookups in the value string"""
#     app_ctx: list = file_ctx.app_ctx
#     file_name: str = file_ctx.file_name + file_ctx.file_ext
#
#     value_str, lookup_prefix = normalize_lookup_path(value_str, file_ctx)
#     has_template = "{" in value_str
#
#     if has_template:
#         ctx = {"lookup_prefix": lookup_prefix, "namespace": (VNS[0] if len(VNS) else None)}
#         value_str = execute_renderer(file_ctx, "pyformat", value_str, extra_context=ctx).lstrip('$')
#
#     if lookup_retry or lookup_prefix:
#         resf = resolve_filepath_ref(value_str, file_name, app_ctx)
#         return resf
#
#     return value_str

def deserialize_line(line_value: str, container_type: Any = None, file_ctx: PyonirFile = None) -> Any:
    """Deserialize string value to appropriate object type"""

    if not isinstance(line_value, str):
        return line_value

    def is_num(valstr):
        valstr = valstr.strip().replace(',', '')
        if valstr.isdigit():
            return int(valstr)
        try:
            return float(valstr)
        except ValueError:
            return 'NAN'

    line_value = line_value.strip()
    has_inline_dict_expression = DICT_DELIM in line_value and ', ' not in line_value

    if has_inline_dict_expression:
        v = parse_line(line_value)
        return group_tuples_to_objects([v], parent_container=dict())

    ctx = {"namespace": (VNS[0] if len(VNS) else None)}
    is_num = is_num(line_value)
    if is_num != 'NAN':
        return is_num
    if line_value.lower() == "false":
        return False
    elif line_value.lower() == "true":
        return True
    elif isinstance(container_type, list):
        return [deserialize_line(v, file_ctx=file_ctx)  for v in line_value.split(', ')]
    elif line_value.startswith((LOOKUP_DIR_PREFIX, LOOKUP_DATA_PREFIX, LOOKUP_CALLER_PREFIX, LOOKUP_FILE_PREFIX)):
        lf = LookupFileReference.from_ref(line_value, app_ctx=file_ctx.app_ctx)
        if not lf.path:
            track_virtual_retry(file_ctx, value=lf, extra_context=ctx)
        return lf.resolve(file_ctx.app_ctx)
    elif line_value.startswith('$'):
        return execute_renderer(file_ctx, render_key="pyformat", input_value=line_value.lstrip('$'), extra_context=ctx)
        # return process_lookups(line_value, file_ctx=file_ctx)
    return line_value

def get_container_type(delim):
    if LST_DLM == delim:
        return list()
    elif DICT_DELIM == delim or DICT_DELIM.strip() == delim:
        return dict()
    else:
        return str()

def track_virtual_ns(key):
    if key:
        VNS.append(str(key).strip())
        return

def untrack_virtual_ns(is_child: bool):
    if not is_child: return
    VNS.pop()

def track_virtual_retry(file: PyonirFile, value: str | LookupFileReference, extra_context: dict = None):
    """Tracks lines to deserialize"""
    file._retry.append((".".join(VNS[1:] or VNS), value, extra_context))

def parse_line(line: str, from_block_str: bool = False, file_ctx: PyonirFile = None) -> tuple:
    """partition key value pairs"""

    try:
        start_fence_block = line.startswith((BLOCK_CODE_FENCE, BLOCK_PREFIX_STR))
        is_end_fence = from_block_str and (start_fence_block or line.strip().endswith((BLOCK_CODE_FENCE, BLOCK_DELIM)))
        if is_end_fence:
            return count_tabs(line), None, None, None, None
        iln_delim = None
        if not from_block_str:
            if line.endswith(DICT_DELIM.strip()): # normalize dict delim
                line = line[:-1] + DICT_DELIM
            iln_delim = [x for x in (
                (line.find(BLOCK_DELIM), BLOCK_DELIM),
                (line.find(STR_DLM), STR_DLM),
                (line.find(LST_DLM), LST_DLM),
                (line.find(DICT_DELIM), DICT_DELIM),
            ) if x[0] != -1]
        key, delim, value = line.partition(iln_delim[0][1]) if iln_delim else (None, None, line)
        line_type = get_container_type(delim) if delim else str()
        is_parent = not value and key is not None
        is_str_block = is_parent and isinstance(line_type, str)
        is_nested = key and "." in key
        if start_fence_block:
            line = line.replace(BLOCK_CODE_FENCE, '').replace(BLOCK_PREFIX_STR, '')
            key = parse_directive(line, file_ctx)
            key = key or 'content'
            value = None
            is_str_block = True
            is_parent = True
        tab_count = count_tabs(line)
        track_virtual_ns(key)
        # track_namespace(key, is_root=(tab_count==0 or is_parent or is_nested))
        if not from_block_str:
            key = key.strip() if key else None
            value = deserialize_line(value, container_type=line_type, file_ctx=file_ctx) if value else None
        elif value:
            value += '\n'
        untrack_virtual_ns(tab_count and file_ctx.is_virtual_route)
        return tab_count, key, line_type, value, (is_str_block, is_parent)
    except Exception as e:
        raise e

def group_tuples_to_objects(items: list[tuple],
                            parent_container: any = None,
                            use_grouped: bool = False,
                            file_ctx: PyonirFile = None,
                            compress_strings: bool = False) -> list[dict]:
    """Groups list of tuples into list of objects or other container types """

    grouped = []
    current = {}
    is_str = isinstance(parent_container, str) and not use_grouped
    is_list = isinstance(parent_container, list) and not use_grouped
    is_dict = isinstance(parent_container, dict) and not use_grouped
    for tab_count, key, data_type, value, is_string_block in items:
        if is_str:
            parent_container += value.strip() if compress_strings else value or ''
            continue
        elif is_list:
            v = deserialize_line(value, file_ctx=file_ctx)
            value = {key: v} if isinstance(data_type, dict) else v
            parent_container.append(value)
            continue
        elif is_dict:
            update_nested(key, data_src=parent_container, data_merge=deserialize_line(value, file_ctx=file_ctx))
            continue
        if value == LST_DICT_DLM:  # separator → start a new object
            if current:
                grouped.append(current)
                current = {}
            continue

        # Normalize value for nested lists (e.g. child elements)
        if isinstance(value, list) and all(isinstance(v, tuple) for v in value):
            value = group_tuples_to_objects(value, parent_container=data_type)

        current[key] = deserialize_line(value, file_ctx=file_ctx)

    # append last object if not empty
    if current:
        grouped.append(current)

    return grouped or parent_container

def _is_comment(line: str) -> bool:
    """Fast comment check using tuple unpacking"""
    return line.startswith((SINGLE_LN_COMMENT, MULTI_LN_COMMENT))

def collect_block_lines(lines: list, curr_tabs: int, is_str_block: tuple[bool, bool] = None, parent_container: Any = None, file_ctx: PyonirFile = None) -> Tuple[list, int]:
    """Collects lines until stop string is found"""
    collected_lines = []
    cursor = 0
    is_list_dict = False
    pis_str_block, pis_parent = is_str_block or (False, False)
    is_virtual = file_ctx and file_ctx.is_virtual_route
    max = len(lines)
    while cursor < max:
        ln = lines[cursor]
        lt, lk, ld, lv, lb = parse_line(ln, from_block_str=pis_str_block, file_ctx=file_ctx)
        if lb is None:
            if BLOCK_CODE_FENCE == ln:
                cursor += 1
            break
        lis_block_str, lis_parent = lb
        is_nested = lt > curr_tabs
        end_data_block = not is_nested and not pis_str_block
        end_nested_str_block = (curr_tabs > 0 and pis_str_block) and not is_nested
        if end_nested_str_block or end_data_block: break

        if not is_list_dict:
            is_list_dict = lv==LST_DICT_DLM and not ld
        if lis_parent:
            lv, _curs = collect_block_lines(lines[cursor+1:], curr_tabs=lt, is_str_block=lb, parent_container=ld, file_ctx=file_ctx)
            cursor = cursor + _curs
        cursor += 1
        collected_lines.append((lt, lk, ld, lv, lb))

    # Finalize block collection
    compress_strings = curr_tabs > 0 and pis_str_block
    collected_lines = group_tuples_to_objects(collected_lines,
                                                  use_grouped=is_list_dict,
                                                  parent_container=parent_container,
                                                  file_ctx=file_ctx,
                                                  compress_strings=compress_strings)
    return collected_lines, cursor

def process_lines(file_lines: list[str], cursor: int = 0, data_container: Dict[str, Any] = None, file_ctx: PyonirFile = None) -> Dict[str, Any]:
    """Process lines iteratively instead of recursively"""

    if data_container is None:
        data_container = {}

    line_count = len(file_lines)
    while cursor < line_count:
        line = file_lines[cursor]

        if not line:
            cursor += 1
            continue

        if _is_comment(line):
            cursor += 1
            continue

        line_tabs, line_key, line_type, line_value, is_str_block = parse_line(line, file_ctx=file_ctx)
        if line_value is None:
            line_value, _cursor = collect_block_lines(
                file_lines[cursor+1:],
                curr_tabs=line_tabs,
                is_str_block=is_str_block,
                parent_container=line_type,
                file_ctx=file_ctx
            )
            cursor = (_cursor + cursor) + 1
        else:
            cursor += 1

        if not line_tabs:
            update_nested(line_key, data_container, data_merge=line_value)
            VNS.clear()

    return data_container

def parse_directive(value: str, file_ctx: PyonirFile):
    key = None
    alias = None
    filters = []

    for token in value.split():
        if token.startswith(DIRECTIVE_PREFIX):
            filters.append(token[1:])
        elif key is None:
            key = token
        elif alias is None:
            alias = token
        else:
            raise ValueError(f"Unexpected token: {token}")

    for f in filters:
        file_ctx.insert_filter(f, alias or key)

    return alias or key

def execute_renderer(file_ctx: PyonirFile, render_key: str, input_value: any, extra_context: dict | None = None):
    app = file_ctx.app
    file_context = file_ctx.__dict__
    if not app.ssg_in_progress and not app.server:
        return input_value
    if isinstance(extra_context, dict):
        file_context.update(extra_context)
    render_function = app.renderers.get(render_key)
    return_value = render_function(input_value, file_context) if callable(render_function) else input_value
    if return_value == input_value and file_ctx.is_virtual_route:
        extra_context["callback"] = render_function
        track_virtual_retry(file_ctx, input_value, extra_context=extra_context)
    return return_value