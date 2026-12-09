import json
import os
import re
import unicodedata
from pathlib import Path


def copy_assets(src: str, dst: str, purge: bool = True, ignore: list[str] = None) -> None:
    """Copies files from a source directory into a destination directory with option to purge destination"""
    import shutil
    from shutil import ignore_patterns
    # print(f"{PrntColrs.OKBLUE}Coping `{src}` resource into {dst}{PrntColrs.RESET}")
    if ignore is None: ignore = []
    try:
        if os.path.exists(dst) and purge:
            shutil.rmtree(dst)
        if os.path.isfile(src):
            shutil.copyfile(src, dst)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=ignore_patterns(*ignore, '__pycache__', '*.pyc', 'tmp*', 'node_modules', '.*'))
    except Exception:
        raise

def slugify_filename(method_name: str, ext: str | None = None) -> str:
    """
    Convert a method/function name into a URL-safe filename.
    """

    # normalize unicode
    name = unicodedata.normalize("NFKD", method_name)

    # convert camelCase to hyphen-case
    name = re.sub(r'([a-z0-9])([A-Z])', r'\1-\2', name)

    # replace underscores and spaces
    name = re.sub(r'[_\s]+', '-', name)

    # remove invalid characters
    name = re.sub(r'[^a-zA-Z0-9\-]', '', name)

    # lowercase
    name = name.lower()

    # collapse repeated hyphens
    name = re.sub(r'-{2,}', '-', name)

    # trim
    name = name.strip('-')

    if ext:
        return f"{name}.{ext}"

    return name

def create_file(file_abspath: str, data: any = None, is_json: bool = False, mode: str = 'w', use_atomic:bool=False) -> bool:
    """Creates a file on disk
    Args:
        file_abspath: str = path to proposed file
        data: any = contents to write into file
        is_json: bool = strict json file
        mode: str = write mode for file w|w+|a
        use_atomic: bool = write to tmp file to avoid failures
    Returns:
        bool: The return value if file was created successfully
    """
    from ..utils.serialization import json_serial
    def write_file(file_abspath, data, is_json=False, mode='w'):
        import json
        with open(file_abspath, mode, encoding="utf-8") as f:
            if is_json and isinstance(data, dict):
                json.dump(data, f, indent=2, sort_keys=True, default=json_serial)
            else:
                f.write(data)

    try:
        if not os.path.exists(os.path.dirname(file_abspath)):
            os.makedirs(os.path.dirname(file_abspath))
        is_json = is_json or file_abspath.endswith('.json')
        if not use_atomic:
            write_file(file_abspath, data, is_json=is_json, mode=mode)
        else:
            p = Path(file_abspath)
            tmp_filepath = os.path.join(p.parent, f".tmp_{p.name}")
            write_file(tmp_filepath, data, is_json=is_json, mode=mode)
            os.replace(tmp_filepath, file_abspath)
        return True
    except Exception as e:
        raise e

def open_file(file_path: str, rtn_as: str = "string"):
    """Reads target file on file system"""

    if not os.path.exists(file_path):
        return None
    with open(file_path, "r", encoding="utf-8") as target_file:
        try:
            if rtn_as == "list":
                return target_file.readlines()
            elif rtn_as == "json":
                return json.load(target_file)
            else:
                return target_file.read()
        except Exception as e:
            return (
                {"error": __file__, "message": str(e)} if rtn_as == "json" else []
            )

class PrntColrs:
    RESET = '\033[0m'
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\x1b[0;92;49m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'