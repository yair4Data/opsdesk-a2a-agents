"""Who called which tool, and how it ended: one event per `tools/call` for a known tool."""

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, Field


class AuditOutcome(StrEnum):
    OK = "ok"
    TOOL_ERROR = "tool_error"  # the tool ran and said no
    REJECTED = "rejected"  # refused before the tool ran: bad arguments, no episode id...
    DENIED = "denied"  # the token lacks the tool's scope
    FAILED = "failed"  # the platform broke: a write may or may not have been applied


class AuditEvent(BaseModel):
    at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    server: str
    tool: str
    scope: str
    client_id: str | None  # None: authentication is off
    subject: str | None
    episode_id: str | None
    idempotency_key: str | None
    arguments_sha256: str  # the arguments themselves can hold personal data
    outcome: AuditOutcome


class AuditHook(Protocol):
    async def record(self, event: AuditEvent) -> None: ...


def hash_arguments(tool: str, arguments: Mapping[str, Any]) -> str:
    call = json.dumps([tool, dict(arguments)], sort_keys=True)
    return hashlib.sha256(call.encode()).hexdigest()
