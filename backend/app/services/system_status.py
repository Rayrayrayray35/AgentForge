from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any

from app.models.schemas import RunState
from app.services.budget import monthly
from app.services.clock import ensure_utc, utcnow

RETRYABLE_STATES = {
    RunState.FAILED,
    RunState.DELIVERY_FAILED,
    RunState.BUDGET_STOPPED,
    RunState.EXPIRED,
}
FAILED_STATES = {
    RunState.FAILED,
    RunState.DELIVERY_FAILED,
    RunState.BUDGET_STOPPED,
    RunState.EXPIRED,
    RunState.REJECTED,
    RunState.CANCELLED,
}


def classify_error(error: str | None) -> str:
    if not error:
        return "none"
    low = error.lower()
    if "budget" in low or "cost" in low or "预算" in error:
        return "budget"
    if "timeout" in low or "timed out" in low or "超时" in error:
        return "timeout"
    if "rate limit" in low or "too many" in low or "429" in low:
        return "rate_limit"
    if "ssrf" in low or "blocked domain" in low or "security" in low or "安全" in error:
        return "security"
    if "approval" in low or "审批" in error:
        return "approval"
    if "delivery" in low or "投递" in error:
        return "delivery"
    if "spec" in low or "version" in low:
        return "spec"
    if "interrupted" in low or "worker" in low:
        return "runtime"
    return "other"


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    try:
        return ensure_utc(value).isoformat()
    except (TypeError, ValueError):
        return str(value)


def build_notifications(
    rt: Any,
    budget: dict[str, Any],
    now: Any,
) -> list[dict[str, Any]]:
    notifications: list[dict[str, Any]] = []
    now = ensure_utc(now)

    for run in rt.runs.values():
        if run.state == RunState.AWAITING_APPROVAL and run.approval_id:
            approval = rt.approvals.find(run.approval_id)
            if approval is not None and approval.status == "pending":
                expires_at = approval.expires_at
                expiring = bool(
                    expires_at is not None
                    and ensure_utc(expires_at) - now <= timedelta(hours=2)
                )
                notifications.append(
                    {
                        "id": f"approval:{approval.id}",
                        "type": "approval_expiring" if expiring else "approval_pending",
                        "level": "warning" if expiring else "info",
                        "title": "审批即将过期" if expiring else "有新的待审批运行",
                        "message": (
                            f"运行 {run.id[:8]} 等待审批；"
                            f"截止 {ensure_utc(expires_at):%Y-%m-%d %H:%M} UTC"
                            if expires_at else f"运行 {run.id[:8]} 等待审批"
                        ),
                        "run_id": run.id,
                        "approval_id": approval.id,
                        "created_at": _iso(now),
                    }
                )

    error_runs = sorted(
        (run for run in rt.runs.values() if run.error and run.state in RETRYABLE_STATES),
        key=lambda r: ensure_utc(r.finished_at or r.started_at or now),
        reverse=True,
    )[:8]
    for run in error_runs:
        notifications.append(
            {
                "id": f"run:{run.id}",
                "type": "run_failed",
                "level": "error",
                "title": {
                    RunState.FAILED: "运行失败",
                    RunState.DELIVERY_FAILED: "模拟投递失败",
                    RunState.BUDGET_STOPPED: "已达到预算上限",
                    RunState.EXPIRED: "审批已过期",
                }.get(run.state, "运行异常"),
                "message": f"{run.id[:8]}：{run.error}",
                "run_id": run.id,
                "category": classify_error(run.error),
                "created_at": _iso(run.finished_at or run.started_at or now),
            }
        )

    if budget.get("warning"):
        notifications.append(
            {
                "id": f"budget:{budget.get('month')}",
                "type": "budget_warning",
                "level": "warning" if budget.get("remaining", 0) > 0 else "error",
                "title": "本月预算接近或达到上限",
                "message": (
                    f"已用 ${budget.get('spent', 0):.4f}，"
                    f"待批预留 ${budget.get('reserved', 0):.4f}，"
                    f"剩余 ${budget.get('remaining', 0):.4f}"
                ),
                "created_at": _iso(now),
            }
        )

    if rt.schedule_enabled:
        last_tick = ensure_utc(rt.last_tick) if rt.last_tick else None
        if last_tick is None or now - last_tick > timedelta(minutes=2):
            notifications.append(
                {
                    "id": "scheduler:missed",
                    "type": "scheduler_missed",
                    "level": "warning",
                    "title": "调度器可能错过定时槽位",
                    "message": (
                        "程序可能刚刚恢复或长时间未 tick；错过的槽位不会自动补跑，"
                        "可查看运行记录后手动重试。"
                    ),
                    "created_at": _iso(now),
                }
            )

    return notifications


def build_overview(rt: Any, store: Any | None = None) -> dict[str, Any]:
    now = utcnow()
    states = Counter(run.state.value for run in rt.runs.values())
    delivered = states.get(RunState.DELIVERED.value, 0)
    failed = sum(states.get(state.value, 0) for state in FAILED_STATES)
    terminal = delivered + failed
    success_rate = round(delivered / terminal, 4) if terminal else None

    recent_errors = []
    for run in sorted(
        (item for item in rt.runs.values() if item.error and item.state in RETRYABLE_STATES),
        key=lambda r: ensure_utc(r.finished_at or r.started_at or now),
        reverse=True,
    )[:10]:
        recent_errors.append(
            {
                "run_id": run.id,
                "spec_id": run.spec_id,
                "spec_version": run.spec_version,
                "state": run.state.value,
                "error": run.error,
                "category": classify_error(run.error),
                "finished_at": _iso(run.finished_at),
                "retryable": run.state in RETRYABLE_STATES,
            }
        )

    budget = monthly(rt.orchestrator, rt.runs, now)
    database: dict[str, Any] = {
        "status": "ok",
        "path": str(getattr(store, "path", "")) if store is not None else "",
        "size_bytes": 0,
    }
    if store is not None:
        try:
            store.db.execute("SELECT 1").fetchone()
            path = getattr(store, "path", None)
            database["size_bytes"] = path.stat().st_size if path and path.exists() else 0
        except Exception as exc:  # noqa: BLE001 - surfaced in health panel
            database["status"] = "error"
            database["error"] = str(exc)

    last_tick = ensure_utc(rt.last_tick) if rt.last_tick else None
    scheduler = {
        "enabled": rt.schedule_enabled,
        "last_tick": _iso(last_tick),
        "error": rt.scheduler_error,
        "missed": bool(
            rt.schedule_enabled
            and (last_tick is None or now - last_tick > timedelta(minutes=2))
        ),
    }
    backups = store.list_backups() if store is not None else []
    return {
        "generated_at": _iso(now),
        "database": database,
        "scheduler": scheduler,
        "runs": {
            "total": len(rt.runs),
            "delivered": delivered,
            "failed": failed,
            "awaiting_approval": states.get(RunState.AWAITING_APPROVAL.value, 0),
            "by_state": dict(sorted(states.items())),
            "success_rate": success_rate,
        },
        "budget": budget,
        "recent_errors": recent_errors,
        "notifications": build_notifications(rt, budget, now)[:30],
        "backups": backups[:20],
    }
