from __future__ import annotations

from app.models.schemas import SpecDraft, ValidationResult
from app.tools.catalogue import TOOL_CATALOGUE


class SpecValidator:
    """Validates the non-LLM parts of an Agent Spec.

    Production code also checks source reachability, policy and cost. This
    skeleton checks the schema-level invariants used by the UI and tests.
    """

    def validate(self, spec: SpecDraft) -> ValidationResult:
        errors: list[str] = []
        if not spec.name.strip():
            errors.append("name is required")
        if not spec.prompt.strip():
            errors.append("prompt is required")
        if len(spec.tools) == 0:
            errors.append("at least one tool is required")
        for tool in spec.tools:
            if tool not in TOOL_CATALOGUE:
                errors.append(f"unknown tool: {tool}")
        if not (0 <= spec.autonomy_level <= 2):
            errors.append("autonomy_level must be 0, 1 or 2")
        if len(spec.schedule.split()) != 5:
            errors.append("schedule must be a 5-field cron expression")
        return ValidationResult(valid=not errors, errors=errors)
