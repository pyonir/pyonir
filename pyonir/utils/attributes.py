from typing import Dict, Any


def set_attr(target: any, path: str, value: any):
    """Sets value in nested object using dot-separated path."""

    keys = path.split('.') if isinstance(path, str) else path
    curr_value = get_attr(target, path)
    last = keys.pop()
    _t = None
    is_dict = isinstance(target, dict)
    is_frozen = get_attr(target,'__frozen__')

    for key in keys:
        _t = get_attr(target, key) if not _t else _t
        if not _t:
            if is_dict:
                target[key] = {}
            else:
                setattr(target, key, dict() if is_dict else type(key, (object,), {}))
            _t = get_attr(target, key)
            continue

    if curr_value and is_frozen:
        raise ValueError(f"Can not update value on immutable object")
    if is_dict:
        (_t if _t is not None else target)[last] = value
    else:
        setattr(_t or target, last, value)

def get_attr(row_obj, attr_path=None, default=None, rtn_none=True):
    """
    Resolves nested attribute or dictionary key paths.

    :param row_obj: deserialized object
    :param attr_path: dot-separated string or list for nested access
    :param default: fallback value if the target is None or missing
    :param rtn_none: if True, returns `None` on missing keys/attrs instead of the original object
    """
    if attr_path == None: return row_obj
    attr_path = attr_path if isinstance(attr_path, list) else attr_path.split('.')
    targetObj = None
    for key in attr_path:
        try:
            if targetObj:
                targetObj = targetObj[key]
            else:
                targetObj = row_obj.get(key)
            pass
        except (KeyError, AttributeError, TypeError) as e:
            if targetObj:
                targetObj = getattr(targetObj, key, None)
            else:
                targetObj = getattr(row_obj, key, None)
            pass
    if targetObj is None and rtn_none:
        return default if default is not None else None

    return targetObj

def merge_dict(derived: Dict, src: Dict) -> None:
    """
    Merge keys from `derived` into `src` without overwriting existing values.
    - If a key from `derived` is missing in `src`, add it.
    - If the key is FILTER_KEY, merge lists/dicts from both sides.
    - If both values are same type and key exists in `src`, perform nested merge via update_nested.
    Returns the mutated `src` dict.
    """
    from pyonir.core.parser import update_nested, FILTER_KEY

    for key, value in derived.items():
        if key not in src:
            src[key] = value
            continue

        # Both have the key; handle FILTER_KEY merging specially
        src_value = src.get(key)
        if key == FILTER_KEY:
            if isinstance(src_value, list) and isinstance(value, list):
                src_value.extend(value)
                src[key] = src_value
            elif isinstance(src_value, dict) and isinstance(value, dict):
                src_value.update(value)
                src[key] = src_value
            # if types mismatch or not list/dict, keep existing src value
            continue

        # If both values are same type, perform nested merge
        if isinstance(src_value, (dict, list)) and isinstance(src_value, type(value)):
            update_nested([], src_value, data_merge=value)
        # If types mismatch, keep existing src value

def expand_dotted_keys(flat_data: dict, return_as_dict: bool = False):
    """
    Convert a dict with dotted keys into a nested structure.

    Args:
        flat_data (dict): Input dictionary with dotted keys.
        return_as_dict (bool): If True, return a nested dict.
                               If False, return nested dynamic objects.
    """

    def make_object(name="Generic"):
        return type(name, (object,), {"__name__": "generic"})()

    root = {} if return_as_dict else make_object("Root")

    for dotted_key, value in flat_data.items():
        parts = dotted_key.split(".")
        current = root
        value = sanitize(value)

        for i, part in enumerate(parts):
            # Last part -> assign value
            if i == len(parts) - 1:
                if return_as_dict:
                    current[part] = value
                else:
                    setattr(current, part, value)
            else:
                if return_as_dict:
                    if part not in current:
                        current[part] = {}
                    current = current[part]
                else:
                    if not hasattr(current, part):
                        setattr(current, part, make_object(part.capitalize()))
                    current = getattr(current, part)

    return root

def sanitize(value: Any) -> Any:
    """
    Recursively sanitize incoming request data.
    """
    import unicodedata, re

    if value is None:
        return None

    if isinstance(value, str):
        value = unicodedata.normalize("NFKC", value)
        value = value.replace("\x00", "")
        value = re.sub(
            r"[\x01-\x08\x0B\x0C\x0E-\x1F\x7F]",
            "",
            value
        )
        return value.strip()

    if isinstance(value, dict):
        return {
            sanitize(key): sanitize(val)
            for key, val in value.items()
        }

    if isinstance(value, list):
        return [sanitize(item) for item in value]

    if isinstance(value, tuple):
        return tuple(sanitize(item) for item in value)

    return value