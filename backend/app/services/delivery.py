from __future__ import annotations

import copy
import hashlib
import json
import threading
import time
from dataclasses import asdict, dataclass
from datetime import timedelta
from typing import Any
from uuid import uuid4

from app.models.schemas import Approval, ToolName
from app.services.clock import ensure_utc, utcnow
from app.services.policy import MAX_RUN_COST_USD, PolicyEngine
from app.tools.errors import (
    ApprovalRequiredError,
    PolicyDeniedError,
    ToolError,
    ToolExecutionError,
    ToolTimeoutError,
)

APPROVAL_TTL_HOURS = 24
DELIVERY_MAX_ATTEMPTS = 3


class ApprovalNotFoundError(KeyError):
    """Approval ID does not exist."""


class ApprovalStateError(ValueError):
    """Approval is not in a state that allows the requested transition."""


def fingerprint(context: dict, preview: str) -> str:
    payload = json.dumps([context, preview], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def check_binding(approval: Approval, context: dict) -> None:
    if (not context.get("spec_id") or not context.get("spec_version")
            or not context.get("trace_id") or not context.get("digest")
            or context.get("run_id") != approval.run_id
            or context.get("recipient") != approval.recipient
            or context.get("recipients") != [approval.recipient]
            or approval.content_hash != fingerprint(context, approval.preview)):
        raise ApprovalStateError("审批内容、版本或收件人不匹配")


class ApprovalService:
    """Single-use approval records with a 24 hour preview expiry."""

    def __init__(
        self,
        *,
        ttl_hours: int = APPROVAL_TTL_HOURS,
        audit: Any | None = None,
        now: Any | None = None,
    ) -> None:
        self.ttl_hours = ttl_hours
        self.audit = audit
        self._now = now or utcnow
        self._approvals: dict[str, Approval] = {}
        self._contexts: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def _audit(self, approval: Approval, event: str, **fields: Any) -> None:
        if self.audit is None:
            return
        trace_id = self._contexts.get(approval.id, {}).get("trace_id") or approval.run_id
        if trace_id:
            self.audit.emit(trace_id, event, approval_id=approval.id, run_id=approval.run_id, **fields)

    def _expire_locked(self, approval: Approval) -> Approval:
        if (
            approval.status == "pending"
            and approval.expires_at is not None
            and ensure_utc(approval.expires_at) <= ensure_utc(self._now())
        ):
            approval.status = "expired"
        return approval

    def create(
        self,
        *,
        run_id: str,
        preview: str = "",
        recipient: str = "owner",
        policy_reason: str = "",
        ttl_hours: int | None = None,
        context: dict[str, Any] | None = None,
        approval_id: str | None = None,
    ) -> Approval:
        now = ensure_utc(self._now())
        expires_at = now + timedelta(hours=self.ttl_hours if ttl_hours is None else ttl_hours)
        approval = Approval(
            id=approval_id or str(uuid4()),
            run_id=run_id,
            status="pending",
            content_hash=fingerprint(context or {}, preview),
            preview=preview,
            recipient=recipient,
            policy_reason=policy_reason,
            expires_at=expires_at,
        )
        with self._lock:
            self._approvals[approval.id] = approval
            self._contexts[approval.id] = copy.deepcopy(context or {})
        self._audit(
            approval,
            "approval.created",
            recipient=recipient,
            policy_reason=policy_reason,
            expires_at=expires_at.isoformat(),
        )
        return approval.model_copy(deep=True)

    def _raw(self, approval_id: str) -> Approval:
        approval = self._approvals.get(approval_id)
        if approval is None:
            raise ApprovalNotFoundError(f"approval not found: {approval_id}")
        return self._expire_locked(approval)

    def get(self, approval_id: str) -> Approval:
        with self._lock:
            approval = self._raw(approval_id)
            return approval.model_copy(deep=True)

    def find(self, approval_id: str) -> Approval | None:
        with self._lock:
            if approval_id not in self._approvals:
                return None
            return self._raw(approval_id).model_copy(deep=True)

    def list(self) -> list[Approval]:
        with self._lock:
            return [
                self._raw(approval.id).model_copy(deep=True)
                for approval in self._approvals.values()
            ]

    def context_for(self, approval_id: str) -> dict[str, Any]:
        with self._lock:
            if approval_id not in self._approvals:
                raise ApprovalNotFoundError(f"approval not found: {approval_id}")
            return copy.deepcopy(self._contexts.get(approval_id, {}))

    def refresh_expiry(self) -> list[Approval]:
        with self._lock:
            refreshed = [self._raw(approval.id) for approval in self._approvals.values()]
            return [approval.model_copy(deep=True) for approval in refreshed]

    def cancel(self, approval_id: str) -> None:
        with self._lock:
            approval = self._raw(approval_id)
            if approval.status != "pending":
                raise ApprovalStateError("approval is no longer pending")
            approval.status = "cancelled"
        self._audit(approval, "approval.cancelled")

    def approve(self, approval_id: str) -> Approval:
        with self._lock:
            approval = self._raw(approval_id)
            if approval.status == "expired":
                raise ApprovalStateError("approval has expired")
            if approval.status != "pending":
                raise ApprovalStateError(f"approval is {approval.status}")
            approval.status = "approved"
            result = approval.model_copy(deep=True)
        self._audit(result, "approval.approved")
        return result

    def auto_approve(self, approval_id: str, *, reason: str = "L2 owner-only policy") -> Approval:
        with self._lock:
            approval = self._raw(approval_id)
            if approval.status == "expired":
                raise ApprovalStateError("approval has expired")
            if approval.status != "pending":
                raise ApprovalStateError(f"approval is {approval.status}")
            approval.status = "approved"
            result = approval.model_copy(deep=True)
        self._audit(result, "approval.auto_approved", reason=reason)
        return result

    def reject(self, approval_id: str) -> Approval:
        with self._lock:
            approval = self._raw(approval_id)
            if approval.status in ("expired", "rejected"):
                raise ApprovalStateError(f"approval is {approval.status}")
            if approval.used_at is not None:
                raise ApprovalStateError("approval has already been used")
            if approval.status == "delivery_failed":
                raise ApprovalStateError("approval delivery already failed")
            approval.status = "rejected"
            result = approval.model_copy(deep=True)
        self._audit(result, "approval.rejected")
        return result

    def consume(self, approval_id: str) -> Approval:
        """Mark an approved approval as used, before any outbound call."""

        with self._lock:
            approval = self._raw(approval_id)
            if approval.status == "expired":
                raise ApprovalStateError("approval has expired")
            if approval.status == "rejected":
                raise ApprovalStateError("approval was rejected")
            if approval.status == "delivery_failed":
                raise ApprovalStateError("approval delivery already failed")
            if approval.status != "approved":
                raise ApprovalStateError(f"approval is not approved (status={approval.status})")
            if approval.used_at is not None:
                raise ApprovalStateError("approval has already been used")
            now = ensure_utc(self._now())
            approval.used_at = now
            result = approval.model_copy(deep=True)
        self._audit(result, "approval.used", used_at=result.used_at.isoformat() if result.used_at else None)
        return result

    def mark_delivery_failed(self, approval_id: str, reason: str) -> Approval:
        with self._lock:
            approval = self._raw(approval_id)
            approval.status = "delivery_failed"
            result = approval.model_copy(deep=True)
        self._audit(result, "approval.delivery_failed", reason=reason)
        return result


@dataclass
class DeliveryResult:
    success: bool
    status: str
    approval_id: str
    attempts: int = 0
    receipt: dict[str, Any] | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DeliveryService:
    """Exactly-once outbound delivery after Policy Engine approval.

    The Policy Engine is always consulted again immediately before delivery,
    and the approval is consumed before the outbound call. Transient failures
    are retried at most ``max_attempts`` times (3 total attempts); exhausted
    deliveries become ``delivery_failed`` and are never reported as delivered.
    """

    def __init__(
        self,
        *,
        gateway: Any,
        policy: PolicyEngine | None = None,
        approvals: ApprovalService | None = None,
        audit: Any | None = None,
        cost_ledger: Any | None = None,
        trace_store: Any | None = None,
        now: Any | None = None,
        max_attempts: int = DELIVERY_MAX_ATTEMPTS,
        retry_delay_seconds: float = 0.0,
        sleep: Any = time.sleep,
    ) -> None:
        self.gateway = gateway
        self.policy = policy or PolicyEngine()
        self.approvals = approvals or ApprovalService(audit=audit, now=now)
        self.audit = audit
        self.cost_ledger = cost_ledger
        self.trace_store = trace_store
        self._now = now or utcnow
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds
        self._sleep = sleep

    def _audit(self, trace_id: str | None, event: str, **fields: Any) -> None:
        if self.audit is not None and trace_id:
            self.audit.emit(trace_id, event, **fields)

    def deliver(self, approval_id: str) -> DeliveryResult:
        approval = self.approvals.get(approval_id)
        context = self.approvals.context_for(approval_id)
        trace_id = context.get("trace_id")
        if approval.status == "expired":
            self._audit(trace_id, "delivery.denied", approval_id=approval_id, reason="approval expired")
            raise ApprovalStateError("approval has expired")
        if approval.status == "rejected":
            self._audit(trace_id, "delivery.denied", approval_id=approval_id, reason="approval rejected")
            raise ApprovalStateError("approval was rejected")
        if approval.status == "delivery_failed":
            raise ApprovalStateError("approval delivery already failed")
        if approval.used_at is not None:
            raise ApprovalStateError("approval has already been used")
        if approval.status != "approved":
            raise ApprovalStateError(f"approval is not approved (status={approval.status})")

        check_binding(approval, context)
        digest = context.get("digest")
        if digest is None:
            digest = approval.preview
        recipient = approval.recipient or context.get("recipient", "owner")
        recipients = context.get("recipients") or [recipient]
        decision = self.policy.check(
            autonomy_level=int(context.get("autonomy_level", 0)),
            recipient=recipient,
            owner_only=bool(context.get("owner_only", True)),
            blocked_domains=context.get("blocked_domains"),
            content=str(digest),
            source_domains=context.get("source_domains"),
            estimated_cost_usd=float(
                context.get("estimated_total_cost_usd", context.get("cost_usd", 0.0))
            ),
            max_cost_usd=float(context.get("max_cost_usd", MAX_RUN_COST_USD)),
            degraded=bool(context.get("degraded", False)),
            prior_clean_runs=context.get("prior_clean_runs"),
        )
        if not decision.allowed:
            self._audit(
                trace_id,
                "delivery.denied",
                approval_id=approval_id,
                reason=decision.reason,
                violations=decision.violations,
            )
            return DeliveryResult(
                success=False,
                status="denied",
                approval_id=approval_id,
                attempts=0,
                error=decision.reason,
            )

        digest_to_send = decision.masked_content if decision.masked_content is not None else str(digest)
        if digest_to_send != approval.preview:
            raise ApprovalStateError("投递内容与审批预览不匹配")
        consumed = self.approvals.consume(approval_id)
        payload: dict[str, Any] = {"digest": digest_to_send, "recipients": recipients}
        if context.get("subject"):
            payload["subject"] = context["subject"]

        last_error = "delivery failed"
        attempts = 0
        for attempt in range(1, self.max_attempts + 1):
            attempts = attempt
            try:
                result = self.gateway.call(
                    ToolName.SEND_DIGEST,
                    payload,
                    trace_id=trace_id,
                    allowed_domains=context.get("allowed_domains"),
                    blocked_domains=context.get("blocked_domains"),
                    approval=consumed,
                    policy_decision=decision,
                    spec_version=context.get("spec_version"),
                    approval_consumed=True,
                )
                receipt = result.get("observation")
                if not isinstance(receipt, dict):
                    receipt = {"receipt": receipt}
                self._audit(
                    trace_id,
                    "delivery.sent",
                    approval_id=approval_id,
                    attempts=attempts,
                    message_id=receipt.get("message_id"),
                    recipients=recipients,
                    cost_usd=result.get("cost_usd", 0.0),
                )
                if self.trace_store is not None and trace_id:
                    self.trace_store.update(
                        trace_id,
                        delivery={
                            "approval_id": approval_id,
                            "status": "sent",
                            "attempts": attempts,
                            "receipt": receipt,
                            "cost_usd": result.get("cost_usd", 0.0),
                        },
                    )
                return DeliveryResult(
                    success=True,
                    status="sent",
                    approval_id=approval_id,
                    attempts=attempts,
                    receipt=receipt,
                )
            except (ToolExecutionError, ToolTimeoutError) as exc:
                last_error = str(exc)
                transient = isinstance(exc, ToolTimeoutError) or getattr(exc, "transient", False)
                self._audit(
                    trace_id,
                    "delivery.attempt_failed",
                    approval_id=approval_id,
                    attempt=attempt,
                    error=last_error,
                    transient=transient,
                )
                if not transient:
                    break
                if attempt < self.max_attempts and self.retry_delay_seconds > 0:
                    self._sleep(self.retry_delay_seconds)
            except (ApprovalRequiredError, PolicyDeniedError, ToolError) as exc:
                last_error = str(exc)
                self._audit(
                    trace_id,
                    "delivery.attempt_failed",
                    approval_id=approval_id,
                    attempt=attempt,
                    error=last_error,
                    transient=False,
                )
                break

        self.approvals.mark_delivery_failed(approval_id, last_error)
        self._audit(
            trace_id,
            "delivery.failed",
            approval_id=approval_id,
            attempts=attempts,
            error=last_error,
        )
        if self.trace_store is not None and trace_id:
            self.trace_store.update(
                trace_id,
                delivery={
                    "approval_id": approval_id,
                    "status": "delivery_failed",
                    "attempts": attempts,
                    "error": last_error,
                },
            )
        return DeliveryResult(
            success=False,
            status="delivery_failed",
            approval_id=approval_id,
            attempts=attempts,
            error=last_error,
        )
