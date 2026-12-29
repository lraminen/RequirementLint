"""Expand CLI paths into a stable, unique list of files to lint."""

from __future__ import annotations

from collections.abc import Sequence
import os
from pathlib import Path, PurePosixPath

DEFAULT_INCLUDES = ("**/*.md", "**/*.markdown")
DEFAULT_SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        ".mypy_cache",
        ".pytest_cache",
        ".tox",
        ".nox",
        ".eggs",
    }
)


def display_path(path: Path, *, cwd: Path | None = None) -> str:
    """Return a stable forward-slash path, relative to cwd when possible."""
    cwd = (cwd or Path.cwd()).resolve()
    resolved = path.resolve()
    try:
        return resolved.relative_to(cwd).as_posix()
    except ValueError:
        return resolved.as_posix()


def matches_glob(relative_posix: str, pattern: str) -> bool:
    """Match a cwd-relative POSIX path against a glob.

    ``**/*.md`` also matches Markdown files at the walk root. ``*.md`` matches
    Markdown files at any depth (pathlib semantics).
    """
    relative_posix = relative_posix.replace("\\", "/").lstrip("./")
    pattern = pattern.replace("\\", "/")
    if not relative_posix or not pattern:
        return False
    path = PurePosixPath(relative_posix)
    candidates = [pattern]
    if pattern.startswith("**/"):
        rest = pattern[3:]
        if rest:
            candidates.append(rest)
    return any(path.match(candidate) for candidate in candidates)


def _matches_any(relative_posix: str, patterns: Sequence[str]) -> bool:
    return any(matches_glob(relative_posix, pattern) for pattern in patterns)


def _should_skip_dir(name: str) -> bool:
    return name in DEFAULT_SKIP_DIR_NAMES or name.startswith(".")


def _iter_directory_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not _should_skip_dir(name))
        for name in sorted(filenames):
            files.append(Path(dirpath) / name)
    return files


def expand_paths(
    paths: Sequence[str | Path],
    *,
    include: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
    cwd: Path | None = None,
) -> list[Path]:
    """Resolve named files and directory trees to unique files, sorted by display path.

    Named files are always included, even when they do not match ``include`` or
    they match ``exclude``. Directory entries are kept only when they match an
    include glob and do not match an exclude glob.
    """
    cwd = (cwd or Path.cwd()).resolve()
    include = tuple(include) if include else DEFAULT_INCLUDES
    exclude = tuple(exclude) if exclude else ()
    named_files: list[Path] = []
    from_directories: list[Path] = []
    seen: set[Path] = set()

    for raw in paths:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = cwd / candidate
        if candidate.is_file():
            resolved = candidate.resolve()
            if resolved not in seen:
                seen.add(resolved)
                named_files.append(resolved)
            continue
        if candidate.is_dir():
            for file_path in _iter_directory_files(candidate):
                resolved = file_path.resolve()
                if resolved in seen:
                    continue
                relatives = {
                    display_path(resolved, cwd=cwd),
                    display_path(resolved, cwd=candidate),
                }
                if exclude and any(_matches_any(relative, exclude) for relative in relatives):
                    continue
                if not any(_matches_any(relative, include) for relative in relatives):
                    continue
                seen.add(resolved)
                from_directories.append(resolved)
            continue
        raise FileNotFoundError(f"path not found: {raw}")

    ordered = named_files + from_directories
    return sorted(ordered, key=lambda path: display_path(path, cwd=cwd))
