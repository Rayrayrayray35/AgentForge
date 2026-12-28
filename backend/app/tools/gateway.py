from __future__ import annotations

import difflib
import hashlib
import json
import re
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlsplit

from app.models.schemas import ToolName
from app.services.clock import ensure_utc, utcnow
from app.tools.catalogue import TOOL_CATALOGUE
from app.tools.errors import (
    ApprovalRequiredError,
    PolicyDeniedError,
    ToolNotAllowedError,
    ToolRateLimitError,
    ToolSecurityError,
    ToolTimeoutError,
    ToolValidationError,
)
from app.tools.news import FEEDS, NewsCollector
from app.tools.ssrf import SSRFGuard, validate_link

Handler = Callable[[dict[str, Any]], Any]

MAX_TOTAL_TOOL_CALLS = 6

TOOL_COSTS_USD: dict[ToolName, float] = {
    ToolName.SEARCH_WEB: 0.02,
    ToolName.FETCH_PAGE: 0.02,
    ToolName.READ_FEED: 0.01,
    ToolName.PARSE_DOCUMENT: 0.005,
    ToolName.DIFF_SNAPSHOT: 0.0,
    ToolName.SEND_DIGEST: 0.005,
}

_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class SlidingWindowRateLimiter:
    def __init__(
        self,
        max_calls: int = 60,
        window_seconds: float = 60.0,
        now: Callable[[], float] | None = None,
    ) -> None:
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self._now = now or time.monotonic
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = self._now()
        with self._lock:
            hits = self._hits[key]
            cutoff = now - self.window_seconds
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.max_calls:
                raise ToolRateLimitError(f"rate limit exceeded for {key}")
            hits.append(now)


def _require_str(args: dict[str, Any], name: str, *, max_len: int, required: bool = True) -> str | None:
    value = args.get(name)
    if value is None:
        if required:
            raise ToolValidationError(f"{name} is required")
        return None
    if not isinstance(value, str):
        raise ToolValidationError(f"{name} must be a string")
    text = value.strip()
    if not text:
        raise ToolValidationError(f"{name} must not be empty")
    if len(text) > max_len:
        raise ToolValidationError(f"{name} exceeds {max_len} characters")
    return text


def _optional_int(
    args: dict[str, Any], name: str, *, minimum: int, maximum: int, default: int
) -> int:
    value = args.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolValidationError(f"{name} must be an integer")
    if not (minimum <= value <= maximum):
        raise ToolValidationError(f"{name} must be between {minimum} and {maximum}")
    return value


def _ensure_known_args(args: dict[str, Any], allowed: set[str], tool: ToolName) -> None:
    if not isinstance(args, dict):
        raise ToolValidationError("args must be an object")
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise ToolValidationError(f"unknown arguments for {tool.value}: {', '.join(unknown)}")


def _validate_domain(domain: str) -> str:
    value = domain.strip().lower().rstrip(".")
    if not _DOMAIN_RE.fullmatch(value):
        raise ToolValidationError(f"invalid domain: {domain}")
    return value


def _validate_recipient(recipient: str) -> str:
    value = recipient.strip()
    if value.lower() in {"owner", "me", "self"}:
        return "owner"
    if not _EMAIL_RE.fullmatch(value):
        raise ToolValidationError(f"invalid recipient: {recipient}")
    return value


def _canonical_snapshot(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


class ToolGateway:
    """Typed tool gateway.

    No generic HTTP or code execution is exposed. Each tool has declared
    arguments, per-run limits, an allowlist and a timeout. Network tools are
    validated by the SSRF guard. ``send_digest`` requires both an explicit
    approved approval and a passing policy decision.
    """

    def __init__(
        self,
        *,
        ssrf_guard: SSRFGuard | None = None,
        resolver: Callable[[str], list[str]] | None = None,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        max_tool_calls: int = MAX_TOTAL_TOOL_CALLS,
        rate_limit: int = 60,
        rate_window_seconds: float = 60.0,
        timeout_seconds: float = 5.0,
        handlers: dict[ToolName | str, Handler] | None = None,
        audit: Any | None = None,
        cost_ledger: Any | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._builtin_only = ssrf_guard is None and resolver is None and not handlers
        self.ssrf_guard = ssrf_guard or SSRFGuard(
            resolver=resolver,
            allowed_domains=allowed_domains,
            blocked_domains=blocked_domains,
        )
        self.allowed_domains = (
            list(allowed_domains)
            if allowed_domains is not None
            else self.ssrf_guard.allowed_domains
        )
        self.blocked_domains = (
            list(blocked_domains)
            if blocked_domains is not None
            else self.ssrf_guard.blocked_domains
        )
        self.max_tool_calls = max_tool_calls
        self.timeout_seconds = timeout_seconds
        self.rate_limiter = SlidingWindowRateLimiter(rate_limit, rate_window_seconds)
        self.audit = audit
        self.cost_ledger = cost_ledger
        self._now = now or utcnow
        self._handlers: dict[ToolName, Handler] = {
            ToolName.SEARCH_WEB: self._default_search_web,
            ToolName.FETCH_PAGE: self._default_fetch_page,
            ToolName.READ_FEED: self._default_read_feed,
            ToolName.PARSE_DOCUMENT: self._default_parse_document,
            ToolName.DIFF_SNAPSHOT: self._default_diff_snapshot,
            ToolName.SEND_DIGEST: self._default_send_digest,
        }
        for key, handler in (handlers or {}).items():
            tool = key if isinstance(key, ToolName) else ToolName(key)
            if tool not in TOOL_CATALOGUE:
                raise ToolNotAllowedError(f"tool is not in the closed catalogue: {key}")
            self._handlers[tool] = handler
        self.calls: list[dict[str, Any]] = []
        self._counts: dict[str, dict[ToolName, int]] = defaultdict(lambda: defaultdict(int))
        self._lock = threading.Lock()

    def begin_run(self, trace_id: str | None = None) -> None:
        """Reset per-run counters for a new trace (or the default bucket)."""

        bucket = trace_id or "__default__"
        with self._lock:
            self._counts.pop(bucket, None)

    def reset_run(self, trace_id: str | None = None) -> None:
        if trace_id is None:
            with self._lock:
                self._counts.clear()
        else:
            self.begin_run(trace_id)

    def calls_for(self, trace_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            return [
                dict(call)
                for call in self.calls
                if trace_id is None or call.get("trace_id") == trace_id
            ]

    def _check_budget(self, bucket: str, tool: ToolName) -> None:
        spec = TOOL_CATALOGUE[tool]
        with self._lock:
            counts = self._counts[bucket]
            total = sum(counts.values())
            if counts[tool] >= spec.max_calls_per_run:
                raise ToolRateLimitError(
                    f"{tool.value} exceeded per-run limit of {spec.max_calls_per_run}"
                )
            if total >= self.max_tool_calls:
                raise ToolRateLimitError(
                    f"run exceeded tool call limit of {self.max_tool_calls}"
                )
            counts[tool] += 1

    def _release_tool_slot(self, bucket: str, tool: ToolName) -> None:
        with self._lock:
            counts = self._counts[bucket]
            if counts[tool] > 0:
                counts[tool] -= 1

    def _audit(self, trace_id: str | None, event: str, **fields: Any) -> None:
        if self.audit is not None and trace_id:
            self.audit.emit(trace_id, event, **fields)

    def _validate(self, tool: ToolName, args: dict[str, Any]) -> dict[str, Any]:
        if tool == ToolName.SEARCH_WEB:
            _ensure_known_args(args, {"query", "domains", "max_results"}, tool)
            query = _require_str(args, "query", max_len=300)
            domains_value = args.get("domains")
            domains: list[str] | None = None
            if domains_value is not None:
                if not isinstance(domains_value, list) or not domains_value:
                    raise ToolValidationError("domains must be a non-empty list")
                if len(domains_value) > 10:
                    raise ToolValidationError("domains supports at most 10 entries")
                domains = [_validate_domain(str(item)) for item in domains_value]
            max_results = _optional_int(args, "max_results", minimum=1, maximum=10, default=5)
            return {"query": query, "domains": domains, "max_results": max_results}

        if tool in (ToolName.FETCH_PAGE, ToolName.READ_FEED):
            if tool == ToolName.FETCH_PAGE:
                _ensure_known_args(args, {"url", "max_bytes"}, tool)
                url = _require_str(args, "url", max_len=2048)
                max_bytes = _optional_int(
                    args, "max_bytes", minimum=1, maximum=5_000_000, default=500_000
                )
                return {"url": url, "max_bytes": max_bytes}
            _ensure_known_args(args, {"url", "limit"}, tool)
            url = _require_str(args, "url", max_len=2048)
            limit = _optional_int(args, "limit", minimum=1, maximum=20, default=5)
            return {"url": url, "limit": limit}

        if tool == ToolName.PARSE_DOCUMENT:
            _ensure_known_args(args, {"document_ref", "content_type", "content"}, tool)
            document_ref = _require_str(args, "document_ref", max_len=500)
            content_type = _require_str(args, "content_type", max_len=100, required=False)
            content = args.get("content")
            if content is not None:
                if not isinstance(content, str):
                    raise ToolValidationError("content must be a string")
                if len(content) > 200_000:
                    raise ToolValidationError("content exceeds 200000 characters")
            return {
                "document_ref": document_ref,
                "content_type": content_type or "text/plain",
                "content": content,
            }

        if tool == ToolName.DIFF_SNAPSHOT:
            _ensure_known_args(args, {"previous", "current", "source_id"}, tool)
            if "previous" not in args or "current" not in args:
                raise ToolValidationError("previous and current are required")
            if args["previous"] is None or args["current"] is None:
                raise ToolValidationError("previous and current must not be null")
            source_id = _require_str(args, "source_id", max_len=200, required=False)
            return {
                "previous": _canonical_snapshot(args["previous"]),
                "current": _canonical_snapshot(args["current"]),
                "source_id": source_id,
            }

        if tool == ToolName.SEND_DIGEST:
            _ensure_known_args(args, {"digest", "recipients", "subject"}, tool)
            digest = _require_str(args, "digest", max_len=50_000)
            recipients_value = args.get("recipients")
            if not isinstance(recipients_value, list) or not recipients_value:
                raise ToolValidationError("recipients must be a non-empty list")
            if len(recipients_value) > 10:
                raise ToolValidationError("recipients supports at most 10 entries")
            recipients = [_validate_recipient(str(item)) for item in recipients_value]
            subject = _require_str(args, "subject", max_len=200, required=False)
            return {"digest": digest, "recipients": recipients, "subject": subject}

        raise ToolNotAllowedError(f"tool is not in the closed catalogue: {tool}")

    def _validate_network(
        self,
        args: dict[str, Any],
        *,
        allowed_domains: list[str] | None,
        blocked_domains: list[str] | None,
    ) -> None:
        allowed = self.allowed_domains if allowed_domains is None else allowed_domains
        blocked = self.blocked_domains if blocked_domains is None else blocked_domains
        self.ssrf_guard.validate_url(
            args["url"],
            allowed_domains=allowed,
            blocked_domains=blocked,
        )

    def _validate_search_domains(
        self,
        domains: list[str] | None,
        *,
        allowed_domains: list[str] | None,
        blocked_domains: list[str] | None,
    ) -> list[str]:
        allowed = self.allowed_domains if allowed_domains is None else allowed_domains
        blocked = self.blocked_domains if blocked_domains is None else blocked_domains
        selected = domains
        if selected is None:
            if allowed:
                selected = [allowed[0].lstrip("*.")]
            else:
                selected = ["example.com"]
        from app.services.policy import domain_matches

        for domain in selected:
            for pattern in blocked or ():
                if domain_matches(domain, pattern):
                    raise ToolSecurityError(f"domain is blocked: {pattern}")
            if allowed and not any(domain_matches(domain, pattern) for pattern in allowed):
                raise ToolSecurityError(f"domain is not in the allowlist: {domain}")
        return selected

    def _check_send_gate(
        self,
        args: dict[str, Any],
        approval: Any,
        policy_decision: Any,
        *,
        approval_consumed: bool = False,
    ) -> Any:
        if approval is None:
            raise ApprovalRequiredError("send_digest requires an approved approval")
        status = _get_field(approval, "status")
        if status != "approved":
            raise ApprovalRequiredError(f"approval is not approved (status={status})")
        if _get_field(approval, "used_at") is not None and not approval_consumed:
            raise ApprovalRequiredError("approval has already been used")
        expires_at = _get_field(approval, "expires_at")
        if expires_at is not None:
            try:
                expires = ensure_utc(expires_at)
            except (TypeError, ValueError) as exc:
                raise ApprovalRequiredError("approval has an invalid expiry") from exc
            if expires <= self._now():
                raise ApprovalRequiredError("approval has expired")
        if policy_decision is None:
            raise PolicyDeniedError("send_digest requires a passing policy decision")
        allowed = _get_field(policy_decision, "allowed")
        if not allowed:
            reason = _get_field(policy_decision, "reason") or "policy denied delivery"
            raise PolicyDeniedError(str(reason))
        return approval

    def _run_handler(self, handler: Handler, args: dict[str, Any], *, timeout=None) -> Any:
        result: dict[str, Any] = {}
        error: dict[str, BaseException] = {}

        def target() -> None:
            try:
                result["value"] = handler(args)
            except BaseException as exc:  # noqa: BLE001 - re-raised on caller thread
                error["exc"] = exc

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        timeout = timeout or self.timeout_seconds
        thread.join(timeout)
        if thread.is_alive():
            raise ToolTimeoutError(f"tool timed out after {timeout}s")
        if "exc" in error:
            raise error["exc"]
        return result.get("value")

    def call(
        self,
        tool: ToolName | str,
        args: dict[str, Any],
        *,
        trace_id: str | None = None,
        allowed_domains: list[str] | None = None,
        blocked_domains: list[str] | None = None,
        approval: Any = None,
        policy_decision: Any = None,
        spec_version: int | None = None,
        approval_consumed: bool = False,
        news: NewsCollector | None = None,
    ) -> dict[str, Any]:
        try:
            resolved = tool if isinstance(tool, ToolName) else ToolName(str(tool))
        except ValueError as exc:
            raise ToolNotAllowedError(f"tool is not in the closed catalogue: {tool}") from exc
        if resolved not in TOOL_CATALOGUE:
            raise ToolNotAllowedError(f"tool is not in the closed catalogue: {resolved}")

        bucket = trace_id or "__default__"
        started = time.perf_counter()
        attempt: dict[str, Any] = {
            "tool": resolved.value,
            "args": args,
            "trace_id": trace_id,
            "status": "requested",
        }
        with self._lock:
            self.calls.append(attempt)

        slot_acquired = False
        try:
            handler = self._handlers[resolved]
            if news and resolved == ToolName.READ_FEED:
                _ensure_known_args(args, {"urls", "limit"}, resolved)
                urls = args.get("urls")
                if not isinstance(urls, list) or not urls or len(urls) > len(FEEDS):
                    raise ToolValidationError("invalid feed list")
                for url in urls:
                    if url not in FEEDS.values():
                        raise ToolSecurityError("unknown feed")
                    validate_link(url, allowed_domains=allowed_domains, blocked_domains=blocked_domains)
                validated = {"urls": urls, "limit": _optional_int(
                    args, "limit", minimum=1, maximum=20, default=5)}
                handler = news.feed
            else:
                validated = self._validate(resolved, args)
            if news and resolved == ToolName.FETCH_PAGE:
                validate_link(validated["url"], allowed_domains=allowed_domains, blocked_domains=blocked_domains)
                handler = news.fetch
            elif not news and resolved in (ToolName.FETCH_PAGE, ToolName.READ_FEED):
                if self._builtin_only:
                    # The built-in simulator never makes a request, even for DNS.
                    validate_link(validated["url"],
                                  allowed_domains=self.allowed_domains if allowed_domains is None else allowed_domains,
                                  blocked_domains=self.blocked_domains if blocked_domains is None else blocked_domains)
                else:
                    self._validate_network(
                        validated, allowed_domains=allowed_domains, blocked_domains=blocked_domains,
                    )
            elif resolved == ToolName.SEARCH_WEB:
                if news:
                    handler = news.search
                validated["domains"] = self._validate_search_domains(
                    validated["domains"],
                    allowed_domains=allowed_domains,
                    blocked_domains=blocked_domains,
                )
            elif resolved == ToolName.SEND_DIGEST:
                self._check_send_gate(
                    validated,
                    approval,
                    policy_decision,
                    approval_consumed=approval_consumed,
                )
                validated["_approval"] = approval

            self._check_budget(bucket, resolved)
            slot_acquired = True
            self.rate_limiter.check(resolved.value)
            extended = news and news.free and resolved == ToolName.SEARCH_WEB and self.timeout_seconds == 5
            observation = self._run_handler(handler, validated, timeout=(55 if news.mode != "free" else 10) if extended else None)
            latency_ms = int((time.perf_counter() - started) * 1000)
            cost = TOOL_COSTS_USD[resolved]
            result = {
                "tool": resolved.value,
                "status": "ok",
                "observation": observation,
                "latency_ms": latency_ms,
                "cost_usd": cost,
                "trace_id": trace_id,
            }
            attempt.update({"status": "ok", "latency_ms": latency_ms, "cost_usd": cost})
            if trace_id and self.cost_ledger is not None and cost > 0:
                self.cost_ledger.record(
                    trace_id,
                    category="tool",
                    amount_usd=cost,
                    tool=resolved.value,
                    spec_version=spec_version,
                )
            self._audit(
                trace_id,
                "tool.called",
                tool=resolved.value,
                status="ok",
                latency_ms=latency_ms,
                cost_usd=cost,
                spec_version=spec_version,
            )
            return result
        except Exception as exc:
            if slot_acquired:
                self._release_tool_slot(bucket, resolved)
            latency_ms = int((time.perf_counter() - started) * 1000)
            status = (
                "blocked"
                if isinstance(exc, (ToolSecurityError, ApprovalRequiredError, PolicyDeniedError))
                else "rate_limited"
                if isinstance(exc, ToolRateLimitError)
                else "timeout"
                if isinstance(exc, ToolTimeoutError)
                else "error"
            )
            attempt.update({"status": status, "latency_ms": latency_ms, "error": str(exc)})
            self._audit(
                trace_id,
                "tool.blocked" if status == "blocked" else "tool.failed",
                tool=resolved.value,
                status=status,
                error=str(exc),
                spec_version=spec_version,
            )
            raise

    def _default_search_web(self, args: dict[str, Any]) -> dict[str, Any]:
        domains = args.get("domains") or ["example.com"]
        max_results = int(args.get("max_results", 5))
        query = str(args["query"])
        slug = quote(query.lower().replace(" ", "-"))[:60]
        results = []
        for index in range(1, min(max_results, 10) + 1):
            domain = domains[(index - 1) % len(domains)]
            results.append(
                {
                    "title": f"{query} result {index}",
                    "url": f"https://{domain}/search/{slug}/{index}",
                    "snippet": f"Deterministic offline result {index} for {query}",
                }
            )
        return {"query": query, "results": results}

    def _default_fetch_page(self, args: dict[str, Any]) -> dict[str, Any]:
        url = str(args["url"])
        host = (urlsplit(url).hostname or "").lower()
        text = f"Fetched content from {url}."
        return {
            "url": url,
            "domain": host,
            "status": 200,
            "title": f"Page on {host}",
            "text": text,
            "chars": len(text),
            "max_bytes": args.get("max_bytes"),
        }

    def _default_read_feed(self, args: dict[str, Any]) -> dict[str, Any]:
        url = str(args["url"])
        limit = int(args.get("limit", 5))
        entries = [
            {
                "id": f"entry-{index}",
                "title": f"Feed entry {index}",
                "url": url,
                "summary": f"Deterministic feed summary {index}",
            }
            for index in range(1, min(limit, 20) + 1)
        ]
        return {"url": url, "entries": entries, "count": len(entries)}

    def _default_parse_document(self, args: dict[str, Any]) -> dict[str, Any]:
        content = args.get("content")
        text = content if content is not None else f"Extracted text from {args['document_ref']}"
        return {
            "document_ref": args["document_ref"],
            "content_type": args.get("content_type", "text/plain"),
            "text": text,
            "chars": len(text),
        }

    def _default_diff_snapshot(self, args: dict[str, Any]) -> dict[str, Any]:
        previous = str(args["previous"])
        current = str(args["current"])
        previous_hash = hashlib.sha256(previous.encode("utf-8")).hexdigest()
        current_hash = hashlib.sha256(current.encode("utf-8")).hexdigest()
        diff_lines = list(
            difflib.unified_diff(
                previous.splitlines(),
                current.splitlines(),
                fromfile="previous",
                tofile="current",
                lineterm="",
            )
        )
        added = [line[1:] for line in diff_lines if line.startswith("+") and not line.startswith("+++")]
        removed = [line[1:] for line in diff_lines if line.startswith("-") and not line.startswith("---")]
        return {
            "source_id": args.get("source_id"),
            "changed": previous_hash != current_hash,
            "added": added,
            "removed": removed,
            "diff": "\n".join(diff_lines[:400]),
            "previous_sha256": previous_hash,
            "current_sha256": current_hash,
        }

    def _default_send_digest(self, args: dict[str, Any]) -> dict[str, Any]:
        approval = args.get("_approval")
        approval_id = _get_field(approval, "id") if approval is not None else None
        digest = str(args["digest"])
        recipients = list(args["recipients"])
        message_id = hashlib.sha256(
            f"{approval_id}:{','.join(recipients)}:{digest}".encode()
        ).hexdigest()[:16]
        return {
            "message_id": message_id,
            "recipients": recipients,
            "subject": args.get("subject"),
            "chars": len(digest),
            "sent_at": self._now().isoformat(),
            "delivery_status": "sent",
        }
