from app.models.schemas import RunState, ToolName
from app.services.clock import ensure_utc
from app.tools.gateway import TOOL_COSTS_USD

MONTHLY_LIMIT = 3.0


def monthly(orchestrator, runs, now):
    month = ensure_utc(now).strftime("%Y-%m")
    spent = round(
        sum(
            item["amount_usd"]
            for item in orchestrator.cost_ledger.all_entries()
            if item["at"].startswith(month)
        ),
        6,
    )
    reserved = round(
        sum(
            TOOL_COSTS_USD[ToolName.SEND_DIGEST]
            for run in runs.values()
            if run.state == RunState.AWAITING_APPROVAL
        ),
        6,
    )
    return {
        "month": month,
        "spent": spent,
        "reserved": reserved,
        "limit": MONTHLY_LIMIT,
        "warning": round(spent + reserved, 6) >= round(MONTHLY_LIMIT * 0.8, 6),
        "remaining": max(0, round(MONTHLY_LIMIT - spent - reserved, 6)),
    }
