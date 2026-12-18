
import pytest

from pathlib import Path

from pyonir.templating.jinja.include_once import AssetStorage


@pytest.fixture(scope="module")
def template_env(mock_app):
    return mock_app.template_environment

@pytest.fixture(scope="module", autouse=True)
def suite_teardown(template_env):
    # Setup code (runs once before the first test)
    yield
    # Teardown code (runs once after the last test finishes)
    print("All tests finished. Running cleanup...")
    assets: set[Path] = template_env.files
    for asset in assets:
        asset.unlink()
        asset.parent.rmdir()
    pass

# ------------------------------------------------------------------
# Immediate inclusion
# ------------------------------------------------------------------

def test_include_once_renders_css(template_env):
    result = template_env.render_jinja(
        "{{ include_once('assets/css/button.css') }}"
    )

    assert "<style>" in result
    assert "</style>" in result


def test_include_once_renders_js(template_env):
    result = template_env.render_jinja(
        "{{ include_once('assets/js/app.js') }}"
    )

    assert "<script>" in result
    assert "</script>" in result


def test_include_once_prevents_duplicate_inclusion(template_env):
    template = """
        {{ include_once('assets/css/button.css') }}
        {{ include_once('assets/css/button.css') }}
    """

    result = template_env.render_jinja(template)

    assert result.count("<style>") == 1


# ------------------------------------------------------------------
# In-memory bundles
# ------------------------------------------------------------------

def test_include_once_collects_in_memory_bundle(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='groupA'
        ) }}

        {{ render_includes('groupA') }}
    """

    result = template_env.render_jinja(template)

    assert "<style>" in result
    assert "</style>" in result


def test_include_once_collects_multiple_assets(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='groupA'
        ) }}

        {{ include_once(
            'assets/css/table.css',
            bundle='groupA'
        ) }}

        {{ render_includes('groupA') }}
    """

    result = template_env.render_jinja(template)

    assert "<style>" in result
    assert "</style>" in result

    # Both assets should be present.
    assert ".button" in result
    assert "table" in result


def test_include_once_prevents_duplicate_bundle_assets(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='groupA'
        ) }}

        {{ include_once(
            'assets/css/button.css',
            bundle='groupA'
        ) }}

        {{ render_includes('groupA') }}
    """

    result = template_env.render_jinja(template)

    assert result.count(".button") == 1


def test_include_once_allows_same_asset_in_different_bundles(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='groupA'
        ) }}

        {{ include_once(
            'assets/css/button.css',
            bundle='groupB'
        ) }}

        {{ render_includes('groupA') }}
        {{ render_includes('groupB') }}
    """

    result = template_env.render_jinja(template)

    assert result.count(".button") == 2


def test_render_includes_all_inline_css(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='groupA'
        ) }}

        {{ include_once(
            'assets/css/table.css',
            bundle='groupB'
        ) }}

        {{ render_includes('css') }}
    """

    result = template_env.render_jinja(template)

    assert "<style>" in result
    assert "</style>" in result


def test_render_includes_empty_bundle_returns_empty(template_env):
    result = template_env.render_jinja(
        "{{ render_includes('empty-group') }}"
    )

    assert result == ""


# ------------------------------------------------------------------
# External bundles
# ------------------------------------------------------------------

def test_include_once_generates_external_css_bundle(template_env, mock_app):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='marketing/app-bundle.css'
        ) }}

        {{ render_includes('marketing/app-bundle.css') }}
    """

    result = template_env.render_jinja(template)

    expected_file = (
        Path(mock_app.public_assets_dirpath)
        / "marketing"
        / "app-bundle.css"
    )

    assert expected_file.is_file()
    assert (
        '<link rel="stylesheet" href="'
        f'{mock_app.public_assets_route}/marketing/app-bundle.css">'
    ) in result


def test_include_once_generates_external_js_bundle(template_env, mock_app):
    template = """
        {{ include_once(
            'assets/js/app.js',
            bundle='js/app-bundle.js'
        ) }}

        {{ render_includes('js/app-bundle.js') }}
    """

    result = template_env.render_jinja(template)

    expected_file = (
        Path(mock_app.public_assets_dirpath)
        / "js"
        / "app-bundle.js"
    )

    assert expected_file.is_file()
    assert '<script src="' in result
    assert "/js/app-bundle.js" in result


def test_external_bundle_contains_multiple_assets(template_env, mock_app):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='marketing/app-bundle.css'
        ) }}

        {{ include_once(
            'assets/css/table.css',
            bundle='marketing/app-bundle.css'
        ) }}

        {{ render_includes('marketing/app-bundle.css') }}
    """

    template_env.render_jinja(template)

    output_file = (
        Path(mock_app.public_assets_dirpath)
        / "marketing"
        / "app-bundle.css"
    )

    content = output_file.read_text(encoding="utf-8")

    assert ".button" in content
    assert "table" in content


def test_external_bundle_minifies_content(template_env, mock_app):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='marketing/app-bundle.css',
            minify=True
        ) }}

        {{ render_includes('marketing/app-bundle.css') }}
    """

    template_env.render_jinja(template)

    output_file = (
        Path(mock_app.public_assets_dirpath)
        / "marketing"
        / "app-bundle.css"
    )

    content = output_file.read_text(encoding="utf-8")

    assert "\n" not in content


def test_external_bundle_is_not_rendered_inline(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='marketing/app-bundle.css'
        ) }}

        {{ render_includes('css') }}
    """

    result = template_env.render_jinja(template)

    assert "<style>" not in result


# ------------------------------------------------------------------
# Validation
# ------------------------------------------------------------------

def test_include_once_rejects_unsupported_extension(template_env):
    with pytest.raises(ValueError, match="Unsupported asset extension"):
        template_env.render_jinja(
            "{{ include_once('assets/images/logo.png') }}"
        )


def test_include_once_rejects_mismatched_bundle_extension(template_env):
    with pytest.raises(ValueError, match="extensions differ"):
        template_env.render_jinja(
            """
            {{ include_once(
                'assets/css/button.css',
                bundle='app-bundle.js'
            ) }}
            """
        )


def test_include_once_rejects_mixed_bundle_extensions(template_env):
    with pytest.raises(ValueError, match="cannot contain both"):
        template_env.render_jinja(
            """
            {{ include_once(
                'assets/css/button.css',
                bundle='groupA'
            ) }}

            {{ include_once(
                'assets/js/app.js',
                bundle='groupA'
            ) }}
            """
        )


def test_external_bundle_rejects_path_traversal(template_env):
    with pytest.raises(ValueError, match="Invalid bundle path"):
        template_env.render_jinja(
            """
            {{ include_once(
                'assets/css/button.css',
                bundle='../outside/app.css'
            ) }}
            """
        )


# ------------------------------------------------------------------
# Asset storage and request isolation
# ------------------------------------------------------------------

def test_asset_storage_instances_are_independent():
    first = AssetStorage()
    second = AssetStorage()

    assert first.included_files is not second.included_files
    assert first.buckets is not second.buckets
    assert first.extensions is not second.extensions
    assert first.bundle_minify is not second.bundle_minify
    assert first.context is not second.context


def test_independent_renders_have_independent_asset_storage(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            bundle='groupA'
        ) }}

        {{ render_includes('groupA') }}
    """

    first = template_env.render_jinja(template)
    second = template_env.render_jinja(template)

    assert first.count(".button") == 1
    assert second.count(".button") == 1


# ------------------------------------------------------------------
# Environment initialization
# ------------------------------------------------------------------

def test_template_environment_initializes(mock_app):
    env = mock_app.template_environment

    assert env._app is mock_app
    assert callable(env.globals["include_once"])
    assert callable(env.globals["render_includes"])


def test_template_environment_has_loader(mock_app):
    env = mock_app.template_environment

    assert env.loader is not None
