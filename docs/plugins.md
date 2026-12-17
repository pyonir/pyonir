# Pyonir Plugin Development

Welcome to Pyonir plugin development.

Pyonir plugins extend application functionality through a modular architecture. 
Plugins can provide APIs, pages, content resources, and other application capabilities while allowing authors to customize how those features integrate into their applications.

This guide covers plugin structure, content directories, scopes, endpoints, and request resolution.

## 1. Plugin Structure

A Pyonir plugin is built around the `PyonirPlugin` base class.

Plugins can optionally provide their own content, including pages and APIs, which are made available to the application through request resolution.

A typical plugin installation looks like:

```text
plugins/
└── my_plugin/
    └── contents/
        ├── pages/
        ├── api/
        └── configs/
```

The plugin's `contents/` directory contains its installed resources and default implementations.

Plugins do not need to provide every content directory. Include only the resources your plugin requires.

## 2. Plugin Identity and Scope

Every plugin has a name and can optionally declare a content scope.

A scope establishes a dedicated namespace within the author's application content directory.

For example:

```python
self.name = "my_plugin"
self.scope = f"@{self.name}"
```

This creates the following author-facing directory structure:

```text
contents/
└── @my_plugin/
    ├── pages/
    ├── api/
    └── configs/
```

### Scoped plugins

When a plugin declares a scope, its author-facing content directories resolve within that namespace.

This keeps plugin-specific customizations organized and prevents content from different plugins from overlapping.

### Unscoped plugins

When `scope` is `None`, the plugin uses the application's default content directories.

```text
contents/
├── pages/
├── api/
└── configs/
```

Use a scope when your plugin provides content that authors may want to customize independently.

## 3. Endpoints

Plugins can optionally declare an endpoint to establish ownership of a URL namespace.

For example:

```python
self.endpoint = "/shop"
```

An endpoint allows the plugin to participate in request resolution for its designated URL namespace.

A plugin without an endpoint does not establish its own public URL namespace. Authors retain control over where and how its functionality is exposed through their application pages and routes.

Endpoints and scopes serve different purposes:

| Property | Purpose |
|---|---|
| `scope` | Determines where author-customized plugin content lives. |
| `endpoint` | Determines the URL namespace owned by the plugin. |

These properties are independent. A plugin can use a scope without declaring an endpoint.

## 4. Providing Default Pages and APIs

Plugins that ship default pages or APIs can expose their installed content through `request_paths`.

The base implementation provides author-facing content directories:

```python
@property
def request_paths(self):
    return self.endpoint, (
        self.pages_dirpath,
        self.api_dirpath,
    )
```

If your plugin includes installed pages or APIs, extend `request_paths` to include those directories:

```python
@property
def request_paths(self):
    return self.endpoint, (
        self.pages_dirpath,
        self.api_dirpath,
        self.plugin_pages_dirpath,
        self.plugin_api_dirpath,
    )
```

This is an explicit choice made by the plugin author. Plugins that do not ship default pages or APIs do not need to include the additional directories.

## 5. Request Resolution and Precedence

Pyonir resolves resources by iterating through the directories declared in `request_paths`.

The first matching resource is returned.

For this reason, directory ordering is important.

The recommended precedence is:

1. Author-scoped pages.
2. Author-scoped APIs.
3. Plugin-installed pages.
4. Plugin-installed APIs.

This allows authors to override plugin-provided implementations without modifying installed plugin files.

For example:

```text
contents/
└── @my_plugin/
    └── pages/
        └── index.md

plugins/
└── my_plugin/
    └── contents/
        └── pages/
            ├── index.md
            └── product.md
```

In this example:

- The author's `index.md` takes precedence.
- The plugin's `product.md` remains available as the default implementation.

Authors only need to create files they intend to customize.

## 6. Virtual Routes

Plugins that provide endpoint-based functionality can include virtual route definitions in their installed pages directory.

```text
plugins/
└── my_plugin/
    └── contents/
        └── pages/
            └── .virtual_routes.md
```

Authors can provide their own virtual route definitions within their scoped content directory:

```text
contents/
└── @my_plugin/
    └── pages/
        └── .virtual_routes.md
```

Virtual routes allow plugins to expose dynamic resources without requiring authors to create individual physical pages for every URL.

When providing virtual routes, consider that authors may need to customize individual route definitions. Route merging and precedence should follow Pyonir's routing behavior.

## 7. Plugin Content Ownership

Pyonir maintains a distinction between installed plugin content and author-owned content.

| Content | Ownership |
|---|---|
| Plugin-installed pages | Plugin |
| Plugin-installed APIs | Plugin |
| Plugin default resources | Plugin |
| Scoped author pages | Author |
| Scoped author APIs | Author |
| Author virtual routes | Author |

Plugins should never require authors to modify installed plugin files.

Likewise, plugins should not overwrite author-owned content during installation or updates.

This separation allows plugins to be updated and removed independently of author customizations.

## 8. Recommended Practices

- Use a unique plugin name.
- Use a scope when providing plugin-specific author customizations.
- Declare an endpoint only when your plugin needs to own a URL namespace.
- Keep installed defaults within the plugin's own `contents/` directory.
- Explicitly include plugin content directories in `request_paths` when providing default pages or APIs.
- Always place author-facing directories before plugin-installed directories in `request_paths`.
- Avoid modifying author-owned files during installation and updates.
- Keep plugin functionality independent of any particular page layout whenever possible.

---

## Summary

Pyonir provides plugin authors with a flexible content and routing architecture.

**Plugins own their functionality and installed defaults. Authors own their customizations and application presentation.**

Scopes organize author-facing plugin content, endpoints establish URL ownership, and ordered request paths allow plugin defaults to serve as fallbacks when authors have not provided their own implementations.