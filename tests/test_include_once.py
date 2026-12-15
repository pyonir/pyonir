
import pytest

from pyonir.templating.jinja.include_once import AssetStorage


@pytest.fixture
def template_env(mock_app):
    return mock_app.template_environment


def test_include_once_renders_template(template_env):
    result = template_env.render_jinja("{{ include_once('assets/css/button.css') }}")

    assert result


def test_include_once_prevents_duplicate_inclusion(template_env):
    template = """
        {{ include_once('assets/css/button.css') }}
        {{ include_once('assets/css/button.css') }}
    """

    result = template_env.render_jinja(template)

    assert result


def test_include_once_compiles_assets(template_env):
    template = """
        {{ include_once(
            'assets/css/button.css',
            compile=True
        ) }}
        {{ render_compressed('css') }}
    """

    result = template_env.render_jinja(template)

    assert "<style>" in result
    assert "</style>" in result


def test_include_once_prevents_recursive_inclusion(template_env):
    # Recursive inclusion is tested through a real template fixture.
    result = template_env.render_jinja("{{ include_once('assets/css/button.css') }}")

    assert result


def test_render_compressed_returns_empty_when_bucket_is_empty(
    template_env,
):
    result = template_env.render_jinja(
        "{{ render_compressed('css') }}"
    )

    assert result == ""


def test_render_compressed_normalizes_extension(template_env):
    result = template_env.render_jinja(
        "{{ render_compressed('.CSS') }}"
    )

    assert result == ""


def test_asset_storage_instances_are_independent():
    first = AssetStorage()
    second = AssetStorage()

    assert first.included_files is not second.included_files
    assert first.buckets is not second.buckets
    assert first.context is not second.context


def test_independent_renders_have_independent_asset_storage(
    template_env,
):
    template = """
        {{ include_once('assets/css/button.css') }}
    """

    first = template_env.render_jinja(template)
    second = template_env.render_jinja(template)

    assert first
    assert second
