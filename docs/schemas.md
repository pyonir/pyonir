# PyonirSchema

`PyonirSchema` extends `PyonirDTO` to provide column-aware initialization of structured Python objects. It uses column metadata to resolve input values, evaluate defaults, coerce values, and initialize primary keys.

## Features

- Metadata-driven initialization through `table_columns()`.
- Static and callable default values.
- Default resolution for missing and explicitly `None` values.
- Optional type coercion and type enforcement.
- Private-column exclusion during ordinary initialization.
- Dedicated primary key initialization.

## Initialization

```python
schema = MySchema(**data)
```

`MySchema` represents a concrete subclass of `PyonirSchema` with registered columns. Input values are matched against each column's `column_name`.

### Constructor options

| Parameter | Default | Description |
| --- | --- | --- |
| `_skip_coerce` | `False` | Bypasses `column.coerce_value()` when enabled. |
| `_disable_type_checker` | `False` | Disables type enforcement passed to the column coercion method. |
| `**data` | — | Input values keyed by column name, including an optional primary key. |

```python
schema = MySchema(**data)
schema = MySchema(_skip_coerce=True, **data)
schema = MySchema(_disable_type_checker=True, **data)
```

## Column metadata

The initializer relies on the following column interface:

| Member | Purpose |
| --- | --- |
| `column_name` | Name used to retrieve input and assign the instance attribute. |
| `is_private` | Whether to skip the column during ordinary initialization. |
| `is_empty` | Indicates an absent default, assuming the default metadata follows this convention. |
| `default_fn` | Optional callable that produces a default value. |
| `_default_value` | Stored static default value. |
| `default_value` | Property that resolves the effective default. |
| `coerce_value(value, enforce_type=...)` | Column-specific value conversion and optional type enforcement. |

## Default values

The default-value property encapsulates static and callable default resolution:

```python
@property
def default_value(self):
    if self.is_empty:
        return None
    return self.default_fn() if self.default_fn else self._default_value
```

When a column has a supplied non-`None` value, that value takes precedence. When a value is missing or `None`, the initializer resolves the column default if one exists.

```python
value = data.get(name)

if value is None and not column.is_empty:
    value = column.default_value
elif name not in data:
    continue
```

### Resolution rules

| Input | Default | Resolved value |
| --- | --- | --- |
| Missing | `uuid4` | Newly generated UUID |
| `None` | `uuid4` | Newly generated UUID |
| Existing UUID | `uuid4` | Supplied UUID |
| Missing | `False` | `False` |
| `False` | `True` | `False` |
| `0` | `10` | `0` |
| Empty string | `"untitled"` | Empty string |
| `None` | No default | `None` |
| Missing | No default | No instance assignment |

These are values before coercion. A skipped assignment does not imply that a class-level attribute or descriptor is absent.

### Callable defaults

A callable such as `uuid4` can generate a value at initialization time. For example, given a column whose default factory is `uuid4`, both of these inputs trigger UUID generation:

```python
MySchema()
MySchema(uuid=None)
```

This assumes `uuid` is an ordinary registered column, rather than the special key removed using `PK_ATTR`.

Default factories are evaluated only when required and once per column during each initialization. Factories such as `list` and `dict` can also produce independent mutable values. A static mutable default, by contrast, may be shared unless copied by the column implementation.

### Explicit null values

The current resolution policy treats `None` as a request for the default whenever a default exists. It therefore does not distinguish an intentional null from a missing value for such columns. When no default exists, an explicitly supplied `None` is passed through to coercion (unless coercion is skipped).

## Type coercion

By default, supplied and resolved default values are processed through the column's coercion method before assignment:

```python
value = column.coerce_value(
    value,
    enforce_type=not _disable_type_checker,
)
```

| `_skip_coerce` | `_disable_type_checker` | Behavior |
| --- | --- | --- |
| `False` | `False` | Calls coercion with `enforce_type=True`. |
| `False` | `True` | Calls coercion with `enforce_type=False`. |
| `True` | `False` | Skips coercion entirely. |
| `True` | `True` | Skips coercion entirely. |

Skipping coercion does not disable default resolution. Disabling the type checker does not necessarily disable conversion or other validation performed inside `coerce_value()`.

The exact supported conversions and validation errors depend on the column implementation.

## Private columns

Columns marked private are skipped before input lookup, default resolution, coercion, and assignment:

```python
if column.is_private:
    continue
```

This exclusion applies to constructor processing. It does not establish access control or serialization behavior.

## Primary keys

The primary key is extracted from input using `PK_ATTR`:

```python
pkv = data.pop(PK_ATTR, None)
```

After ordinary columns have been initialized, a non-`None` primary key is assigned through the dedicated setter:

```python
if pkv is not None:
    self.set_primary_key(pkv)
```

This preserves falsy but non-null key values, such as `0`, for the setter to handle. The actual key name, validation, and automatic generation behavior depend on the implementation of `PK_ATTR`, `set_primary_key()`, and registered columns.

## Initialization lifecycle

1. Extract the primary key from the input mapping.
2. Iterate through registered table columns.
3. Skip private columns.
4. Resolve supplied values or defaults.
5. Skip missing columns with no default.
6. Apply coercion and optional type enforcement.
7. Assign resolved values to instance attributes.
8. Set the supplied non-null primary key.

Unrecognized input keys are not assigned by this initializer because it iterates over registered columns rather than input keys. Exceptions from default factories, coercion, attribute assignment, or the primary key setter are not caught here and propagate to the caller.

## Reference implementation

The following incorporates the default-resolution refactor discussed for `PyonirSchema`:

```python
class PyonirSchema(PyonirDTO):
    def __init__(
        self,
        *,
        _skip_coerce: bool = False,
        _disable_type_checker: bool = False,
        **data,
    ):
        pkv = data.pop(PK_ATTR, None)

        for column in self.table_columns():
            if column.is_private:
                continue

            name = column.column_name
            value = data.get(name)

            if value is None and not column.is_empty:
                value = column.default_value
            elif name not in data:
                continue

            if not _skip_coerce:
                value = column.coerce_value(
                    value,
                    enforce_type=not _disable_type_checker,
                )

            setattr(self, name, value)

        if pkv is not None:
            self.set_primary_key(pkv)
```

## Implementation scope

This documentation describes the supplied initializer, default-value property, and proposed default-resolution refactor. It assumes `is_empty` identifies the absence of a default rather than a falsy default. The full source of `PyonirDTO`, column registration, coercion, serialization, database integration, and primary key management was not provided; their broader contracts are not documented here.
