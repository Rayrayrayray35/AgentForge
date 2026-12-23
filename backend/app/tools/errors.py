from __future__ import annotations


class ToolError(Exception):
    """Base class for tool gateway failures."""


class ToolNotAllowedError(ToolError, ValueError):
    """Tool is not part of the closed catalogue."""


class ToolValidationError(ToolError, ValueError):
    """Tool arguments failed schema validation."""


class ToolSecurityError(ToolError):
    """Tool call was blocked by a security guardrail (e.g. SSRF)."""


class SSRFError(ToolSecurityError):
    """URL failed SSRF validation."""


class ToolRateLimitError(ToolError):
    """Per-run or sliding-window rate limit exceeded."""


class ToolTimeoutError(ToolError):
    """Tool execution exceeded its timeout."""


class ToolExecutionError(ToolError):
    """Transient or permanent execution failure inside a tool handler."""

    def __init__(self, message: str, *, transient: bool = False) -> None:
        super().__init__(message)
        self.transient = transient


class ApprovalRequiredError(ToolError):
    """send_digest was called without a valid human approval."""


class PolicyDeniedError(ToolError):
    """send_digest was called without a passing policy decision."""
