"""Bounded, read-only news adapters. Only the fixed providers below can be contacted."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, build_opener
from xml.etree import ElementTree as ET

from app.models.schemas import ToolName
from app.services.clock import ensure_utc
from app.services.policy import domain_matches, mask_pii
from app.tools.errors import ToolSecurityError
from app.tools.ssrf import NoRedirect, validate_link, validate_url

FEEDS = {"IT之家": "https://www.ithome.com/rss/", "量子位": "https://www.qbitai.com/feed"}
ENGINES = {"必应新闻": "www.bing.com", "Google 新闻": "news.google.com"}
ARTICLE = re.compile(
    r"https://(?:www\.ithome\.com/(?:\d+/)+\d+\.htm|www\.qbitai\.com/\d{4}/\d{2}/\d+\.html)"
)
AI = re.compile(
    r"人工智能|大模型|智能体|生成式|机器学习|深度学习|多模态|神经网络|通义千问|智谱|算力|(?:\b|(?<=[^\x00-\x7f]))AI(?![a-z])|OpenAI|ChatGPT|Gemini|Claude|DeepSeek|Anthropic|Qwen|GPT[-\d]",
    re.IGNORECASE,
)
PROBLEMS = (OSError, HTTPException, ValueError, ET.ParseError, ToolSecurityError)


def download(url: str, limit: int, allowed, blocked) -> bytes:
    validate_url(url, allowed_domains=allowed, blocked_domains=blocked)
    req = Request(
        url, headers={"User-Agent": "AgentForge/1.0 News reader", "Accept-Encoding": "identity"}
    )
    with build_opener(NoRedirect()).open(req, timeout=4) as response:
        if response.status != 200:
            raise ValueError("unexpected status")
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("response too large")
    return data


class TextExtractor(HTMLParser):
    def __init__(self, paragraphs=False):
        super().__init__()
        self.paragraphs = paragraphs
        self.inside = False
        self.skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "noscript", "svg", "iframe"):
            self.skip += 1
        if tag == "p":
            self.inside = True
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "noscript", "svg", "iframe"):
            self.skip = max(0, self.skip - 1)
        if tag == "p":
            self.inside = False

    def handle_data(self, data):
        if not self.skip and (self.inside or not self.paragraphs):
            self.parts.append(data)


def plaintext(raw: str, limit=350, paragraphs=False) -> str:
    reader = TextExtractor(paragraphs)
    reader.feed(raw[: 500000 if paragraphs else 15000])
    text = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", "".join(reader.parts))
    return " ".join(text.split())[:limit].strip()


def article_link(link: str) -> str:
    """Unwrap Bing without visiting its redirect. These links are display-only."""
    try:
        parts = urlsplit(link)
        if parts.hostname == "www.bing.com" and parts.path == "/news/apiclick.aspx":
            link = parse_qs(parts.query).get("url", [""])[0]
            parts = urlsplit(link)
        if len(link) > 1800 or re.search(r"[\s\\<>\"'\[\]\x00-\x1f]", link):
            return ""
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", parts.hostname or ""):
            return ""
        # Check syntax and host policy only. No DNS requests to arbitrary publishers.
        validate_link(link)
        if mask_pii(link) != link:
            return ""
        return link
    except (ValueError, ToolSecurityError):
        return ""


def matches(query: str, text: str) -> bool:
    if query.lower() in ("ai", "人工智能", "人工智能领域", "ai新闻", "人工智能新闻"):
        return bool(AI.search(text))
    return any(word.lower() in text.lower() for word in re.split(r"[\s，、,]+", query) if word)


def parse_feed(data: bytes, source: str, query: str, since: datetime, now: datetime) -> list[dict]:
    xml = data.decode("utf-8-sig")
    if re.search(r"<!DOCTYPE|<!ENTITY|\x00", xml, re.IGNORECASE):
        raise ValueError("unsupported XML")
    root = ET.fromstring(xml)
    if root.find("channel") is None:
        raise ValueError("invalid RSS")
    items = []
    for position, node in enumerate(root.findall("./channel/item")[:200]):
        fields = {c.tag.split("}")[-1].lower(): (c.text or "").strip() for c in node}
        try:
            stamp = ensure_utc(parsedate_to_datetime(fields.get("pubdate", "")))
        except (ValueError, OverflowError, TypeError):
            continue
        if not since <= stamp <= now:
            continue
        url = article_link(unescape(fields.get("link", "")))
        if not url:
            continue
        publisher = plaintext(fields.get("source", ""), 45) or source
        title = plaintext(fields.get("title", ""), 150).removesuffix(" - " + publisher)
        summary = plaintext(fields.get("description", ""))
        topic_text = title if source == "IT之家" else title + " " + summary
        if not title or not matches(query, topic_text):
            continue
        if source == "Google 新闻" or summary.startswith(title):
            summary = ""
        source_node = node.find("source")
        origin = urlsplit(url).hostname
        if source == "Google 新闻" and source_node is not None:
            origin = urlsplit(article_link(source_node.get("url", ""))).hostname or origin
        items.append(
            {
                "title": title,
                "position": position,
                "url": url,
                "source": publisher,
                "via": source,
                "origin": origin,
                "published": stamp.isoformat(),
                "snippet": summary,
            }
        )
    return sorted(items, key=lambda a: a["published"], reverse=True)


def select_articles(items: list[dict], count: int) -> list[dict]:
    first, keys, urls = [], [], set()
    # Prefer fresh stories while reserving space for independent publications.
    ranked = sorted(items, key=lambda a: (a["published"], bool(a["snippet"])), reverse=True)
    seen = set()
    for item in ranked:
        if item["source"] in seen:
            continue
        seen.add(item["source"])
        first.append(item)
    candidates = first[: min(count, 3)]
    rest = [a for a in ranked if a not in candidates]
    articles = []
    for item in candidates + rest:
        key = re.sub(r"[\W_]+", "", item["title"].lower())
        url = item["url"].split("?")[0].rstrip("/")
        if (
            not key
            or url in urls
            or any(SequenceMatcher(None, key, k).ratio() >= 0.84 for k in keys)
        ):
            continue
        articles.append(item)
        urls.add(url)
        keys.append(key)
        if len(articles) == count:
            break
    return sorted(articles, key=lambda a: a["published"], reverse=True)


ALIASES = {
    "高校招生": ("大学招生", "招生简章", "高考招生", "本科招生", "研究生招生", "高校专项"),
    "竞赛": ("大学生竞赛", "学科竞赛", "大学生大赛", "大赛", "挑战杯"),
    "奖学金": ("国家奖学金", "奖助学金", "奖学金评审"),
}
NOTICES = {"高校招生": "招生简章", "竞赛": "竞赛 通知", "奖学金": "奖学金 公示"}
NOTICE = re.compile(
    "简章|公告|通知|公示|申请(?:指南|流程|条件|时间|办法|材料|须知|开放)|报名(?!者)|申报|招生计划|评选办法|截止|征集|招生章程|选拔|招生政策"
)
CAMPUS = re.compile("大学|高校|学院|研究生|本科生|学科|校园|院校|高职|高考|专科生")


def split_topics(query):
    parts = re.split(r"[、，,；;]+|以及|(?<=\S)\s+和\s+|和(?=奖学金|竞赛|高校招生)", query)
    topics = list(dict.fromkeys(p.strip() for p in parts if p.strip()))
    return topics[:5] + [" ".join(topics[5:])] if len(topics) > 6 else topics or [query]


RANK_LABELS = {
    "recent": "最新优先",
    "popular": "热点优先",
    "authority": "权威优先",
    "combined": "综合推荐",
}
INSTITUTIONS = (
    "gov.cn",
    "gov",
    "edu.cn",
    "edu",
    "ac.cn",
    "ac.uk",
    "cas.cn",
    "who.int",
    "un.org",
    "chsi.com.cn",
)
SPECIALISTS = (
    "nature.com",
    "science.org",
    "ieee.org",
    "acm.org",
    "thelancet.com",
    "xinhuanet.com",
    "news.cn",
    "people.com.cn",
)


def authority(row):
    host = row.get("origin") or urlsplit(row["url"]).hostname or ""
    if any(domain_matches(host, d) for d in INSTITUTIONS):
        return 1.0
    if any(domain_matches(host, d) for d in SPECIALISTS):
        return 0.85
    return 0.0


def ranked(items, topics, limit, mode, now, query):
    # Count distinct publishers before deduplication. Carry evidence across the
    # search/feed result limits, without counting repeated requests as new votes.
    evidence = {}
    candidates = []
    for row in items:
        key = re.sub(r"[\W_]+", "", row["title"].lower())
        if not key:
            continue
        sources = evidence.setdefault(key, set())
        sources.update(row.get("publishers", ()))
        host = row.get("origin") or urlsplit(row["url"]).hostname
        sources.add(
            row["source"]
            if host in ("news.google.com", "www.bing.com")
            else host.removeprefix("www.")
        )
        candidates.append((key, row))
    groups = {t: [] for t in topics or [""]}
    for key, row in candidates:
        topic = row.get("topic", "") if topics else ""
        groups[topic].append({**row, "publishers": sorted(evidence[key])})

    def priority(row):
        stamp = datetime.fromisoformat(row["published"])
        if mode == "recent":
            return (stamp, bool(row["snippet"]))
        trust = authority(row)
        if mode == "authority":
            return (trust, stamp, bool(row["snippet"]))
        fresh = 1 / (1 + max(0, (now - stamp).total_seconds()) / 43200)
        coverage = min(1, (len(row["publishers"]) - 1) / 4)
        heat = 0.6 * coverage + 0.25 / (1 + row.get("position", 0)) + 0.15 * fresh
        if mode == "popular":
            return (heat, stamp)
        relevance = 1 if matches(row.get("topic") or query, row["title"]) else 0.35
        if "notice" in row:
            relevance = 1 if row["notice"] else 0.3
        return (0.35 * relevance + 0.25 * heat + 0.2 * fresh + 0.2 * trust, stamp)

    for group in groups.values():
        group.sort(key=priority, reverse=True)
    picked = []
    urls = set()
    titles = []
    while len(picked) < limit and any(groups.values()):
        for group in groups.values():
            while group and len(picked) < limit:
                row = group.pop(0)
                url = row["url"].split("?")[0].rstrip("/")
                title = re.sub(r"[\W_]+", "", row["title"].lower())
                if url in urls or any(
                    SequenceMatcher(None, title, other).ratio() >= 0.84 for other in titles
                ):
                    continue
                urls.add(url)
                titles.append(title)
                picked.append(row)
                break
    return sorted(picked, key=lambda a: topics.index(a["topic"])) if topics else picked


class NewsCollector:
    """Per-run adapter with immutable domain restrictions, no shared gateway state."""

    def __init__(self, spec, now, allowed=None, blocked=None, *, free=False, config=None, db=None):
        self.query = " ".join(spec.news_query.split())
        self.mode = spec.search_mode
        self.depth = spec.search_depth
        self.config = config or {}
        self.db = db
        self.free = free
        self.topics = split_topics(self.query) if free else []
        self.site = ""
        if free and (
            site := re.search(
                r"\s+site:([a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,})$", self.query, re.IGNORECASE
            )
        ):
            self.site = site[1].lower()
            self.topics = split_topics(self.query[: site.start()])
        self.topics = [
            "净水器" if t in ("净水器竞品产品", "净水器竞品产品简报", "净水器竞品") else t
            for t in self.topics
        ]
        self.competitor = "竞品" in self.query and "净水器" in self.topics
        self.campus = free and "高校招生" in self.topics
        self.report = ""
        self.days = spec.news_days
        self.ranking = spec.ranking
        self.ranking_label = RANK_LABELS[self.ranking]
        self.limit = spec.news_limit
        self.now = ensure_utc(now)
        self.allowed = allowed
        self.blocked = blocked
        self.items = []
        self.warnings = []

    def permitted(self, host):
        return (not self.allowed or any(domain_matches(host, d) for d in self.allowed)) and not any(
            domain_matches(host, d) for d in self.blocked or []
        )

    def plan(self, tool: ToolName):
        if tool == ToolName.SEARCH_WEB:
            domains = [h for h in ENGINES.values() if self.permitted(h)]
            if self.mode != "free":
                host = urlsplit(self.config.get("base_url", "")).hostname
                if (
                    host
                    and self.permitted(host)
                    and (domains or self.config.get("provider") == "qwen")
                ):
                    domains.append(host)
            if domains:
                return {"query": self.query, "domains": domains, "max_results": 10}
            self.warnings.append("域名限制阻止了新闻搜索。")
        elif tool == ToolName.READ_FEED:
            if self.mode == "ai" or self.site or (self.campus and self.report):
                return None
            urls = [url for url in FEEDS.values() if self.permitted(urlsplit(url).hostname)]
            if urls:
                return {"urls": urls, "limit": 20}
            self.warnings.append("域名限制阻止了读取订阅源。")
        elif tool == ToolName.FETCH_PAGE:
            for article in self.selected():
                if ARTICLE.fullmatch(article["url"]):
                    return {"url": article["url"]}
            if not self.free:
                self.warnings.append("本次没有可直接读取正文的站点，使用新闻源提供的内容。")
        return None

    def rank(self, rows, limit):
        return ranked(rows, self.topics, limit, self.ranking, self.now, self.query)

    def selected(self):
        return self.rank(self.items, self.limit)

    def accept(self, result):
        # Only merge after the gateway has accepted the result within its timeout.
        self.report = result.get("report", self.report)
        self.warnings.extend(result.get("warnings", []))
        self.items.extend(result.get("results", result.get("entries", [])))
        if result.get("text"):
            for item in self.items:
                if item["url"] == result["url"]:
                    item["snippet"] = result["text"]

    def read(self, entry):
        source, url, *scope = entry
        topic = scope[0] if scope else self.query
        try:
            data = download(url, 1_500_000, self.allowed, self.blocked)
            items = parse_feed(
                data,
                source,
                " ".join((topic, *ALIASES.get(topic, ()))) if self.free else topic,
                self.now - timedelta(days=self.days),
                self.now,
            )
            rows = []
            for row in items:
                host = urlsplit(row["url"]).hostname
                if not self.permitted(host):
                    continue
                if self.free:
                    text = row["title"] + " " + row["snippet"]
                    if not scope:
                        topic = next((t for t in self.topics if matches(t, text)), None)
                        if not topic:
                            continue
                    if (
                        self.campus
                        and topic == "竞赛"
                        and not CAMPUS.search(text + " " + row["source"])
                    ):
                        continue
                    if topic in ALIASES and not matches(
                        " ".join((topic, *ALIASES[topic])), row["title"]
                    ):
                        continue
                    if self.site and not domain_matches(host, self.site):
                        continue
                    if self.competitor and not re.search(
                        "美的|海尔|米家|小米|沁园|安吉尔|史密斯|飞利浦|松下|格力|九阳|碧然德|净水器推荐|净水器对比|净水器测评|净水器评测|新品|反渗透|滤芯|净水器品牌|净水器排行|净水器价格|净水器选购|净水器怎么选",
                        row["title"],
                        re.IGNORECASE,
                    ):
                        continue
                    if self.campus:
                        if re.search(
                            "违规|诈骗|丑闻|研讨会|工作会议|最好的招生简章|当前位置|^(研究生|本科生?)?招生(信息|简章)$",
                            row["title"],
                        ):
                            continue
                        row["notice"] = bool(NOTICE.search(row["title"]))
                    if source == "必应网页":
                        if row["url"].startswith("https://www.bing.com/"):
                            continue
                        row["source"] = host + " · 索引时间"
                    row["topic"] = topic
                rows.append(row)
            return rows, []
        except PROBLEMS:
            return [], [source + " 暂不可用。"]

    def retrieve(self, sources, limit, key):
        items, warnings = [], []
        with ThreadPoolExecutor(max_workers=2) as pool:
            for rows, errors in pool.map(self.read, sources.items()):
                items.extend(rows)
                warnings.extend(errors)
        return {
            key: self.rank(items, limit),
            "warnings": warnings,
            "providers": list(sources),
        }

    def free_search(self, args):
        jobs = []
        bing = "www.bing.com" in args["domains"]
        for topic in self.topics:
            q = quote(topic + (" site:" + self.site if self.site else ""))
            if bing:
                jobs.append(
                    ("必应新闻", f"https://www.bing.com/news/search?q={q}&format=rss", topic)
                )
            if "news.google.com" in args["domains"]:
                jobs.append(
                    (
                        "Google 新闻",
                        f"https://news.google.com/rss/search?q={q}%20when%3A{self.days}d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
                        topic,
                    )
                )
        if self.competitor and "news.google.com" in args["domains"] and not self.site:
            for term in ["米家净水器", "美的净水器", "海尔净水器", "沁园净水器"]:
                q = quote(term)
                jobs.append(
                    (
                        "Google 新闻",
                        f"https://news.google.com/rss/search?q={q}%20when%3A{self.days}d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
                        "净水器",
                    )
                )
        rows = []
        counts = {}
        failures = set()

        def collect(batch):
            pool = ThreadPoolExecutor(max_workers=12)
            try:
                futures = {pool.submit(self.read, job): job[0] for job in batch}
                done, _ = wait(futures, timeout=4.3)
                for future, source in futures.items():
                    found, errors = future.result() if future in done else ([], ["超时"])
                    if errors:
                        failures.add(source)
                    else:
                        counts[source] = counts.get(source, 0) + len(found)
                        rows.extend(found)
            finally:
                pool.shutdown(wait=False, cancel_futures=True)

        if self.campus and "news.google.com" in args["domains"] and not self.site:
            for topic in self.topics:
                if topic in NOTICES:
                    q = quote(NOTICES[topic] + " site:edu.cn")
                    jobs.append(
                        (
                            "Google 新闻",
                            f"https://news.google.com/rss/search?q={q}%20when%3A{self.days}d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
                            topic,
                        )
                    )
            if "奖学金" in self.topics:
                q = quote("奖学金 site:edu.cn")
                jobs.append(
                    (
                        "Google 新闻",
                        f"https://news.google.com/rss/search?q={q}%20when%3A{self.days}d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
                        "奖学金",
                    )
                )
        collect(jobs)
        fallback = []
        if self.campus and not self.site and "news.google.com" in args["domains"]:
            for topic, term in NOTICES.items():
                if topic in self.topics and not any(
                    r["topic"] == topic and r.get("notice") for r in rows
                ):
                    q = quote("site:edu.cn " + term)
                    fallback.append(
                        (
                            "Google 新闻",
                            f"https://news.google.com/rss/search?q={q}%20when%3A{self.days}d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
                            topic,
                        )
                    )
        if bing:
            for topic in self.topics:
                if (
                    sum(r["topic"] == topic and (not self.campus or r.get("notice")) for r in rows)
                    >= self.limit
                ):
                    continue
                alt = ALIASES.get(topic, (topic,))[0]
                if alt != topic and not self.site:
                    fallback.append(
                        (
                            "必应新闻",
                            f"https://www.bing.com/news/search?q={quote(alt)}&format=rss",
                            topic,
                        )
                    )
                term = (
                    topic + " site:" + self.site
                    if self.site
                    else (alt + " site:edu.cn" if self.campus else topic)
                )
                fallback.append(
                    ("必应网页", f"https://www.bing.com/search?format=rss&q={quote(term)}", topic)
                )
        if fallback:
            collect(fallback)
        report = "检索匹配（去重前）　" + " · ".join(f"{k} {v} 条" for k, v in counts.items())
        if not counts:
            report = "搜索服务均不可用，请检查网络或稍后重试。"
        missing = [t for t in self.topics if not any(r["topic"] == t for r in rows)]
        if missing:
            report += "。未命中：" + "、".join(missing)
        return {
            "results": self.rank(rows, args["max_results"]),
            "warnings": [
                s + (" 部分请求失败。" if s in counts else " 暂不可用。") for s in sorted(failures)
            ],
            "providers": list(counts),
            "report": report,
        }

    def search(self, args):
        if self.mode != "free":
            from app.tools.ai_search import enhanced_search

            return enhanced_search(self, args)
        if self.free:
            return self.free_search(args)
        q = quote(args["query"])
        urls = {
            "必应新闻": f"https://www.bing.com/news/search?q={q}&format=rss",
            "Google 新闻": f"https://news.google.com/rss/search?q={q}%20when%3A{self.days}d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
        }
        return self.retrieve(
            {k: v for k, v in urls.items() if ENGINES[k] in args["domains"]},
            args["max_results"],
            "results",
        )

    def feed(self, args):
        return self.retrieve(
            {k: v for k, v in FEEDS.items() if v in args["urls"]}, args["limit"], "entries"
        )

    def fetch(self, args):
        url = args["url"]
        if not ARTICLE.fullmatch(url) or url not in [a["url"] for a in self.selected()]:
            raise ToolSecurityError("只支持采集受信新闻站点的正文。")
        try:
            data = download(url, args["max_bytes"], self.allowed, self.blocked)
            text = plaintext(data.decode("utf-8", "replace"), 680, paragraphs=True)
            if len(text) >= 35:
                return {"url": url, "text": text}
        except PROBLEMS:
            pass
        return {"url": url, "warnings": ["正文暂不可用，已保留订阅源摘要。"]}
