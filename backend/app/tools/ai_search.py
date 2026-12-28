"""Opt-in retrieval. Citations come exclusively from provider metadata or RSS links."""

import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener

from app.services.model_client import ModelAPIError, ModelClient
from app.services.policy import detect_pii, domain_matches
from app.tools.news import article_link, matches, plaintext
from app.tools.ssrf import NoRedirect

CST = timezone(timedelta(hours=8))
LIMIT = 100


def reserve(db, now):
    if db is None:
        return
    with closing(sqlite3.connect(db, timeout=2)) as con, con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS search_usage(month TEXT PRIMARY KEY, calls INTEGER)"
        )
        result = con.execute(
            "INSERT INTO search_usage VALUES (?,1) ON CONFLICT(month) DO UPDATE SET calls=calls+1 WHERE calls<?",
            (now.astimezone(CST).strftime("%Y-%m"), LIMIT),
        )
        if not result.rowcount:
            raise ValueError("本月 AI 检索请求已达上限")


def decode(text):
    return json.loads(text.strip().strip(chr(96)).removeprefix("json").strip())


def planned(n, args):
    count = {"turbo": 2, "max": 4, "agent": 6}[n.depth]
    reply = ModelClient(n.config, timeout=22).chat(
        [
            {
                "role": "system",
                "content": "把公开主题拆成不同角度的简短中文搜索词，保留核心产品名。竞品搜索每组只保留一个具体品牌名和产品名，例如米家净水器、美的净水器、海尔净水器、沁园净水器，不要加竞品、产品、测评等限定词。只输出JSON字符串数组，不提供网址或答案。",
            },
            {"role": "user", "content": f"{n.query}，生成{count}组，每组不超过26字。"},
        ],
        max_tokens=320,
    )
    terms = decode(reply.content)
    if not isinstance(terms, list):
        raise TypeError
    jobs = []
    used = []
    for term in terms[:count]:
        if (
            not isinstance(term, str)
            or not re.fullmatch(r"[\w +\-]{2,26}", term)
            or detect_pii(term)
            or term in used
        ):
            continue
        used.append(term)
        topic = next((t for t in n.topics if t in term), n.topics[(len(used) - 1) % len(n.topics)])
        q = quote(term + (" site:" + n.site if n.site else ""))
        if "www.bing.com" in args["domains"]:
            jobs.append(("必应新闻", f"https://www.bing.com/news/search?q={q}&format=rss", topic))
        if "news.google.com" in args["domains"]:
            jobs.append(
                (
                    "Google 新闻",
                    f"https://news.google.com/rss/search?q={q}%20when%3A{n.days}d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
                    topic,
                )
            )
    rows = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for items, _ in pool.map(n.read, jobs):
            rows.extend(dict(i, via="DeepSeek 检索 · " + i["via"]) for i in items)
    return rows, "DeepSeek 拆词检索：" + "、".join(used)


def native(n, host):
    opts = {"search_strategy": n.depth, "enable_source": True}
    if n.depth != "agent":
        opts.update(forced_search=True, enable_citation=True)
    prompt = (
        f"今天是{n.now.astimezone(CST):%Y-%m-%d}。请拆解并联网检索近{n.days}天的公开信息：{n.query}。"
        '只返回JSON数组，每项为{"index":1,"date":"YYYY-MM-DD","summary":"一句事实摘要"}。index必须采用搜索来源编号，date为原文发布日期，无法确定日期则省略该条。不要返回链接。'
    )
    payload = {
        "model": n.config["model"],
        "input": {"messages": [{"role": "user", "content": prompt}]},
        "parameters": {
            "enable_search": True,
            "search_options": opts,
            "result_format": "message",
            "max_tokens": 1500,
            "enable_thinking": False,
        },
    }
    req = Request(
        f"https://{host}/api/v1/services/aigc/text-generation/generation",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": "Bearer " + n.config["api_key"],
            "Content-Type": "application/json",
        },
    )
    with build_opener(NoRedirect()).open(req, timeout=32) as response:
        data = response.read(1000001)
    if len(data) > 1000000:
        raise ValueError
    output = json.loads(data)["output"]
    refs = {str(i["index"]): i for i in output["search_info"]["search_results"]}
    content = output["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(c.get("text", "") for c in content)
    rows = []
    for pos, item in enumerate(decode(content)[:25]):
        ref = refs.get(str(item.get("index")))
        if not ref:
            continue
        url = article_link(ref.get("url", ""))
        domain = urlsplit(url).hostname
        if not domain or not n.permitted(domain) or (n.site and not domain_matches(domain, n.site)):
            continue
        title = plaintext(ref["title"], 150)
        summary = plaintext(item.get("summary", ""), 240)
        topic = next((t for t in n.topics if matches(t, title + " " + summary)), None)
        if not topic or not title or "://" in summary or detect_pii(summary):
            continue
        try:
            stamp = datetime.strptime(item["date"], "%Y-%m-%d").replace(tzinfo=CST)
        except (ValueError, KeyError, TypeError):
            continue
        if not n.now - timedelta(days=n.days) <= stamp <= n.now:
            continue
        rows.append(
            {
                "title": title,
                "url": url,
                "source": domain,
                "via": "千问联网",
                "published": stamp.isoformat(),
                "snippet": summary,
                "topic": topic,
                "position": pos,
            }
        )
    return rows, "千问原生联网 · 日期和摘录由模型提取，请核对原文"


def enhanced_search(n, args):
    label = "混合搜索" if n.mode == "hybrid" else "AI 联网"
    warning = ""
    rows = []
    message = ""
    with ThreadPoolExecutor(max_workers=1) as pool:
        free = pool.submit(n.free_search, args) if n.mode == "hybrid" else None
        try:
            host = urlsplit(n.config.get("base_url", "")).hostname
            if not n.config.get("api_key"):
                warning = "未配置 API Key"
            elif not host or not n.permitted(host):
                warning = "域名策略禁止访问模型"
            else:
                reserve(n.db, n.now)
                if n.config["provider"] == "qwen" and host in (
                    "dashscope.aliyuncs.com",
                    "dashscope-intl.aliyuncs.com",
                ):
                    rows, message = native(n, host)
                elif n.config["provider"] == "deepseek" and host == "api.deepseek.com":
                    rows, message = planned(n, args)
                if not rows:
                    warning = "AI 检索未获得可引用的近期结果"
        except (
            ValueError,
            KeyError,
            IndexError,
            AttributeError,
            TypeError,
            OSError,
            HTTPException,
            sqlite3.Error,
            RecursionError,
        ) as exc:
            warning = "AI 检索请求失败，请检查模型或网络"
            if isinstance(exc, ModelAPIError) and exc.status_code:
                warning += f"（HTTP {exc.status_code}）"
            if str(exc) == "本月 AI 检索请求已达上限":
                warning = str(exc)
        result = (
            free.result()
            if free
            else (
                n.free_search(args)
                if not rows
                else {"warnings": [], "providers": [], "results": [], "report": ""}
            )
        )
    if warning:
        result["warnings"].append(warning + "，已尝试免费联网。")
    if rows:
        result["providers"].append(
            "千问联网" if n.config["provider"] == "qwen" else "DeepSeek 检索"
        )
    if result["report"] and n.mode == "hybrid" and rows:
        result["report"] = "免费路径：" + result["report"]
    combined = rows + result["results"]
    result["results"] = n.rank(combined, args["max_results"])
    result["report"] = " · ".join(
        filter(None, [label, message, f"AI 路径匹配 {len(rows)} 条", result["report"]])
    )
    return result
