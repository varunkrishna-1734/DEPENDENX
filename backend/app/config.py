"""Runtime configuration. Everything is read from environment variables so no
secret ever has to live in the source tree."""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

DATA_DIR = Path(os.getenv("DATA_DIR", BACKEND_DIR / "data")).resolve()
REPOS_DIR = DATA_DIR / "repos"
SAMPLE_REPO_DIR = Path(os.getenv("SAMPLE_REPO_DIR", REPO_ROOT / "sample-repository")).resolve()


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{DATA_DIR / 'dependenx.db'}"
    # Render / Supabase hand out postgres:// which SQLAlchemy 2 no longer accepts
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


DATABASE_URL = _database_url()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

FRONTEND_URL = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
EXTRA_CORS = [o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]

# ---- upload safety limits (never execute uploaded code, only read it) ----
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "25"))
MAX_DIFF_KB = int(os.getenv("MAX_DIFF_KB", "2048"))
MAX_ARCHIVE_FILES = int(os.getenv("MAX_ARCHIVE_FILES", "3000"))
MAX_UNPACKED_MB = int(os.getenv("MAX_UNPACKED_MB", "100"))
MAX_FILE_KB = int(os.getenv("MAX_FILE_KB", "1024"))

ALLOWED_EXTENSIONS = {
    ".py", ".yaml", ".yml", ".json", ".sql", ".toml", ".ini", ".cfg", ".env",
    ".txt", ".md", ".js", ".ts", ".tsx", ".jsx", ".proto", ".xml", ".properties",
}
ALLOWED_FILENAMES = {"Dockerfile", "Makefile", ".env.example"}
IGNORED_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build",
    ".idea", ".vscode", ".pytest_cache", ".mypy_cache", "scenarios",
}
