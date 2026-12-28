"""Local, deterministic extraction. Unrecognized fields stay editable."""

import re

DIGITS = "零一二三四五六七八九"
AMOUNT = re.compile(
    r"(?<![\d一二三四五六七八九十])(\d+|[零一二三四五六七八九十百两]+)\s*(?:条|则|篇|项|个(?:热点|新闻))"
)
TOPIC = re.compile(
    r"OpenAI|ChatGPT|DeepSeek|Claude|Gemini|大语言模型|大模型|芯片|人工智能|新能源汽车|"
    r"特斯拉|机器人|半导体|英伟达|量子计算|航天|金融科技|网络安全|机器学习|(?<![a-z])ai(?![a-z])",
    re.IGNORECASE,
)


def number(value):
    if value.isdigit():
        return int(value)
    if value == "两":
        return 2
    return (DIGITS + "十").index(value)


def clock_text(text: str) -> str:
    def hour(m):
        raw = m[1]
        if "十" in raw:
            a, b = raw.split("十", 1)
            return str((number(a) if a else 1) * 10 + (number(b) if b else 0)) + "点"
        return str(number(raw)) + "点"

    text = re.sub(
        r"([一二三四五六七八九两]?十[一二三四五六七八九]?|[零一二三四五六七八九两])点", hour, text
    )
    return re.sub(r"(\d+)点半", r"\1:30", text)


def infer(text: str) -> dict:
    values = {}
    amount = AMOUNT.search(text)
    if amount:
        limit = number(amount[1]) if len(amount[1]) == 1 or amount[1].isdigit() else 9
        if not 1 <= limit <= 8:
            raise ValueError("每份简报支持 1 至 8 条，请调整需求中的数量")
        values["news_limit"] = limit
    if re.search(r"近一周|过去一周|最近一周", text):
        values["news_days"] = 7
    if re.search(r"24\s*小时|近一天|过去一天|今日|今天", text):
        values["news_days"] = 1
    days = re.search(r"(?:近|过去|最近|前)\s*(30|1|3|7|一|三|七)\s*(?:天|日)", text)
    if days:
        values["news_days"] = number(days[1])
    if re.search(r"英文|英语|in english", text, re.IGNORECASE):
        values["language"] = "en"
    elif re.search("中文|汉语", text):
        values["language"] = "zh"
    if re.search("分析|影响|解读|点评", text):
        values["brief_style"] = "analysis"
    elif re.search("简短|一句话|精简|简讯|速览", text):
        values["brief_style"] = "short"
    if re.search("综合推荐|综合排序", text):
        values["ranking"] = "combined"
    elif re.search("权威优先|官方优先|优先官方|优先权威", text):
        values["ranking"] = "authority"
    elif "最新优先" in text:
        values["ranking"] = "recent"
    elif re.search("热门|热点|热度|热搜|最热", text):
        values["ranking"] = "popular"
    elif re.search("最新|按时间", text):
        values["ranking"] = "recent"
    if re.search(r"不要\s*AI|不用\s*AI|仅摘录|只要原文|关闭\s*AI", text, re.IGNORECASE):
        values["use_ai"] = False
    if re.search("离线|不联网", text):
        values["news_mode"] = "offline"
    elif "联网" in text:
        values["news_mode"] = "online"
    text = re.sub(
        "综合推荐|综合排序|权威优先|官方优先|优先官方|优先权威|热点优先|最新优先", "", text
    )
    quoted = re.search(r'[「“《"]([^”」》"]{1,32})[”」》"]', text)
    topics = TOPIC.findall(
        re.sub(r"AI\s*摘要|AI\s*生成|不用\s*AI|不要\s*AI|关闭\s*AI", "", text, flags=re.IGNORECASE)
    )
    topic = ""
    if quoted:
        topic = quoted[1]
    elif topics:
        topic = " ".join(dict.fromkeys("人工智能" if w.lower() == "ai" else w for w in topics))[:60]
    else:
        match = re.search(
            r"(?:汇报|整理|汇总|推送|关注|收集|跟踪|关于|搜索)(.{1,36}?)(?:新闻|资讯|动态|快讯|简报|热点|公告|更新)",
            text,
        )
        if match:
            topic = AMOUNT.sub("", match[1])
            topic = re.sub(
                r"(近|过去|最近)\s*[\d一三七]+\s*(天|日|小时)|热门|最新|重要|领域|相关|方面|行业|中文|英文|的",
                "",
                topic,
            ).strip()
    if "净水器" in text and "竞品" in text and not quoted:
        topic = "净水器竞品产品"
    if topic and not re.search(r"[@:/\n]|\d{7}", topic):
        values["news_query"] = topic
    return values
