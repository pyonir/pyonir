# Graphiti — Content Object Modeling

Graphiti is a lightweight, GraphQL-inspired object modeling utility for Pyonir. It allows content authors to declaratively define the shape of referenced data directly within Markdown content files.

With Graphiti, you can model nested objects and collections without modifying the original data source or writing Python code.

## Basic Usage

Graphiti uses the `@graphiti` parameter within content data references to define the shape of the resulting objects.

Models can be defined inline or through reusable named configurations.

### Inline Model

Define the desired fields directly within a data reference.

```yaml
title: Latest Articles
articles: $data/path/to/articles?@graphiti=title,url,description
```

Each referenced article will contain only the `title`, `url`, and `description` properties.

Inline models are useful for simple, one-time content projections.

### Named Model

Define a reusable model using the `@graphiti.<model_name>` configuration syntax.

```yaml
@graphiti.article_preview: title,url,description

title: Latest Articles
articles: $data/path/to/articles?@graphiti=article_preview
```

**Important:** Named models must be declared before they are referenced.

A named model can be applied to multiple data references within the same content file.

```yaml
@graphiti.article_preview: title,url,description

title: Latest Articles
articles: $data/path/to/articles?@graphiti=article_preview
featured: $data/path/to/featured?@graphiti=article_preview
```

## Modeling Syntax

### Field Selection

Select specific properties using a comma-separated expression.

```yaml
articles: $data/path/to/articles?@graphiti=title,url
```

Given the following source object:

```json
{
    "title": "Getting Started with Pyonir",
    "url": "/articles/getting-started",
    "description": "Learn the basics of Pyonir.",
    "published": true,
    "category": "Tutorials"
}
```

The resulting object is:

```json
{
    "title": "Getting Started with Pyonir",
    "url": "/articles/getting-started"
}
```

The original source data remains unchanged.

Field selections may also be enclosed in braces.

```yaml
articles: $data/path/to/articles?@graphiti={title,url}
```

### Field Aliases

Rename properties using the `alias:source` syntax.

```yaml
articles: $data/path/to/articles?@graphiti=name:title,link:url
```

Result:

```json
{
    "name": "Getting Started with Pyonir",
    "link": "/articles/getting-started"
}
```

Aliases are useful for adapting content to different templates and components without changing the source data.

### Nested Objects

Use curly braces to define which properties are included within nested objects.

```yaml
articles: $data/path/to/articles?@graphiti=title,url,author{name,avatar}
```

Result:

```json
{
    "title": "Getting Started with Pyonir",
    "url": "/articles/getting-started",
    "author": {
        "name": "Jane Smith",
        "avatar": "/images/authors/jane.jpg"
    }
}
```

Nested expressions can also be declared as named models.

```yaml
@graphiti.article_preview: title,url,author{name,avatar}

articles: $data/path/to/articles?@graphiti=article_preview
```

### Nested Aliases

Aliases can be applied to nested objects and their properties.

```yaml
@graphiti.article_preview: title,url,writer:author{name,photo:avatar}

articles: $data/path/to/articles?@graphiti=article_preview
```

Result:

```json
{
    "title": "Getting Started with Pyonir",
    "url": "/articles/getting-started",
    "writer": {
        "name": "Jane Smith",
        "photo": "/images/authors/jane.jpg"
    }
}
```

### Deeply Nested Objects

Graphiti supports nested selections across multiple levels.

```yaml
@graphiti.article_detail: title,author{name,organization{name,url}}

articles: $data/path/to/articles?@graphiti=article_detail
```

Result:

```json
{
    "title": "Getting Started with Pyonir",
    "author": {
        "name": "Jane Smith",
        "organization": {
            "name": "Example Studio",
            "url": "/organizations/example-studio"
        }
    }
}
```

### Collections

When referenced data contains a collection, Graphiti applies the model to each object in the collection.

```yaml
articles: $data/path/to/articles?@graphiti=title,url
```

Result:

```json
[
    {
        "title": "Getting Started with Pyonir",
        "url": "/articles/getting-started"
    },
    {
        "title": "Understanding Content References",
        "url": "/articles/content-references"
    }
]
```

Nested collections can also be modeled.

```yaml
@graphiti.article_detail: title,url,categories{name,slug}

articles: $data/path/to/articles?@graphiti=article_detail
```

Result:

```json
{
    "title": "Getting Started with Pyonir",
    "url": "/articles/getting-started",
    "categories": [
        {
            "name": "Tutorials",
            "slug": "tutorials"
        },
        {
            "name": "Development",
            "slug": "development"
        }
    ]
}
```

### Scalar Extraction

Prefix a property with a period (`.`) to extract its value instead of returning an object containing that property.

```yaml
article_title: $data/path/to/article?@graphiti=.title
```

Result:

```json
"Getting Started with Pyonir"
```

Without the period, Graphiti produces an object containing the selected property.

```yaml
article: $data/path/to/article?@graphiti=title
```

Result:

```json
{
    "title": "Getting Started with Pyonir"
}
```

### Content Relationships

Graphiti integrates with Pyonir's content reference resolution system.

When a selected property contains a resolvable content reference, Graphiti can resolve the referenced content and apply a nested model.

```yaml
@graphiti.article_preview: title,url,author{name,avatar}

articles: $data/path/to/articles?@graphiti=article_preview
```

This allows content authors to include relevant information from related content without manually duplicating its properties.

## Syntax Reference

| Expression | Description |
|---|---|
| `title` | Select a single property |
| `title,url` | Select multiple properties |
| `{title,url}` | Select properties using enclosing braces |
| `name:title` | Rename a property |
| `.title` | Extract a scalar value |
| `author{name,avatar}` | Model a nested object |
| `writer:author{name}` | Rename a nested object |
| `author{photo:avatar}` | Rename a nested property |
| `author{organization{name}}` | Model deeply nested objects |
| `categories{name,slug}` | Model a nested collection |
| `@graphiti.article_preview` | Declare a named model |
| `?@graphiti=article_preview` | Apply a named model |
| `?@graphiti=title,url` | Apply an inline model |

Each content reference produces a structure appropriate for its intended presentation.

## Best Practices

- Use inline models for simple, one-time field selections.
- Use named models for reusable or complex content structures.
- Declare named models before referencing them.
- Choose descriptive model names such as `article_preview`, `navigation_item`, or `team_member`.
- Select only the properties required by the consuming template.
- Use aliases to normalize properties across different content sources.
- Use nested models to include relevant information from related content.
- Keep model definitions focused on their intended presentation requirements.

## Content Modeling vs. API Querying

Graphiti uses a GraphQL-inspired syntax but is not a GraphQL implementation or an API query language.

Graphiti operates internally within Pyonir's content processing system. Content authors define object structures through Markdown metadata and data references.

The `?@graphiti=` syntax belongs to Pyonir's internal data reference mechanism. It is not an HTTP query parameter and cannot be used by external clients to reshape API responses.
