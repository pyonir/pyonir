# Environments
LOCAL_ENV: str = "LOCAL"
DEV_ENV: str = "DEV"
PROD_ENV: str = "PROD"

EXTENSIONS = {"file": ".md", "settings": ".json"}
VIRTUAL_ROUTES_FILENAME: str = '.virtual_routes'
HIDDEN_ROUTE_PREFIX = ('_', '.')
IGNORE_FILES: set[str] = {
            ".vscode",
            ".vs",
            ".DS_Store",
            "__pycache__",
            ".git",
        }

IGNORE_PREFIXES: tuple[str, ...] = (
    ".", "_", "<", ">", "(", ")", "$", "!", "._"
)

MEDIA_EXTENSIONS: set[str] = {
            ".mp3", ".wav", ".aac", ".flac", ".ogg",
            ".m4a", ".wma", ".aiff", ".alac",
            ".mp4", ".mov", ".avi", ".mkv", ".webm",
            ".flv", ".wmv", ".mpeg", ".mpg", ".3gp",
            ".jpg", ".jpeg", ".png", ".gif", ".bmp",
            ".tiff", ".webp", ".svg", ".heic",
            ".raw", ".cr2", ".nef", ".orf", ".arw",
            ".dng", ".m3u", ".m3u8", ".pls", ".asx",
            ".m4v", ".ts",
        }

paginate_limit: int = 6
thumbnail_default: tuple[int, int] = (230, 350)
date_format: str = "%Y-%m-%d %I:%M:%S %p"
timezone: str = "America/New_York"