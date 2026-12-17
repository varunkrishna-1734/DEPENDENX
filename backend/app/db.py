"""SQLAlchemy persistence. SQLite locally, PostgreSQL in production (DATABASE_URL)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import JSON, DateTime, Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from . import config

_is_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(
    config.DATABASE_URL,
    future=True,
    pool_pre_ping=not _is_sqlite,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class RepositoryRow(Base):
    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(32))  # zip+diff | zip+zip | sample
    scenario: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class AnalysisRow(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)  # DX-001
    seq: Mapped[int] = mapped_column(Integer, index=True)
    repository_id: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    risk_level: Mapped[str] = mapped_column(String(8), default="LOW")
    changed_services: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict] = mapped_column(JSON, default=dict)


def init_db() -> None:
    config.REPOS_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


def next_analysis_id(session: Session) -> tuple[int, str]:
    last = session.execute(select(AnalysisRow.seq).order_by(AnalysisRow.seq.desc()).limit(1)).scalar()
    seq = (last or 0) + 1
    return seq, f"DX-{seq:03d}"


_ID_RE = re.compile(r"^DX-\d{3,}$")


def valid_analysis_id(value: str) -> bool:
    return bool(_ID_RE.match(value))
