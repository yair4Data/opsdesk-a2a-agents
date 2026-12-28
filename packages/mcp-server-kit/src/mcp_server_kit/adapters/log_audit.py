"""An `AuditHook` that writes each event as one JSON line to the `mcp_server_kit.audit` logger."""

import logging

from mcp_server_kit.audit import AuditEvent

logger = logging.getLogger("mcp_server_kit.audit")


class LogAuditHook:
    async def record(self, event: AuditEvent) -> None:
        logger.info(event.model_dump_json())
