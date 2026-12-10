from __future__ import annotations

from collections.abc import Callable, Generator
from typing import Any

from pyonir.core.graphiti import Graphiti


# from ..core.parser import PyonirFile


class DynamicDictObject:
    """Base object that converts dictionary keys into accessible attributes."""

    def __init__(self, data: dict[str, Any], deep: bool = True):
        self._deep = deep
        self.update(data)

    def update(self, data: dict[str, Any]) -> DynamicDictObject:
        """Update existing attributes or add new ones from a dictionary."""
        for key, value in data.items():
            if isinstance(value, dict):
                # Reuse current attribute if it's already an instance, otherwise create a new one
                existing = getattr(self, key, None)
                if isinstance(existing, DynamicDictObject):
                    existing.update(value)
                else:
                    setattr(self, key, dict_to_class(value))
            else:
                setattr(self, key, value)
        return self

    def __getattr__(self, name: str) -> None:
        """Fallback for missing attributes to prevent AttributeError."""
        return

    def to_dict(self, **kwargs):
        return {k: v for k, v in self.__dict__.items() if not k.startswith('_')}

    def __repr__(self) -> str:
        attrs = ", ".join(f"{k}={v!r}" for k, v in self.__dict__.items() if not k.startswith("_"))
        return f"{self.__class__.__name__}({attrs})"

def dict_to_class(data: dict[str, Any], callable_type: Callable = None) -> DynamicDictObject:
    """Converts a dictionary into a dynamic class instance with attribute access."""
    cls_types = (DynamicDictObject, callable_type,) if callable(callable_type) else (DynamicDictObject,)
    cls = type('DynamicDictObject', cls_types, {})
    return cls(data)

def json_serial(obj, with_props: list[str] = None):
    """JSON serializer for nested objects not serializable by default jsonify"""
    from dataclasses import asdict, is_dataclass
    from datetime import datetime
    if isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, Generator):
        return list(obj)
    elif hasattr(obj, 'to_dict'):
        return obj.to_dict(with_props=with_props)
    elif is_dataclass(obj):
        return asdict(obj)

def to_json(data: dict) -> str:
    import json
    return json.dumps(data, default=json_serial)

def to_dict(ins_obj, **kwargs) -> dict:
    """Dictionary representing the instance"""
    from datetime import datetime
    from enum import Enum

    from ..core.parser import PyonirFile
    from ..schemas import PyonirDTO
    from ..utils import get_attr
    kwargs['exclude'] = [*(kwargs.get('exclude') or []), 'file_path', 'file_dirpath',]
    obfuscate: bool = kwargs.get('obfuscate', True)
    include: list = kwargs.get('include', [])
    exclude: list = kwargs.get('exclude')
    private_keys = get_attr(ins_obj, '_private_keys') or []
    is_property = lambda attr: isinstance(get_attr(ins_obj.__class__, attr, None), property)
    obfuscated = lambda attr: obfuscate and attr in private_keys
    is_ignored = lambda attr: attr in exclude or attr.startswith("_") or is_property(attr) or callable(get_attr(ins_obj, attr)) or obfuscated(attr)
    res = {}

    def process_value(key, value):
        if hasattr(value, 'to_dict'):
            return value.to_dict(**kwargs)
        if isinstance(value, (property,)):
            return get_attr(ins_obj, key)
        if isinstance(value, (tuple, list, set)):
            return [process_value(key, v) for v in value]
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Enum):
            return value.value
        return value

    if isinstance(ins_obj, PyonirFile):
        _columns = ins_obj.data.keys()
        res = {key: process_value(key, get_attr(ins_obj.data, key)) for key in _columns if not is_ignored(key) and not obfuscated(key)}
    elif isinstance(ins_obj, Graphiti):
        return ins_obj.data
    elif isinstance(ins_obj, PyonirDTO):
        _columns = ins_obj.fields()
        res = {uwt.column_name: process_value(uwt.base, get_attr(ins_obj, uwt.column_name)) for uwt in _columns if not is_ignored(uwt.column_name) and not obfuscated(uwt)}
    # save primary key value under a special key for lookup when reconstructing from file
    if include:
        for prop in include:
            if not hasattr(ins_obj, prop): continue
            if not obfuscated(prop):
                res[prop] = process_value(prop, getattr(ins_obj, prop))

    return res