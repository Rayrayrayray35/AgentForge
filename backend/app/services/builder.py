from __future__ import annotations

from typing import ClassVar

from app.models.schemas import SpecDraft, ToolName


class BuilderAgent:
    """Drafts a spec from natural language.

    Production implementation calls a model through a provider adapter. This
    deterministic fallback keeps the API and UI testable without a model key,
    and it never invents a tool outside the closed catalogue.
    """

    _KEYWORDS: ClassVar[list[tuple[tuple[str, ...], list[ToolName]]]] = [
        (("rss", "feed", "atom"), [ToolName.READ_FEED]),
        (("pdf", "document", "report", "file"), [ToolName.PARSE_DOCUMENT]),
    ]

    def draft(self, prompt: str) -> SpecDraft:
        text = prompt.strip()
        name = text[:48] if text else "Untitled briefing"

        tools: list[ToolName] = [ToolName.SEARCH_WEB, ToolName.FETCH_PAGE]
        for keywords, extra in self._KEYWORDS:
            if any(word in text.lower() for word in keywords):
                tools.extend(extra)
        tools.extend([ToolName.DIFF_SNAPSHOT, ToolName.SEND_DIGEST])

        # Keep the order stable and remove duplicates.
        unique_tools = list(dict.fromkeys(tools))
        return SpecDraft(
            name=name,
            prompt=text or "Describe a recurring briefing.",
            schedule="0 8 * * *",
            tools=unique_tools,
            autonomy_level=1,
        )
