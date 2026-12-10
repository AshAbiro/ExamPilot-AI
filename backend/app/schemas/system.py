"""Schemas for service metadata, liveness and readiness endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class RootResponse(BaseModel):
    name: str
    version: str
    api: str
    docs: str | None


class HealthResponse(BaseModel):
    status: Literal["ok"]


class CheckResult(BaseModel):
    status: Literal["ok", "error"]
    detail: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, CheckResult]


class VersionResponse(BaseModel):
    api_version: Literal["v1"]
    app_version: str
    git_sha: str | None
