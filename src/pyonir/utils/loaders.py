from __future__ import annotations
import os
from typing import Callable, Any


def import_module(pkg_path: str, callable_name: str, from_spec: bool = False) -> Callable:
    """Imports a module and returns the callable by name"""
    from ..utils import get_attr
    import importlib
    if from_spec:
        spec = importlib.util.spec_from_file_location(callable_name, pkg_path)
        mod_pkg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod_pkg)
        return get_attr(mod_pkg, callable_name, None)
    mod_pkg = importlib.import_module(pkg_path)
    importlib.reload(mod_pkg)
    mod = get_attr(mod_pkg, callable_name, None)
    return mod

def import_package_modules(pkg_dirpath, as_list: bool = False, only_packages:bool = False)-> dict[Any, Any] | list[Any]:
    loaded_funcs = {} if not as_list else []
    if not os.path.exists(pkg_dirpath): return loaded_funcs
    for mod_file in os.listdir(pkg_dirpath):
        name,_, ext = mod_file.partition('.')
        if only_packages:
            pkg_abspath = os.path.join(pkg_dirpath, mod_file, '__init__.py')
            mod, func = import_module(pkg_abspath, name)
        else:
            if ext!='py': continue
            mod_abspath = os.path.join(pkg_dirpath, name.strip())+'.py'
            mod = import_module(mod_abspath, name, from_spec=True)

        if as_list:
            loaded_funcs.append(mod)
        else:
            loaded_funcs[name] = mod

    return loaded_funcs

def load_env(path=".env") -> 'EnvConfig':
    import warnings
    from collections import defaultdict
    # from pyonir.core.server import LOCAL_ENV
    from ..services.data_repository import EnvConfig
    from ..utils import dict_to_class, coerce_bool
    # local is the default environment unless specified by system
    env = os.getenv('APP_ENV') or 'LOCAL'
    env_data = defaultdict(dict)
    env_data['APP_ENV'] = env
    if not env:
        warnings.warn("APP_ENV not set. Defaulting to LOCAL mode. Expected one of LOCAL, DEV, PROD.", UserWarning)
    if not os.path.exists(path): return dict_to_class(env_data, EnvConfig)

    def set_nested(d, keys, value):
        """Helper to set value in nested dictionary using dot-separated keys."""
        for key in keys[:-1]:
            d = d.setdefault(key, {})
        d[keys[-1]] = coerce_bool(value)

    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith(("#",";")) or "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()

            # Set in os.environ (flat)
            os.environ.setdefault(key, value)

            # Set in nested dict (structured)
            keys = key.split(".")
            set_nested(env_data, keys, value)

    return dict_to_class(env_data, EnvConfig)