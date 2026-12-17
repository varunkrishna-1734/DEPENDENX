import io
import zipfile

import pytest

from app.utils.archive import ArchiveError, safe_extract_zip


def _zip(tmp_path, files, name="t.zip"):
    p = tmp_path / name
    with zipfile.ZipFile(p, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return p


def test_extracts_allowed_files(tmp_path):
    z = _zip(tmp_path, {"svc/main.py": "x=1\n", "svc/logo.exe": "MZ"})
    out = tmp_path / "out"
    safe_extract_zip(z, out)
    assert (out / "svc" / "main.py").exists()
    assert not (out / "svc" / "logo.exe").exists()


def test_zip_slip_rejected(tmp_path):
    z = _zip(tmp_path, {"../evil.py": "x"})
    with pytest.raises(ArchiveError):
        safe_extract_zip(z, tmp_path / "out")


def test_not_a_zip(tmp_path):
    p = tmp_path / "bad.zip"; p.write_bytes(b"nope")
    with pytest.raises(ArchiveError):
        safe_extract_zip(p, tmp_path / "out")
