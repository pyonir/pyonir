from ..core.parser import PyonirFile


class FileCache:
    def __init__(self):
        self.cache = {}

    def read(self, path: str):
        from pathlib import Path

        fp = Path(path)
        if fp.exists():
            mtime = fp.stat().st_mtime
            cached = self.cache.get(path)
            if cached and cached["mtime"] == mtime:
                return cached["content"]
        return None

    def add(self, file: PyonirFile):
        from pathlib import Path
        if not file.file_exists: return
        fp = Path(file.file_path)
        mtime = fp.stat().st_mtime

        self.cache[file.file_path] = {
            "mtime": mtime,
            "content": file
        }

file_cache: FileCache = FileCache()