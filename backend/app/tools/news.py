"""Bounded, read-only news adapters. Only the fixed providers below can be contacted."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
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
        items.append(
            {
                "title": title,
                "position": position,
                "url": url,
                "source": publisher,
                "via": source,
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


class NewsCollector:
    """Per-run adapter with immutable domain restrictions, no shared gateway state."""

    def __init__(self, spec, now, allowed=None, blocked=None):
        self.query = " ".join(spec.news_query.split())
        self.days = spec.news_days
        self.ranking = spec.ranking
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
            if domains:
                return {"query": self.query, "domains": domains, "max_results": 10}
            self.warnings.append("域名限制阻止了新闻搜索。")
        elif tool == ToolName.READ_FEED:
            urls = [url for url in FEEDS.values() if self.permitted(urlsplit(url).hostname)]
            if urls:
                return {"urls": urls, "limit": 20}
            self.warnings.append("域名限制阻止了读取订阅源。")
        elif tool == ToolName.FETCH_PAGE:
            for article in self.selected():
                if ARTICLE.fullmatch(article["url"]):
                    return {"url": article["url"]}
            self.warnings.append("本次没有可直接读取正文的站点，使用新闻源提供的内容。")
        return None

    def selected(self):
        if self.ranking == "recent":
            return select_articles(self.items, self.limit)
        # Independent coverage, source order and recency are proxies for popularity.
        rows = select_articles(self.items, len(self.items))

        def score(row):
            title = re.sub(r"[\W_]+", "", row["title"].lower())
            sources = {
                a["source"]
                for a in self.items
                if SequenceMatcher(None, title, re.sub(r"[\W_]+", "", a["title"].lower())).ratio()
                >= 0.72
            }
            hours = (self.now - datetime.fromisoformat(row["published"])).total_seconds() / 3600
            return 4 * len(sources) + 2 / (1 + row.get("position", 0)) + 3 / (1 + hours / 12)

        return sorted(rows, key=score, reverse=True)[: self.limit]

    def accept(self, result):
        # Only merge after the gateway has accepted the result within its timeout.
        self.warnings.extend(result.get("warnings", []))
        self.items.extend(result.get("results", result.get("entries", [])))
        if result.get("text"):
            for item in self.items:
                if item["url"] == result["url"]:
                    item["snippet"] = result["text"]

    def read(self, entry):
        source, url = entry
        try:
            data = download(url, 1_500_000, self.allowed, self.blocked)
            items = parse_feed(
                data, source, self.query, self.now - timedelta(days=self.days), self.now
            )
            return [i for i in items if self.permitted(urlsplit(i["url"]).hostname)], []
        except PROBLEMS:
            return [], [source + " 暂不可用。"]

    def retrieve(self, sources, limit, key):
        items, warnings = [], []
        with ThreadPoolExecutor(max_workers=2) as pool:
            for rows, errors in pool.map(self.read, sources.items()):
                items.extend(rows)
                warnings.extend(errors)
        return {
            key: select_articles(items, limit),
            "warnings": warnings,
            "providers": list(sources),
        }

    def search(self, args):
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
