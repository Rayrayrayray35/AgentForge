from __future__ import annotations

import re
from typing import ClassVar, Protocol

from app.models.schemas import SpecDraft, ToolName


class DraftProvider(Protocol):
    def draft(self, prompt: str) -> SpecDraft: ...


def schedule_for(text: str) -> str:
    """Extract a conservative subset of weekly/daily schedules in UTC."""
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    weekly = re.search(r"(?:每周|星期|周)([一二三四五六日天])", text)
    day = next((str(i + 1) for i, d in enumerate(days) if d in text.lower()), "*")
    if weekly:
        day = str("一二三四五六日天".index(weekly[1]) % 7 + 1) if weekly[1] != "天" else "7"
    if "工作日" in text or "weekday" in text.lower():
        day = "1-5"
    clock = re.search(
        r"(?<![0-9])([0-9]{1,2})(?:[:：]([0-9]{2})|点(?:([0-9]{1,2})分)?|\s*(?:am|pm))",
        text,
        re.IGNORECASE,
    )
    hour, minute = 8, 0
    if clock:
        hour = int(clock[1])
        minute = int(clock[2] or clock[3] or 0)
        if hour < 12 and re.search(r"下午|晚上|\bpm\b|\dpm", text, re.IGNORECASE):
            hour += 12
        if hour == 12 and re.search(r"凌晨|\bam\b|\dam", text, re.IGNORECASE):
            hour = 0
    if hour > 23 or minute > 59:
        raise ValueError("请检查时间，小时范围为 0–23，分钟范围为 0–59")
    if "北京时间" in text:
        if hour < 8:
            day = "0-4" if day == "1-5" else str(int(day) - 1) if day.isdigit() else day
        hour = (hour - 8) % 24
    return f"{minute} {hour} * * {day}"


class BuilderAgent:
    """Drafts a spec from natural language.

    Production implementation calls a model through a provider adapter. This
    deterministic fallback keeps the API and UI testable without a model key,
    and it never invents a tool outside the closed catalogue.
    """

    _KEYWORDS: ClassVar[list[tuple[tuple[str, ...], list[ToolName]]]] = [
        (("rss", "feed", "atom"), [ToolName.READ_FEED]),
        (("pdf", "document", "report", "file", "文档", "报告"), [ToolName.PARSE_DOCUMENT]),
    ]

    def __init__(self, provider: DraftProvider | None = None):
        self.provider = provider

    def draft(self, prompt: str) -> SpecDraft:
        text = prompt.strip()
        if self.provider:
            try:
                return SpecDraft.model_validate(self.provider.draft(text))
            except (TimeoutError, ConnectionError, ValueError):
                pass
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
            schedule=schedule_for(text),
            tools=unique_tools,
            autonomy_level=1,
        )
