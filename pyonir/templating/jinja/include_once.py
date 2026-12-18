
import hashlib
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from threading import RLock
from urllib.parse import quote

import csscompressor
from jinja2 import pass_context
from markupsafe import Markup, escape
from rjsmin import jsmin


@dataclass
class AssetStorage:
    included_files: set[tuple[str, str]] = field(default_factory=set)
    buckets: dict[str, list[str]] = field(default_factory=dict)
    extensions: dict[str, str] = field(default_factory=dict)
    bundle_minify: dict[str, bool] = field(default_factory=dict)
    context: dict = field(default_factory=dict)


class IncludeOnce:

    def __init__(
        self,
        *,
        cache_assets: bool = True,
        output_dir: str | Path,
        public_url: str,
    ):
        self.cache_assets = cache_assets
        self.output_dir = Path(output_dir).resolve()
        self.public_url = "/" + public_url.strip("/")

        self._bundle_cache: dict[str, str] = {}
        self._asset_lock = RLock()
        self.files = set()

    @staticmethod
    def _get_extension(filename: str) -> str:
        return PurePosixPath(filename).suffix.lower().lstrip(".")

    @staticmethod
    def _is_file_bundle(bundle: str) -> bool:
        return PurePosixPath(bundle).suffix.lower() in (".css", ".js")

    @staticmethod
    def _minify_content(content: str, ext: str) -> str:
        if ext == "css":
            return csscompressor.compress(content)

        if ext == "js":
            return jsmin(content)

        return content

    @staticmethod
    def _wrap_content(content: str, ext: str) -> Markup:
        if ext == "css":
            return Markup(f"<style>{content}</style>")

        if ext == "js":
            return Markup(f"<script>{content}</script>")

        return Markup(content)

    @staticmethod
    def _get_storage(context) -> AssetStorage:
        storage = context.get("_asset_storage")

        if storage is None:
            raise RuntimeError(
                "Asset functions must be called through "
                "PyonirTemplateEnvironment.render_jinja()."
            )

        return storage

    def _render_asset(
        self,
        storage: AssetStorage,
        template_name: str,
    ) -> str:
        template = self.get_template(template_name)

        render_context = dict(storage.context)
        render_context["_asset_storage"] = storage

        return template.render(**render_context)

    def _resolve_bundle_path(self, bundle: str) -> Path:
        if "\\" in bundle:
            raise ValueError("Bundle paths must use forward slashes.")

        relative_path = PurePosixPath(bundle)

        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError(f"Invalid bundle path: {bundle}")

        if not self._is_file_bundle(bundle):
            raise ValueError(
                f"Generated bundle must end in .css or .js: {bundle}"
            )

        output_path = (
            self.output_dir.joinpath(*relative_path.parts)
        ).resolve()

        if not output_path.is_relative_to(self.output_dir):
            raise ValueError(f"Invalid bundle path: {bundle}")

        return output_path

    def _write_bundle(self, path: Path, content: str) -> None:
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()

        with self._asset_lock:
            # Avoid rewriting unchanged files, including after restarts.
            if self.cache_assets:
                if self._bundle_cache.get(str(path)) == digest:
                    return

                if path.is_file():
                    existing = hashlib.sha256(
                        path.read_bytes()
                    ).hexdigest()

                    if existing == digest:
                        self._bundle_cache[str(path)] = digest
                        return

            path.parent.mkdir(parents=True, exist_ok=True)

            temp_path = None

            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=path.parent,
                    delete=False,
                ) as temp_file:
                    temp_file.write(content)
                    temp_path = Path(temp_file.name)

                os.replace(temp_path, path)

            finally:
                if temp_path is not None and temp_path.exists():
                    temp_path.unlink()

            self._bundle_cache[str(path)] = digest

    def _bundle_url(self, bundle: str) -> str:
        relative_url = quote(bundle, safe="/-._~")
        return f"{self.public_url}/{relative_url.lstrip('/')}"

    @pass_context
    def include_once(
        self,
        context,
        template_name: str,
        *,
        bundle: str | None = None,
        minify: bool = False,
    ) -> Markup:
        if bundle and bundle.startswith('.'):
            raise ValueError(
                f"Invalid bundle path: {bundle}"
            )
        storage = self._get_storage(context)

        ext = self._get_extension(template_name)

        if ext not in ("css", "js"):
            raise ValueError(
                f"Unsupported asset extension: {ext}"
            )

        if bundle is not None:
            # Validate generated bundle paths and extensions.
            if self._is_file_bundle(bundle):
                bundle_ext = self._get_extension(bundle)

                if bundle_ext != ext:
                    raise ValueError(
                        f"Asset '{template_name}' cannot be added to "
                        f"'{bundle}' because their extensions differ."
                    )

            existing_ext = storage.extensions.get(bundle)

            if existing_ext is not None and existing_ext != ext:
                raise ValueError(
                    f"Bundle '{bundle}' cannot contain both "
                    f"'{existing_ext}' and '{ext}' assets."
                )

        key = (bundle or "__inline__", template_name)

        if key in storage.included_files:
            return Markup("")

        # Mark before rendering to prevent recursive inclusion.
        storage.included_files.add(key)

        try:
            content = self._render_asset(storage, template_name)

            # Immediate inline inclusion.
            if bundle is None:
                if minify:
                    content = self._minify_content(content, ext)

                return self._wrap_content(content, ext)

            # Bundle inclusion.
            storage.extensions[bundle] = ext
            storage.buckets.setdefault(bundle, []).append(content)

            if minify:
                storage.bundle_minify[bundle] = True

            return Markup("")

        except Exception:
            storage.included_files.discard(key)
            raise

    @pass_context
    def render_includes(
        self,
        context,
        name: str,
        *,
        minify: bool = False,
    ) -> Markup:

        storage = self._get_storage(context)

        # Render all in-memory CSS or JS groups.
        ext = name.lower().lstrip(".")

        if ext in ("css", "js"):
            contents = [
                content
                for bundle, bucket in storage.buckets.items()
                if not self._is_file_bundle(bundle)
                and storage.extensions[bundle] == ext
                for content in bucket
            ]

            if not contents:
                return Markup("")

            content = "\n".join(contents)

            if minify:
                content = self._minify_content(content, ext)

            return self._wrap_content(content, ext)

        contents = storage.buckets.get(name)

        if not contents:
            return Markup("")

        ext = storage.extensions[name]
        content = "\n".join(contents)

        if minify or storage.bundle_minify.get(name, False):
            content = self._minify_content(content, ext)

        # Generate an external bundle file.
        if self._is_file_bundle(name):
            output_path = self._resolve_bundle_path(name)
            self.files.add(output_path)
            self._write_bundle(output_path, content)

            url = escape(self._bundle_url(name))

            if ext == "css":
                return Markup(
                    f'<link rel="stylesheet" href="{url}">'
                )

            return Markup(
                f'<script src="{url}"></script>'
            )

        # Render an in-memory group inline.
        return self._wrap_content(content, ext)
