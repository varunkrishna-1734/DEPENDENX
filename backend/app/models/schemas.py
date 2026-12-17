"""Pydantic models used for request validation and the public response shapes."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SampleRequest(BaseModel):
    scenario_id: str = Field(pattern=r"^[a-z0-9\-]{3,64}$")


class StartRequest(BaseModel):
    repository_id: str = Field(pattern=r"^repo_[a-f0-9]{8}$")
    source_service: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9_.\-]*$")


class ChangedFile(BaseModel):
    path: str
    status: Literal["added", "deleted", "modified", "renamed"]
    service: str | None


class ServiceRef(BaseModel):
    id: str
    name: str


class RepoInfo(BaseModel):
    repository_id: str
    name: str
    mode: str
    services: list[ServiceRef]
    changed_files: list[ChangedFile]
    changed_services: list[str]
