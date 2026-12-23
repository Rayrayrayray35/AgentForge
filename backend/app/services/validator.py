from app.models.schemas import SpecDraft, ToolName, ValidationResult
from app.services.policy import MAX_RUN_COST_USD
from app.services.scheduler import parse_cron
from app.tools.catalogue import TOOL_CATALOGUE
from app.tools.gateway import TOOL_COSTS_USD


class SpecValidator:
    def validate(self, spec: SpecDraft) -> ValidationResult:
        errors = {}
        for field in ("name", "prompt", "owner_id"):
            if not getattr(spec, field).strip():
                errors[field] = f"{field} 不能为空"
        if not spec.tools or ToolName.SEND_DIGEST not in spec.tools:
            errors["tools"] = "tools 需要简报投递工具"
        elif len(set(spec.tools)) != len(spec.tools):
            errors["tools"] = "tools 不可重复"
        elif any(t not in TOOL_CATALOGUE for t in spec.tools):
            errors["tools"] = "tools 存在未授权工具"
        elif not set(spec.tools).difference({ToolName.SEND_DIGEST, ToolName.DIFF_SNAPSHOT}):
            errors["tools"] = "tools 至少需要一种信息来源"
        if not 0 <= spec.autonomy_level <= 2:
            errors["autonomy_level"] = "autonomy_level 只能是 0、1 或 2"
        try:
            parse_cron(spec.schedule)
        except (ValueError, OverflowError):
            errors["schedule"] = "schedule 请检查 Cron 字段及范围"
        estimate = round(sum(TOOL_COSTS_USD.get(t, 0) for t in spec.tools), 6)
        if estimate > MAX_RUN_COST_USD:
            errors["tools"] = "tools 预估费用超过单次预算"
        return ValidationResult(
            valid=not errors,
            errors=list(errors.values()),
            field_errors=errors,
            estimated_cost_usd=estimate,
        )
