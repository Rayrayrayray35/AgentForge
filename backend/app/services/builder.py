from __future__ import annotations

from app.models.schemas import SpecDraft, ToolName


class BuilderAgent:
    """Drafts a spec from natural language.

    The production implementation calls a model through a provider adapter.
    This skeleton deliberately returns a deterministic fallback so the API and
    UI can be built without a model key.
    """

    def draft(self, prompt: str) -> SpecDraft:
        text = prompt.strip()
        name = text[:48] if text else "Untitled briefing"
        tools = [
            ToolName.SEARCH_WEB,
            ToolName.FETCH_PAGE,
            ToolName.DIFF_SNAPSHOT,
            ToolName.SEND_DIGEST,
        ]
        return SpecDraft(
            name=name,
            prompt=text or "Describe a recurring briefing.",
            schedule="0 8 * * *",
            tools=tools,
            autonomy_level=1,
        )
