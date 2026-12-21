from __future__ import annotations

from typing import Any

from app.models.schemas import ToolName
from app.tools.catalogue import TOOL_CATALOGUE


class ToolGateway:
    """Typed tool gateway.

    No generic HTTP or code execution is exposed. Each tool has declared
    arguments, limits and an allowlist. This is a stub for the runtime
    workstream; keep the interface stable for tests.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def call(self, tool: ToolName, args: dict[str, Any]) -> dict[str, Any]:
        if tool not in TOOL_CATALOGUE:
            raise ValueError(f"tool is not in the closed catalogue: {tool}")
        self.calls.append({"tool": tool.value, "args": args})
        # TODO(runtime): implement each tool with SSRF guard, rate limits and
        # timeout. Return a typed observation and record a ToolCall event.
        return {"tool": tool.value, "status": "stub", "observation": None}
