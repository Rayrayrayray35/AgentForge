from __future__ import annotations

import re
from typing import ClassVar, Protocol

from app.models.schemas import SpecDraft, ToolName
from app.services.intent import clock_text, infer

OUT_OF_SCOPE_MESSAGE = (
    "AgentForge 只支持周期性信息简报类任务，例如汇总新闻、RSS、报告或文档更新并生成简报；"
    "代码、创作、翻译、交易、出行预订或闲聊类请求不在支持范围内。"
)


class OutOfScopeError(ValueError):
    """The request is outside the recurring-briefing product boundary."""


# Hard out-of-family intents. These are intentionally narrow: a briefing can
# contain words such as "写" or "生成" when it asks for a digest or summary, so
# the object of the action matters more than the verb.
_HARD_OUT_OF_SCOPE: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:写|做|实现|开发|编写|制作|设计|搭建|修复|调试|debug|部署)"
        r".{0,20}(?:代码|程序|脚本|函数|算法|网站|网页|页面|应用|app|游戏|小程序|数据库|"
        r"sql|api|接口|爬虫|系统|插件|简历|作文|论文|文案|诗|小说|故事|邮件|计划书|ppt|海报)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:翻译|润色|改写|校对|解释|解答|解)"
        r".{0,12}(?:这|一下|这段|这篇|句子|文字|文章|论文|问题|方程|数学|英文|中文)"
    ),
    re.compile(
        r"(?:翻译|译成|译为|translate)"
        r".{0,20}(?:中文|英文|日文|法文|德文|韩文|西班牙文|英语|日语|法语|德语|外文|成|为)",
        re.IGNORECASE,
    ),
    re.compile(r"(?:整理|重命名|分类).{0,10}(?:桌面|电脑|磁盘|文件夹|本地文件)"),
    re.compile(
        r"(?:打印|print|扫描|scan|convert|转换)"
        r".{0,12}(?:pdf|文档|文件|图片|图像|格式|this|the|celsius|fahrenheit|温度|单位)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:订|预订|购买|买|转账|付款|支付|预约|取消)"
        r".{0,12}(?:机票|火车票|酒店|餐厅|会议室|订单|航班|车票|房)"
    ),
    re.compile(r"(?:发给|发到|发送到|发邮件给|给.{1,12}发邮件|给.{1,12}转账|给.{1,12}打电话|发微信)"),
    re.compile(r"(?:画|绘制|生成|制作).{0,8}(?:图片|图像|插画|海报|头像|logo|音乐|歌曲|音频|视频)"),
    re.compile(r"(?:每天|每日|每周|每月).{0,8}(?:提醒我|叫我|给我讲个故事|讲一个故事)"),
    re.compile(r"(?:推荐|讲个笑话|讲一个笑话|聊聊天|陪我聊|你好|你是谁|你叫什么|你能做什么)"),
    re.compile(r"(?:天气怎么样|查天气|明天天气|今天天气)"),
    re.compile(r"(?:算一下|计算一下|解方程|解这个|微积分|几何题|作业题)"),
    re.compile(r"(?:删除|清空|格式化|关机|重启).{0,8}(?:文件|数据库|电脑|系统)"),
)

# Positive evidence that this is an information briefing request. Out-of-family
# prompts are refused instead of being turned into a fake draft by the fallback.
_SCOPE_SIGNAL = re.compile(
    r"(?:简报|摘要|汇总|日报|周报|月报|简讯|快报|情报|资讯|新闻|动态|更新|变化|趋势|对比|"
    r"快照|订阅|rss|feed|atom|博客|公告|发布|报告|文档|pdf|网页|文章|来源|引用|出处|监测|追踪|"
    r"跟踪|监控|整理|提炼|提取|总结|digest|brief|roundup|summary|newsletter|monitor|track|"
    r"recap|update|changes|snapshot|sources?|citations?|report|article|blog|announcement|release|news)",
    re.IGNORECASE,
)


def _is_in_scope(prompt: str) -> bool:
    text = prompt.strip()
    if not text:
        return False
    if any(pattern.search(text) for pattern in _HARD_OUT_OF_SCOPE):
        return False
    return bool(_SCOPE_SIGNAL.search(text))


class DraftProvider(Protocol):
    def draft(self, prompt: str) -> SpecDraft: ...


def schedule_for(text: str, *, beijing: bool = False) -> str:
    """Extract a conservative subset of monthly/weekly/daily schedules in UTC."""
    text = clock_text(text)
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    monthly = re.search(r"每月\s*(\d{1,2})\s*[日号]", text)
    weekly = re.search(r"(?:每周|星期|周)([一二三四五六日天])", text)
    day = next((str(i + 1) for i, d in enumerate(days) if d in text.lower()), "*")
    is_monthly = monthly is not None
    if monthly:
        day_number = int(monthly[1])
        if not 1 <= day_number <= 31:
            raise ValueError("请检查日期，每月日期范围为 1–31")
        day = str(day_number)
    elif weekly:
        day = str("一二三四五六日天".index(weekly[1]) % 7 + 1) if weekly[1] != "天" else "7"
    if not is_monthly and ("工作日" in text or "weekday" in text.lower()):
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
    if "北京时间" in text or (beijing and not re.search(r"UTC|GMT|世界时", text, re.IGNORECASE)):
        if hour < 8:
            if is_monthly:
                if day.isdigit():
                    if int(day) == 1:
                        raise ValueError("每月1日北京时间凌晨会跨月，请改用 08:00 或之后")
                    if int(day) > 28:
                        raise ValueError("月末凌晨跨日后可能在短月误执行，请改用北京时间 08:00 或之后")
                    day = str(int(day) - 1)
            else:
                day = "0-4" if day == "1-5" else str(int(day) - 1) if day.isdigit() else day
        hour = (hour - 8) % 24
    if is_monthly:
        return f"{minute} {hour} {day} * *"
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

    def draft(self, prompt: str, *, beijing: bool = False) -> SpecDraft:
        text = prompt.strip()
        if not _is_in_scope(text):
            raise OutOfScopeError(OUT_OF_SCOPE_MESSAGE)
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
        hints = infer(text)
        topic = hints.get("news_query")
        if topic:
            name = topic + (
                "周报"
                if "每周" in text
                else "月报"
                if "每月" in text
                else "早报"
                if re.search("早上|上午|早晨", text)
                else "简报"
            )
        if hints.get("news_mode") == "online" and ToolName.READ_FEED not in unique_tools:
            unique_tools.insert(1, ToolName.READ_FEED)
        return SpecDraft(
            **hints,
            name=name,
            prompt=text or "Describe a recurring briefing.",
            schedule=schedule_for(text, beijing=beijing),
            tools=unique_tools,
            autonomy_level=1,
        )
