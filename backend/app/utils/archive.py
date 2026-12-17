"""Safe archive handling. Uploaded repositories are *read*, never executed:

* hard limits on archive size, entry count and unpacked size
* path-traversal / absolute-path / symlink entries are rejected or skipped
* only allow-listed text file types are written to disk
* junk directories (.git, node_modules, venvs …) are skipped entirely
"""
from __future__ import annotations

import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

from .. import config


class ArchiveError(ValueError):
    """Raised for any archive that violates the safety rules (maps to HTTP 400/413)."""


def is_allowed_file(name: str) -> bool:
    p = PurePosixPath(name)
    if any(part in config.IGNORED_DIRS for part in p.parts[:-1]):
        return False
    return p.name in config.ALLOWED_FILENAMES or p.suffix.lower() in config.ALLOWED_EXTENSIONS


def safe_extract_zip(zip_path: Path, dest: Path) -> int:
    """Extract allow-listed files from ``zip_path`` into ``dest``. Returns the number of files written."""
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    max_total = config.MAX_UNPACKED_MB * 1024 * 1024
    max_file = config.MAX_FILE_KB * 1024
    total = 0
    written = 0
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise ArchiveError("The uploaded file is not a valid ZIP archive.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > config.MAX_ARCHIVE_FILES:
            raise ArchiveError(f"Archive has too many entries (limit {config.MAX_ARCHIVE_FILES}).")
        for info in infos:
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            posix = PurePosixPath(name)
            if posix.is_absolute() or ".." in posix.parts or (len(name) > 1 and name[1] == ":"):
                raise ArchiveError(f"Unsafe path in archive: {info.filename!r}")
            mode = info.external_attr >> 16
            if mode and stat.S_ISLNK(mode):
                continue  # never follow symlinks
            if not is_allowed_file(name):
                continue
            if info.file_size > max_file:
                continue  # oversized single file – skip rather than fail the whole upload
            total += info.file_size
            if total > max_total:
                raise ArchiveError(f"Archive expands beyond {config.MAX_UNPACKED_MB} MB.")
            target = (dest / name).resolve()
            if dest_resolved not in target.parents:
                raise ArchiveError(f"Unsafe path in archive: {info.filename!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            written += 1

    if written == 0:
        raise ArchiveError("No supported source files (.py, .yaml, .json, .sql …) were found in the archive.")
    _strip_wrapper_dir(dest)
    return written


def _strip_wrapper_dir(root: Path) -> None:
    """A ZIP made with 'Compress "repo"' contains one wrapper folder – lift its children up one level."""
    entries = list(root.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        wrapper = entries[0]
        inner = list(wrapper.iterdir())
        # a lone folder that itself looks like a service (has app code at its root) is not a wrapper
        markers = {"service.yaml", "service.yml", "openapi.yaml", "openapi.yml", "main.py", "app.py", "requirements.txt", "Dockerfile"}
        if any(c.name in markers for c in inner if c.is_file()):
            return
        for child in inner:
            shutil.move(str(child), str(root / child.name))
        wrapper.rmdir()


def copy_tree_filtered(src: Path, dest: Path) -> int:
    """Copy a directory tree applying the same allow-list used for uploads."""
    count = 0
    for path in sorted(src.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(src).as_posix()
        if not is_allowed_file(rel):
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        count += 1
    return count
