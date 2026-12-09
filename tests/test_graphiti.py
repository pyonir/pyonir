import pytest

from pyonir.core.graphiti import Graphiti


@pytest.fixture
def data():
    return {
        "title": "Investment Calculator",
        "url": "/demos/calculator",
        "published": False,
        "views": 0,
        "author": {
            "name": "John",
            "email": "john@example.com",
        },
        "items": [
            {"title": "Home", "url": "/"},
            {"title": "About", "url": "/about"},
        ],
    }


def test_graphiti(data, mock_app):
    obj = Graphiti(
        "title,url",
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert obj.title == data["title"]
    assert obj.url == data["url"]
    assert not hasattr(obj, "author")


def test_graphiti_alias(data, mock_app):
    obj = Graphiti(
        "name:title,link:url",
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert obj.name == data["title"]
    assert obj.link == data["url"]


def test_graphiti_scalar(data, mock_app):
    obj = Graphiti(
        ".title",
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert obj.value() == data["title"]
    assert obj.to_dict() == data["title"]


def test_graphiti_nested(data, mock_app):
    obj = Graphiti(
        "title,author{name,email}",
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert isinstance(obj.author, Graphiti)
    assert obj.author.name == data["author"]["name"]
    assert obj.author.email == data["author"]["email"]


def test_graphiti_nested_list(data, mock_app):
    obj = Graphiti(
        "items{title,url}",
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert len(obj.items) == 2
    assert isinstance(obj.items[0], Graphiti)
    assert obj.items[0].title == "Home"
    assert obj.items[1].url == "/about"


def test_graphiti_create(data, mock_app):
    model = Graphiti("title,url", app_ctx=mock_app.app_ctx)
    objects = model.create(data["items"])

    assert len(objects) == 2
    assert objects[0].title == "Home"
    assert objects[1].title == "About"


def test_graphiti_to_dict(data, mock_app):
    obj = Graphiti(
        "title,url",
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert obj.to_dict() == {
        "title": data["title"],
        "url": data["url"],
    }


def test_graphiti_falsy_values(data, mock_app):
    obj = Graphiti(
        "published,views",
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert obj.published is False
    assert obj.views == 0


@pytest.mark.parametrize("query", ["title,url", "{title,url}"])
def test_graphiti_query_format(query, data, mock_app):
    obj = Graphiti(
        query,
        from_data=data,
        app_ctx=mock_app.app_ctx,
    )

    assert obj.title == data["title"]
    assert obj.url == data["url"]