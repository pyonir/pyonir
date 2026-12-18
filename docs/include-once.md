# Include assets once

Pyonir's `include_once` feature lets template authors include CSS and
JavaScript assets without accidentally including the same asset multiple
times. It also supports grouping assets together, either for inline
output or for generating external files.

The feature is available in Pyonir's Jinja templates.

## 1. Include an asset immediately

Use `include_once()` to render a CSS or JavaScript file directly where
the function is called:

``` jinja2
{{ include_once('assets/css/datatables.css') }}
{{ include_once('assets/js/datatables.js') }}
```

CSS assets are rendered inside a `<style>` element. JavaScript assets
are rendered inside a `<script>` element.

If the same asset is included more than once during a template render,
it is only rendered once:

``` jinja2
{{ include_once('assets/css/datatables.css') }}
{{ include_once('assets/css/datatables.css') }}
```

The second call produces no output.

## 2. Group assets for inline output

Pass a `bundle` name without a `.css` or `.js` extension to collect
assets into an in-memory group:

``` jinja2
{{ include_once('assets/css/datatables.css', bundle='vendor') }}
{{ include_once('assets/css/theme.css', bundle='vendor') }}
{{ include_once('assets/css/app.css', bundle='vendor') }}

{{ render_includes('vendor') }}
```

`render_includes()` outputs the collected assets together inside a
single `<style>` element.

JavaScript assets can be grouped in the same way:

``` jinja2
{{ include_once('assets/js/vendor.js', bundle='scripts') }}
{{ include_once('assets/js/app.js', bundle='scripts') }}

{{ render_includes('scripts') }}
```

A group can contain CSS or JavaScript assets, but not both. Use separate
groups for each asset type.

## 3. Generate external CSS or JavaScript files

To generate a physical bundle file, give `bundle` a filename ending in
`.css` or `.js`:

``` jinja2
{{ include_once(
    'assets/css/datatables.css',
    bundle='marketing/app-bundle.css'
) }}

{{ include_once(
    'assets/css/theme.css',
    bundle='marketing/app-bundle.css'
) }}

{{ render_includes('marketing/app-bundle.css') }}
```

When `render_includes()` is called, Pyonir combines the collected assets
and writes the result to the configured public assets directory.

The generated file is referenced by a `<link>` element. For a JavaScript
bundle, Pyonir generates a `<script src="...">` element instead.

For example, with this application configuration:

-   `public_assets_dirpath`: `/project/frontend/public`
-   `public_assets_route`: `/public`

The bundle `marketing/app-bundle.css` is written to:

``` text
/project/frontend/public/marketing/app-bundle.css
```

The generated HTML references:

``` html
<link rel="stylesheet" href="/public/marketing/app-bundle.css">
```

Nested directories in bundle paths are supported.

**Important:** Calling `include_once()` only registers the asset. The
file is generated when the matching `render_includes()` call is
executed.

## 4. Minify bundled output

Pass `minify=True` to minify the combined output:

``` jinja2
{{ include_once(
    'assets/css/datatables.css',
    bundle='app.min.css',
    minify=True
) }}

{{ include_once(
    'assets/css/theme.css',
    bundle='app.min.css',
    minify=True
) }}

{{ render_includes('app.min.css') }}
```

You can also request minification when rendering:

``` jinja2
{{ render_includes('vendor', minify=True) }}
```

This minifies the combined output. For generated file bundles,
minification can be configured when registering the assets or requested
when rendering the bundle.

## 5. Render all inline groups of an asset type

Use the special names `css` and `js` to render all collected in-memory
groups of the corresponding type:

``` jinja2
<head>
    {{ render_includes('css') }}
</head>

<body>
    {{ render_includes('js') }}
</body>
```

This is useful when templates register assets in different places but
you want to output them together in a common layout.

Only in-memory groups are included. Generated file bundles are not
included in these aggregate outputs.

## 6. API reference

### `include_once(template_name, bundle=None, minify=False)`

  Argument          Description
  ----------------- -----------------------------------------------
  `template_name`   Path to the CSS or JavaScript asset template.
  `bundle`          Optional group name or generated file path.
  `minify`          Whether to minify the combined bundle output.

Behavior depends on the `bundle` value:

  Usage                Behavior
  -------------------- -----------------------------------------------
  No `bundle`          Render the asset immediately inline.
  `bundle='vendor'`    Add the asset to an in-memory group.
  `bundle='app.css'`   Add the asset to a generated CSS file.
  `bundle='app.js'`    Add the asset to a generated JavaScript file.

### `render_includes(name, minify=False)`

  -----------------------------------------------------------------------
  Argument                            Description
  ----------------------------------- -----------------------------------
  `name`                              In-memory group name, generated
                                      file path, or special name `css` /
                                      `js`.

  `minify`                            Whether to minify the rendered
                                      output.
  -----------------------------------------------------------------------

Behavior:

  -----------------------------------------------------------------------
  Usage                               Behavior
  ----------------------------------- -----------------------------------
  `render_includes('vendor')`         Render an in-memory group inline.

  `render_includes('app.css')`        Generate the CSS file and return
                                      its `<link>` tag.

  `render_includes('app.js')`         Generate the JavaScript file and
                                      return its `<script>` tag.

  `render_includes('css')`            Render all in-memory CSS groups.

  `render_includes('js')`             Render all in-memory JavaScript
                                      groups.
  -----------------------------------------------------------------------

## 7. Notes and recommendations

-   **Use immediate inclusion** for small assets that should be rendered
    at the point of use.
-   **Use in-memory groups** when you want to collect assets from
    multiple templates and output them together.
-   **Use generated file bundles** when you want the browser to load a
    combined external file.
-   **Use separate CSS and JavaScript bundles.** A group cannot mix
    asset types.
-   **Use relative bundle paths.** Absolute paths and paths containing
    directory traversal (`..`) are not valid.
-   **Keep bundle extensions consistent.** A `.css` bundle accepts CSS
    assets; a `.js` bundle accepts JavaScript assets.
-   **Duplicate inclusion is suppressed per render and per bundle.** The
    same asset can still be included in different bundles.
-   **Asset storage is scoped to an individual template render.**
    Registrations from one render do not leak into another.
-   **Generated files are written under the application's configured
    public assets directory.** Authors only need to specify the relative
    bundle path.
