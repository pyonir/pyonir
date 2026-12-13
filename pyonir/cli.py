
from __future__ import annotations

import argparse
import io
import re
import shutil
import sys
import tempfile
import zipfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

# ============================================================
# Configuration
# ============================================================

PROJECT_DIRECTORIES = (
    "backend",
    "contents/pages",
    "frontend",
    "plugins",
    "tests",
)

INSTALL_DIRECTORIES = {
    "plugin": "plugins",
    "theme": "frontend/@themes",
}

GITHUB_ARCHIVE_URL = (
    "https://github.com/{repository}/archive/refs/heads/{branch}.zip"
)

PYPROJECT_TEMPLATE = """\
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "{project_name}"
version = "0.1.0"
description = "A Pyonir application"
requires-python = ">=3.11"
dependencies = [
    "pyonir",
]

[project.optional-dependencies]
dev = [
    "pytest",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
"""

PROJECT_FILES = {
    "__init__.py": "",
    ".env": "",


    ".gitignore": """\
# Pyonir artifacts

/plugins
.env

# Virtual environments

.venv/

# Python artifacts

__pycache__/
*.py[cod]
.pytest_cache/
dist/
build/
*.egg-info/
""",


    "main.py": """\
\"\"\"Pyonir application entry point.\"\"\"
from pyonir import Pyonir

app = Pyonir()

# Configure your Pyonir application here.

if __name__ == "__main__":
    # app.generate_static_website()
    app.run(target="main:app")

""",


    "frontend/templates/README.md": """
Add your jinja template files here. template files are html layouts used to render html web responses.
""",


    "contents/pages/index.md": """\
title: Hello Pyonir!

````content
This is a demo page for the Pyonir web framework.

You can edit this page by modifying the `contents/pages/index.md` file.
````
    """
}


# ============================================================
# Utilities
# ============================================================

class CLIError(Exception):
    """An expected CLI operation error."""


def get_version() -> str:
    """Return the installed Pyonir version."""
    try:
        return version("pyonir")
    except PackageNotFoundError:
        return "unknown"


def normalize_project_name(name: str) -> str:
    """Convert a project name into a valid directory name."""
    name = re.sub(r"[\s-]+", "_", name.strip().lower())

    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise CLIError(
            "Project names must start with a letter and contain "
            "only letters, numbers, underscores, or hyphens."
        )

    return name


def validate_repository(repository: str) -> tuple[str, str]:
    """Validate a GitHub repository in owner/repository format."""
    pattern = r"([A-Za-z0-9_-]+)/([A-Za-z0-9_.-]+)"
    match = re.fullmatch(pattern, repository)

    if not match or match.group(2) in {".", ".."}:
        raise CLIError(
            "Repository must use the format: owner/repository"
        )

    return match.group(1), match.group(2)


def write_file(path: Path, content: str = "") -> None:
    """Create a file without overwriting an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("x", encoding="utf-8") as file:
        file.write(content)


# ============================================================
# Project initialization
# ============================================================

def pyonir_init(args: argparse.Namespace) -> None:
    """Initialize a new Pyonir application."""
    project_name = args.name

    if not project_name:
        project_name = input("Project name: ").strip()

    project_name = normalize_project_name(project_name)
    project_path = Path.cwd() / project_name

    if project_path.exists() or project_path.is_symlink():
        raise CLIError(f"Project already exists: {project_path}")

    project_path.mkdir()

    try:
        for directory in PROJECT_DIRECTORIES:
            (project_path / directory).mkdir(
                parents=True,
                exist_ok=True,
            )

        for filename, content in PROJECT_FILES.items():
            write_file(project_path / filename, content)

        write_file(
            project_path / "pyproject.toml",
            PYPROJECT_TEMPLATE.format(
                project_name=project_name
            ),
        )

    except Exception:
        shutil.rmtree(project_path)
        raise

    print(f"\nProject '{project_name}' created successfully.")
    print(f"Location: {project_path}")
    print("\nGetting started:")
    print(f"  cd {project_name}")
    print("  python -m venv .venv")
    print("  pip install -e .")


# ============================================================
# Repository installation
# ============================================================

def download_repository(
    repository: str,
    branch: str,
) -> bytes:
    """Download a GitHub repository archive."""
    url = GITHUB_ARCHIVE_URL.format(
        repository=repository,
        branch=quote(branch, safe=""),
    )

    print(f"Downloading {repository} ({branch})...")

    with urlopen(url, timeout=60) as response:
        return response.read()


def extract_repository(
    archive: bytes,
    destination: Path,
) -> Path:
    """Safely extract a repository archive."""
    root = destination.resolve()

    with zipfile.ZipFile(io.BytesIO(archive)) as repository:
        for member in repository.infolist():
            target = (root / member.filename).resolve()

            if not target.is_relative_to(root):
                raise CLIError(
                    f"Unsafe archive path: {member.filename}"
                )

        repository.extractall(root)

    directories = list(root.iterdir())

    if len(directories) != 1 or not directories[0].is_dir():
        raise CLIError("Invalid repository archive structure.")

    return directories[0]


def install_repository(
    repository: str,
    branch: str,
    destination: Path,
    force: bool = False,
) -> None:
    """Download and install a repository into a project."""
    if destination.is_symlink():
        raise CLIError(
            f"Cannot install into a symbolic link: {destination}"
        )

    if destination.exists():
        if not destination.is_dir():
            raise CLIError(
                f"Destination is not a directory: {destination}"
            )

        if not force:
            raise CLIError(
                f"'{destination.name}' is already installed. "
                "Use --force to replace it."
            )

    destination.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix=".pyonir-",
        dir=destination.parent,
    ) as temporary_directory:

        staging = Path(temporary_directory)
        extracted = staging / "extracted"
        extracted.mkdir()

        archive = download_repository(repository, branch)
        source = extract_repository(archive, extracted)
        backup = staging / "backup"

        if destination.exists():
            print(f"Replacing {destination.name}...")
            destination.rename(backup)

        try:
            source.rename(destination)

        except Exception:
            if backup.exists():
                backup.rename(destination)
            raise


def pyonir_install(args: argparse.Namespace) -> None:
    """Install a plugin or theme into a Pyonir application."""
    owner, repository_name = validate_repository(
        args.repository
    )

    project_path = Path.cwd()

    if not (project_path / "pyproject.toml").is_file():
        raise CLIError(
            "No pyproject.toml found. "
            "Run this command from your Pyonir project root."
        )

    destination = (
        project_path
        / INSTALL_DIRECTORIES[args.kind]
        / repository_name.replace('-','_')
    )

    install_repository(
        repository=f"{owner}/{repository_name}",
        branch=args.branch,
        destination=destination,
        force=args.force,
    )

    print(
        f"\n{args.kind.capitalize()} "
        f"'{repository_name}' installed successfully."
    )
    print(f"Location: {destination}")


# ============================================================
# CLI interface
# ============================================================

def create_parser() -> argparse.ArgumentParser:
    """Register Pyonir CLI commands and arguments."""
    parser = argparse.ArgumentParser(
        prog="pyonir",
        description="Pyonir application management CLI.",
        epilog="Run: pyonir <command> --help for more information.",
    )

    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"%(prog)s {get_version()}",
    )

    commands = parser.add_subparsers(
        dest="command",
        title="commands",
        metavar="<command>",
    )

    # pyonir init
    init_parser = commands.add_parser(
        "init",
        help="Initialize a new Pyonir project.",
        description="Create a new Pyonir application.",
    )

    init_parser.add_argument(
        "name",
        nargs="?",
        help="Name of the project.",
    )

    init_parser.set_defaults(handler=pyonir_init)

    # pyonir install
    install_parser = commands.add_parser(
        "install",
        help="Install a plugin or theme.",
        description="Install a repository from GitHub into plugins or @themes directory path.",
    )

    install_parser.add_argument(
        "kind",
        choices=tuple(INSTALL_DIRECTORIES),
        help="Type of package to install.",
    )

    install_parser.add_argument(
        "repository",
        metavar="owner/repository",
        help="GitHub repository to install.",
    )

    install_parser.add_argument(
        "-b",
        "--branch",
        default="main",
        help="Repository branch (default: main).",
    )

    install_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Replace an existing installation.",
    )

    install_parser.set_defaults(handler=pyonir_install)

    # pyonir help
    help_parser = commands.add_parser(
        "help",
        help="Display CLI documentation.",
    )

    help_parser.set_defaults(
        handler=lambda args: parser.print_help()
    )

    return parser


# ============================================================
# Entry point
# ============================================================

def pyonir_setup(argv: list[str] | None = None) -> int:
    """Execute the Pyonir command-line interface."""
    parser = create_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "handler"):
        parser.print_help()
        return 0

    try:
        args.handler(args)
        return 0

    except (KeyboardInterrupt, EOFError):
        print("\nOperation cancelled.", file=sys.stderr)
        return 130

    except (CLIError, OSError, zipfile.BadZipFile) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(pyonir_setup())
