
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import csscompressor
from jinja2 import pass_context
from markupsafe import Markup
from rjsmin import jsmin


@dataclass
class AssetStorage:
    included_files: set[str] = field(default_factory=set)
    buckets: dict[str, list[str]] = field(default_factory=dict)
    context: dict = field(default_factory=dict)


class IncludeOnce:

    @staticmethod
    def _get_extension(filename: str) -> str:
        return PurePosixPath(filename).suffix.lower().lstrip(".")

    @staticmethod
    def _minify_content(content: str, ext: str) -> str:
        if ext == "css":
            return csscompressor.compress(content)

        if ext == "js":
            return jsmin(content)

        return content

    @pass_context
    def include_once(
        self,
        context,
        template_name: str,
        compile: bool = False,
    ) -> Markup:

        storage = context.get("_asset_storage")

        if storage is None:
            raise RuntimeError(
                "include_once must be called through "
                "PyonirTemplateEnvironment.render()"
            )

        if template_name in storage.included_files:
            return Markup("")

        # Register before rendering to prevent recursion.
        storage.included_files.add(template_name)

        try:
            template = self.get_template(template_name)

            # Preserve the original render context.
            render_context = dict(storage.context)

            # Always preserve the active asset storage.
            render_context["_asset_storage"] = storage

            raw_content = template.render(**render_context)

            ext = self._get_extension(template_name)

            if compile:
                storage.buckets.setdefault(ext, []).append(raw_content)
                return Markup("")

            return Markup(self._minify_content(raw_content, ext))

        except Exception:
            storage.included_files.discard(template_name)
            raise

    @pass_context
    def render_compressed(self, context, ext: str) -> Markup:

        storage = context.get("_asset_storage")

        if storage is None:
            raise RuntimeError(
                "render_compressed must be called through "
                "PyonirTemplateEnvironment.render()"
            )

        ext = ext.lower().lstrip(".")
        bucket = storage.buckets.get(ext, [])

        if not bucket:
            return Markup("")

        content = self._minify_content("\n".join(bucket), ext)

        if ext == "css":
            return Markup(f"<style>{content}</style>")

        if ext == "js":
            return Markup(f"<script>{content}</script>")

        return Markup(content)
