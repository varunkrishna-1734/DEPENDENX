"""Unified-diff parsing / applying and tree-to-tree diffs.

* ``parse_unified_diff``  – tolerant parser for `git diff` / `diff -u` output
* ``apply_patches``       – applies parsed patches to a copy of the base tree (pure Python, nothing is executed)
* ``compute_diff``        – diff two directories using GitPython (`git diff --no-index`) with a difflib fallback
"""
from __future__ import annotations

import difflib
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .archive import is_allowed_file


class PatchError(ValueError):
    pass


@dataclass
class Hunk:
    old_start: int
    old_len: int
    new_start: int
    new_len: int
    lines: list[str] = field(default_factory=list)  # each prefixed with ' ', '+' or '-'


@dataclass
class FilePatch:
    old_path: str | None
    new_path: str | None
    hunks: list[Hunk] = field(default_factory=list)
    raw: str = ""

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""

    @property
    def status(self) -> str:
        if self.old_path is None:
            return "added"
        if self.new_path is None:
            return "deleted"
        if self.old_path != self.new_path:
            return "renamed"
        return "modified"

    @property
    def additions(self) -> int:
        return sum(1 for h in self.hunks for l in h.lines if l.startswith("+"))

    @property
    def deletions(self) -> int:
        return sum(1 for h in self.hunks for l in h.lines if l.startswith("-"))

    def added_text(self) -> str:
        return "\n".join(l[1:] for h in self.hunks for l in h.lines if l.startswith("+"))


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _strip_prefix(path: str) -> str | None:
    path = path.strip().split("\t")[0]
    if path == "/dev/null":
        return None
    if path.startswith('"') and path.endswith('"'):
        path = path[1:-1]
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path


def _safe_rel(path: str | None) -> str | None:
    if path is None:
        return None
    p = PurePosixPath(path)
    if p.is_absolute() or ".." in p.parts:
        raise PatchError(f"Unsafe path in diff: {path!r}")
    return p.as_posix()


def parse_unified_diff(text: str) -> list[FilePatch]:
    lines = text.replace("\r\n", "\n").split("\n")
    patches: list[FilePatch] = []
    cur: FilePatch | None = None
    raw: list[str] = []
    i = 0
    pending_rename: tuple[str | None, str | None] = (None, None)

    def flush():
        nonlocal cur, raw
        if cur is not None:
            cur.raw = "\n".join(raw).rstrip("\n") + "\n"
            if cur.hunks or cur.old_path != cur.new_path:
                patches.append(cur)
        cur, raw = None, []

    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            flush()
            m = re.match(r"diff --git (\S+) (\S+)", line)
            old = _strip_prefix(m.group(1)) if m else None
            new = _strip_prefix(m.group(2)) if m else None
            cur = FilePatch(_safe_rel(old), _safe_rel(new))
            raw = [line]
            pending_rename = (None, None)
            i += 1
            continue
        if cur is not None and line.startswith("new file mode"):
            cur.old_path = None
        elif cur is not None and line.startswith("deleted file mode"):
            cur.new_path = None
        elif cur is not None and line.startswith("rename from "):
            cur.old_path = _safe_rel(line[len("rename from "):].strip())
        elif cur is not None and line.startswith("rename to "):
            cur.new_path = _safe_rel(line[len("rename to "):].strip())
        elif line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            old = _strip_prefix(line[4:])
            new = _strip_prefix(lines[i + 1][4:])
            if cur is None:  # plain `diff -u` without a `diff --git` header
                cur = FilePatch(_safe_rel(old), _safe_rel(new))
                raw = []
            else:
                if old is None:
                    cur.old_path = None
                if new is None:
                    cur.new_path = None
            raw += [line, lines[i + 1]]
            i += 2
            continue
        elif cur is not None and (m := _HUNK.match(line)):
            old_len = int(m.group(2)) if m.group(2) is not None else 1
            new_len = int(m.group(4)) if m.group(4) is not None else 1
            hunk = Hunk(int(m.group(1)), old_len, int(m.group(3)), new_len)
            raw.append(line)
            i += 1
            o, n = old_len, new_len
            while i < len(lines) and (o > 0 or n > 0 or (i < len(lines) and lines[i].startswith("\\"))):
                l = lines[i]
                if l.startswith("\\"):
                    raw.append(l)
                    i += 1
                    continue
                tag = l[:1] if l else " "
                if tag == " " or l == "":
                    hunk.lines.append(" " + l[1:])
                    o -= 1
                    n -= 1
                elif tag == "-":
                    hunk.lines.append(l)
                    o -= 1
                elif tag == "+":
                    hunk.lines.append(l)
                    n -= 1
                else:
                    break
                raw.append(l)
                i += 1
            cur.hunks.append(hunk)
            continue
        if cur is not None:
            raw.append(line)
        i += 1
    flush()
    _ = pending_rename
    return patches


def apply_file_patch(old_lines: list[str], fp: FilePatch) -> list[str]:
    out: list[str] = []
    idx = 0
    for h in fp.hunks:
        start = h.old_start - 1 if h.old_len > 0 else h.old_start
        if start < idx or start > len(old_lines):
            raise PatchError(f"Hunk for {fp.path} does not fit the base file (line {h.old_start}).")
        out.extend(old_lines[idx:start])
        idx = start
        for l in h.lines:
            tag, content = l[0], l[1:]
            if tag in (" ", "-"):
                if idx >= len(old_lines) or old_lines[idx].rstrip("\r") != content.rstrip("\r"):
                    raise PatchError(
                        f"The diff does not apply to the base repository: {fp.path} differs around line {idx + 1}. "
                        "Make sure the base ZIP is the exact commit the diff was created from."
                    )
                if tag == " ":
                    out.append(old_lines[idx])
                idx += 1
            else:
                out.append(content)
    out.extend(old_lines[idx:])
    return out


def apply_patches(base_dir: Path, head_dir: Path, patches: list[FilePatch]) -> None:
    """Create ``head_dir`` as a copy of ``base_dir`` with ``patches`` applied."""
    if head_dir.exists():
        shutil.rmtree(head_dir)
    shutil.copytree(base_dir, head_dir)
    head_root = head_dir.resolve()
    for fp in patches:
        new_rel = fp.new_path
        old_rel = fp.old_path
        if old_rel is not None:
            old_file = (base_dir / old_rel)
            if not old_file.is_file():
                raise PatchError(f"The diff modifies {old_rel!r}, which is not in the base repository.")
            old_lines = old_file.read_text(encoding="utf-8", errors="replace").split("\n")
            trailing = old_lines and old_lines[-1] == ""
            if trailing:
                old_lines = old_lines[:-1]
        else:
            old_lines, trailing = [], True
        new_lines = apply_file_patch(old_lines, fp) if fp.hunks else old_lines
        if old_rel is not None:
            target_old = (head_dir / old_rel).resolve()
            if head_root in target_old.parents and (new_rel is None or new_rel != old_rel):
                target_old.unlink(missing_ok=True)
        if new_rel is None:
            continue
        if not is_allowed_file(new_rel):
            continue
        target = (head_dir / new_rel).resolve()
        if head_root not in target.parents:
            raise PatchError(f"Unsafe path in diff: {new_rel!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(new_lines) + ("\n" if trailing else ""), encoding="utf-8")


# ------------------------------------------------------------------ tree diff
def _list_files(root: Path) -> dict[str, Path]:
    return {
        p.relative_to(root).as_posix(): p
        for p in root.rglob("*")
        if p.is_file() and not p.is_symlink() and is_allowed_file(p.relative_to(root).as_posix())
    }


def _difflib_diff(base: Path, head: Path) -> str:
    a_files, b_files = _list_files(base), _list_files(head)
    chunks: list[str] = []
    for rel in sorted(set(a_files) | set(b_files)):
        a = a_files[rel].read_text(encoding="utf-8", errors="replace").splitlines() if rel in a_files else None
        b = b_files[rel].read_text(encoding="utf-8", errors="replace").splitlines() if rel in b_files else None
        if a == b:
            continue
        head_lines = [f"diff --git a/{rel} b/{rel}"]
        if a is None:
            head_lines.append("new file mode 100644")
        if b is None:
            head_lines.append("deleted file mode 100644")
        body = list(
            difflib.unified_diff(
                a or [], b or [],
                fromfile="/dev/null" if a is None else f"a/{rel}",
                tofile="/dev/null" if b is None else f"b/{rel}",
                lineterm="", n=3,
            )
        )
        chunks.append("\n".join(head_lines + body))
    return "\n".join(chunks) + ("\n" if chunks else "")


_HDR = re.compile(r"^(diff --git |--- |\+\+\+ )(.*)$")


def _normalise_headers(diff: str) -> str:
    """`git diff --no-index a b` prefixes paths with a/a/ and b/b/ – reduce them to plain a/ and b/."""
    out = []
    for line in diff.split("\n"):
        m = _HDR.match(line)
        if m:
            line = m.group(1) + m.group(2).replace("a/a/", "a/").replace("b/b/", "b/")
        out.append(line)
    return "\n".join(out)


def compute_diff(base: Path, head: Path) -> str:
    """Unified diff between two directory trees (paths relative to the tree roots)."""
    try:
        from git import Git  # GitPython

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            shutil.copytree(base, tmp_p / "a")
            shutil.copytree(head, tmp_p / "b")
            out = Git(str(tmp_p)).execute(
                ["git", "-c", "core.quotepath=off", "diff", "--no-index", "--no-ext-diff", "--no-textconv",
                 "--no-color", "-U3", "--", "a", "b"],
                with_exceptions=False,
                stdout_as_string=True,
                strip_newline_in_stdout=False,
            )
        if isinstance(out, tuple):  # defensive: some versions return (status, out, err)
            out = out[1]
        return _normalise_headers(out or "")
    except Exception:  # git not installed or unavailable – the pure-Python diff is equivalent
        return _difflib_diff(base, head)
