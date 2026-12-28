"""No public network, persistent credentials or external billing required."""

import io
import json
import socket
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.api.routes.specs import reset_spec_store
from app.main import app
from app.models.schemas import SpecDraft
from app.services.model_client import ModelAPIError, ModelClient
from app.services.runtime import get_runtime, reset_runtime
from app.services.validator import SpecValidator
from app.tools import news
from app.tools.errors import ToolSecurityError

ARTICLE = "https://www.ithome.com/1/034/246.htm"
PROMPT = "工作日早上8：30汇报人工智能领域热门新闻"
TOOLS = ["search_web", "read_feed", "fetch_page", "diff_snapshot", "send_digest"]


def rss(now, link=ARTICLE, days=0, title="人工智能行业进展", summary="AI 行业测试材料"):
    stamp = format_datetime(now - timedelta(days=days))
    return f"""<rss><channel><item><title>{title}</title><link>{link}</link>
    <description><![CDATA[<p>{summary}</p><script>bad()</script>]]></description>
    <pubDate>{stamp}</pubDate></item></channel></rss>""".encode()


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(app.state, "db_path", tmp_path / "news.sqlite3", raising=False)
    reset_runtime()
    reset_spec_store()
    yield
    reset_runtime()
    reset_spec_store()


def create(client, **changes):
    values = {
        "name": "测试",
        "prompt": PROMPT,
        "tools": TOOLS,
        "news_mode": "online",
        "news_query": "人工智能",
        **changes,
    }
    spec = client.post("/api/specs", json=values).raise_for_status().json()
    path = "/api/specs/" + spec["id"]
    assert client.post(path + "/validate").json()["valid"]
    return path, spec["id"]


def offline(*args, **kwargs):
    pytest.fail("unexpected network or model access")


def test_offline_default_for_old_versions_and_draft(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setattr(ModelClient, "chat", offline)
    monkeypatch.setattr(news, "download", offline)
    with TestClient(app) as c:
        get_runtime().change_model_config({"api_key": "test-only"})
        draft = c.post(
            "/api/specs/draft", json={"prompt": PROMPT, "timezone": "Asia/Shanghai"}
        ).json()
        assert draft["schedule"] == "30 0 * * 1-5"
        assert draft["news_mode"] == "offline"
        path, _ = create(c, news_mode="offline")
        result = c.post(path + "/dry-run?version=1").json()
        assert "离线模拟" in result["preview"]
        assert "example.com" not in result["preview"]
        assert not c.get("/api/runs").json()


def test_date_topic_links_html_and_source_diversity():
    now = datetime.now(UTC)

    def parse(data):
        return news.parse_feed(data, "IT之家", "人工智能", now - timedelta(days=3), now)

    for data in [
        rss(now, days=4),
        rss(now, days=-1),
        rss(now, link="http://example.com"),
        rss(now, link="https://localhost/x"),
        rss(now, title="其他无关资讯"),
    ]:
        assert parse(data) == []
    with pytest.raises(ValueError, match="unsupported XML"):
        parse(b"<!DOCTYPE x>" + rss(now))
    row = parse(rss(now))[0]
    assert row["snippet"] == "AI 行业测试材料"
    assert (
        news.article_link("http://www.bing.com/news/apiclick.aspx?url=" + quote(ARTICLE)) == ARTICLE
    )
    other = {**row, "title": "人工智能新品上市", "url": "https://www.ithome.com/1/035/212.htm"}
    third = {
        **row,
        "title": "人工智能发表最新论文",
        "source": "量子位",
        "url": "https://www.qbitai.com/2026/12/23.html",
    }
    assert news.select_articles([row, other, third], 2) == [row, third]
    assert news.select_articles([row, dict(row), {**row, "url": other["url"]}], 3) == [row]


@pytest.mark.parametrize(
    "changes",
    [
        {"news_query": ""},
        {"news_query": "abc@example.com"},
        {"news_query": "https://localhost"},
        {"tools": ["parse_document", "search_web", "send_digest"]},
        {"tools": ["fetch_page", "send_digest"]},
    ],
)
def test_invalid_live_settings(changes):
    data = {
        "name": "testing",
        "prompt": PROMPT,
        "tools": TOOLS,
        "news_mode": "online",
        "news_query": "人工智能",
        **changes,
    }
    assert not SpecValidator().validate(SpecDraft(**data)).valid


def test_blocked_source_redirect_and_size(monkeypatch):
    with pytest.raises(ToolSecurityError):
        news.download(ARTICLE, 500, None, ["ithome.com"])
    assert news.NoRedirect().redirect_request(None, None, 302, "", {}, "https://localhost") is None

    class Opener:
        def open(self, req, timeout):
            out = io.BytesIO(b"a" * 51)
            out.status = 200
            return out

    monkeypatch.setattr(news, "build_opener", lambda *_: Opener())
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_kw: [(0, 0, 0, 0, ("8.8.8.8", 443))])
    with pytest.raises(ValueError, match="too large"):
        news.download(ARTICLE, 50, None, None)


def test_no_fake_results_or_approval_on_network_failure(monkeypatch):
    def unavailable(*args):
        raise TimeoutError

    monkeypatch.setattr(news, "download", unavailable)
    monkeypatch.setattr(ModelClient, "chat", offline)
    with TestClient(app) as c:
        path, sid = create(c)
        result = c.post(path + "/dry-run?version=1").json()
        assert result["state"] == "failed" and not result["preview"]
        assert "没有采集到" in result["error"]
        c.post(path + "/publish").raise_for_status()
        assert c.post("/api/runs", json={"spec_id": sid}).json()["state"] == "failed"
        assert not c.get("/api/approvals").json()


@pytest.mark.parametrize("provider", ["deepseek", "qwen"])
def test_real_client_contract_isolation_and_restart(monkeypatch, provider):
    fetched = []
    requests = []

    def download(url, *_args):
        fetched.append(url)
        if url == ARTICLE:
            return ("<p>" + "公开新闻正文。" * 15 + "</p>").encode()
        return rss(datetime.now(UTC))

    class Opener:
        def open(self, request, timeout):
            requests.append(request)
            data = json.loads(request.data)
            assert request.get_header("Authorization") == "Bearer fake-test-only"
            assert "公开新闻正文" in data["messages"][1]["content"]
            assert PROMPT not in str(data)
            content = json.dumps(
                {"overview": "本期导读", "items": [{"id": 1, "summary": "可核对的测试摘要"}]}
            )
            return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    monkeypatch.setattr(news, "download", download)
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: Opener())
    with TestClient(app) as c:
        settings = {
            "provider": provider,
            "api_key": "fake-test-only",
            "model": "qwen-plus" if provider == "qwen" else "deepseek-chat",
        }
        c.put("/api/model", json=settings).raise_for_status()
        path, sid = create(c)
        result = c.post(path + "/dry-run?version=1").json()
        assert "AI 简报" in result["preview"] and "可核对的测试摘要" in result["preview"]
        assert result["preview"].count(ARTICLE) == 1
        assert "fake-test-only" not in str(result)
        assert len(fetched) == 5 and fetched[-1] == ARTICLE
        assert all(quote(PROMPT) not in url for url in fetched)
        assert not c.get("/api/runs").json() and not c.get("/api/approvals").json()
        assert not get_runtime().orchestrator._snapshots
        assert len(requests) == 1 and requests[0].full_url.endswith("/chat/completions")
        assert ("dashscope" if provider == "qwen" else "deepseek") in requests[0].full_url
        c.post(path + "/publish").raise_for_status()
    with TestClient(app) as c:
        assert c.get(path).json()["news_mode"] == "online"
        run = c.post("/api/runs", json={"spec_id": sid}).json()
        trace = c.get("/api/runs/" + run["id"] + "/trace").json()
        assert trace["news"]["ai_used"] and len(requests) == 2
        assert trace["sources"] == [ARTICLE] and "fake-test-only" not in str(trace)
        assert "本期导读" in trace["approval"]["preview"]
        c.post("/api/approvals/" + run["approval_id"] + "/approve").raise_for_status()


@pytest.mark.parametrize("reason", ["missing", "invalid", "timeout", "disabled", "injection"])
def test_model_fallback_keeps_evidence(monkeypatch, reason):
    def download(url, *args):
        if "bing" in url:
            raise TimeoutError
        return rss(datetime.now(UTC))

    def chat(*args, **kwargs):
        if reason in {"disabled", "missing"}:
            pytest.fail("model should be disabled")
        if reason == "timeout":
            raise ModelAPIError("do-not-leak")
        summary = "https://untrusted.invalid" if reason == "injection" else "摘要"
        content = json.dumps(
            {
                "overview": "导读",
                "items": [{"id": 1 if reason == "injection" else 9, "summary": summary}],
            }
        )
        return type("Reply", (), {"content": content})

    monkeypatch.setattr(news, "download", download)
    monkeypatch.setattr(ModelClient, "chat", chat)
    with TestClient(app) as c:
        if reason != "missing":
            get_runtime().change_model_config({"api_key": "fake-test-only"})
        path, _ = create(c, use_ai=reason != "disabled", tools=["search_web", "send_digest"])
        result = c.post(path + "/dry-run?version=1").json()
        text = result["preview"]
        assert "新闻摘录" in text and "必应新闻 暂不可用" in text and ARTICLE in text
        assert "untrusted" not in text and "do-not-leak" not in text
        assert "AI 简报" not in text and "example.com" not in text


CAMPUS_QUERY = "高校招生、竞赛和奖学金"


def free_collector(query=CAMPUS_QUERY, limit=5):
    spec = SpecDraft(name="测试", prompt="高校周报", news_query=query, news_limit=limit)
    return news.NewsCollector(spec, datetime.now(UTC), free=True)


def test_free_campus_split_partial_and_dedup(monkeypatch):
    collector = free_collector(limit=3)
    assert collector.topics == ["高校招生", "竞赛", "奖学金"]

    def get(url, *args):
        if "google.com" in url:
            raise TimeoutError()
        for topic, title in zip(
            collector.topics,
            ["某大学招生简章", "全国大学生竞赛报名通知", "国家奖学金评审公示"],
            strict=True,
        ):
            if quote(topic) in url:
                return rss(collector.now, "https://test.edu.cn/" + quote(topic), title=title)
        return rss(collector.now, days=8, title="大学招生简章")

    monkeypatch.setattr(news, "download", get)
    collector.accept(collector.search(collector.plan(news.ToolName.SEARCH_WEB)))
    assert [r["topic"] for r in collector.selected()] == collector.topics
    assert len(collector.items) == 3
    assert "Google 新闻 暂不可用。" in collector.warnings
    assert collector.plan(news.ToolName.READ_FEED) is None


@pytest.mark.parametrize(
    ("title", "days"), [("职业赛车竞赛", 0), ("大学生竞赛通知", 8), ("大学生竞赛通知", -1)]
)
def test_free_ignores_unrelated_and_out_of_window(monkeypatch, title, days):
    collector = free_collector()
    monkeypatch.setattr(news, "download", lambda *args: rss(collector.now, title=title, days=days))
    result = collector.search(collector.plan(news.ToolName.SEARCH_WEB))
    assert not result["results"]
    assert "未命中" in result["report"]
    assert collector.plan(news.ToolName.FETCH_PAGE) is None
    assert not collector.warnings


def test_free_site_constraint_and_web_fallback(monkeypatch):
    collector = free_collector("奖学金 site:test.edu.cn")

    def get(url, *args):
        assert url.startswith("https://www.bing.com/")
        host = "dept.test.edu.cn" if "/search?format=" in url else "nottest.edu.cn"
        return rss(collector.now, "https://" + host + "/notice", title="校级奖学金评审公示")

    monkeypatch.setattr(news, "download", get)
    result = collector.search(
        {"query": collector.query, "domains": ["www.bing.com"], "max_results": 5}
    )
    assert [a["url"] for a in result["results"]] == ["https://dept.test.edu.cn/notice"]
    assert "索引时间" in result["results"][0]["source"]
    assert collector.plan(news.ToolName.READ_FEED) is None


def test_campus_notice_priority():
    assert not news.NOTICE.search("大学招生形势变化，申请者增加")
    assert news.NOTICE.search("大学招生申请指南")


@pytest.mark.parametrize(
    ("mode", "label", "winner"),
    [
        ("recent", "最新优先", "行业快讯"),
        ("popular", "热点优先", "多家媒体报道"),
        ("authority", "权威优先", "研究报告"),
        ("combined", "综合推荐", "人工智能新成果"),
    ],
)
def test_four_rankings(mode, label, winner):
    from app.services.intent import infer

    hints = infer("汇总" + label + "净水器新闻")
    assert hints["ranking"] == mode and hints["news_query"] == "净水器"
    now = datetime.now(UTC)

    def row(title, host, hours, position):
        return {
            "title": title,
            "url": "https://" + host + "/a",
            "source": host,
            "via": "必应新闻",
            "position": position,
            "published": (now - timedelta(hours=hours)).isoformat(),
            "snippet": "人工智能",
        }

    rows = [
        row("行业快讯", "latest.com", 0, 8),
        row("研究报告", "lab.edu.cn", 68, 7),
        row("人工智能新成果", "nature.com", 1, 0),
    ]
    rows.extend(row("多家媒体报道", f"paper{i}.com", 6, 1) for i in range(5))
    spec = SpecDraft(name="测试", prompt="测试", ranking=mode, news_query="人工智能")
    for free in (True, False):
        collector = news.NewsCollector(spec, now, free=free)
        dataset = [dict(r, topic="人工智能") for r in rows] if free else rows
        collector.accept({"results": collector.rank(dataset, 10)})
        result = collector.selected()
        assert len(result) == 4
        assert result[0]["title"] == winner
        assert len(next(r for r in result if r["title"] == "多家媒体报道")["publishers"]) == 5


def test_authority_requires_matching_domain():
    assert news.authority({"url": "https://school.edu.cn.invalid/article", "source": "某大学"}) == 0
    assert news.authority({"url": "https://www.moe.gov.cn/article"}) == 1


@pytest.mark.parametrize("mode", list(news.RANK_LABELS))
def test_ranking_survives_save_and_preview(monkeypatch, mode):
    packet = rss(datetime.now(UTC) - timedelta(minutes=1))
    monkeypatch.setattr(news, "download", lambda *args: packet)
    monkeypatch.setattr(ModelClient, "chat", offline)
    with TestClient(app) as c:
        path, _ = create(c, ranking=mode, use_ai=False, tools=["search_web", "send_digest"])
        assert c.get(path).json()["ranking"] == mode
        text = c.post(path + "/dry-run?version=1").raise_for_status().json()["preview"]
        assert news.RANK_LABELS[mode] in text
        assert text.count(ARTICLE) == 1


@pytest.mark.parametrize("mode", ["free", "ai", "hybrid"])
def test_water_search_modes(monkeypatch, mode):
    calls = []

    def chat(self, messages, **kwargs):
        calls.append(messages)
        return type(
            "Plan", (), {"content": '["米家净水器","https://invalid.invalid","美的净水器"]'}
        )

    def fetch(url, *args):
        assert "invalid.invalid" not in url
        return rss(
            datetime.now(UTC) - timedelta(minutes=2), "https://product.cn/a", title="米家净水器新品"
        )

    monkeypatch.setattr(ModelClient, "chat", chat)
    monkeypatch.setattr(news, "download", fetch)
    with TestClient(app) as c:
        get_runtime().change_model_config({"api_key": "test-only"})
        path, _ = create(
            c, news_query="净水器竞品产品", search_mode=mode, search_depth="max", use_ai=False
        )
        text = c.post(path + "/dry-run?version=1").json()["preview"]
        assert text.count("https://product.cn/a") == 1 and "test-only" not in text
        assert len(calls) == int(mode != "free")
        if mode != "free":
            assert "DeepSeek 拆词检索" in text
        assert c.get(path).json()["search_mode"] == mode
        assert not c.get("/api/runs").json()


def test_missing_key_falls_back(monkeypatch):
    monkeypatch.setattr(ModelClient, "chat", offline)
    monkeypatch.setattr(
        news, "download", lambda *args: rss(datetime.now(UTC) - timedelta(minutes=1))
    )
    with TestClient(app) as c:
        path, _ = create(c, search_mode="ai", use_ai=False)
        text = c.post(path + "/dry-run?version=1").json()["preview"]
        assert "已尝试免费联网" in text and ARTICLE in text


def test_qwen_metadata_only(monkeypatch):
    from app.tools import ai_search

    now = datetime.now(UTC)
    stamp = now.astimezone(ai_search.CST).date().isoformat()

    def open_request(req, timeout):
        assert json.loads(req.data)["parameters"]["search_options"]["enable_source"]
        assert (
            req.full_url
            == "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
        )
        refs = [
            {"index": 1, "title": "净水器测评", "url": "https://product.cn/main"},
            {"index": 2, "title": "净水器", "url": "https://localhost/a"},
        ]
        content = json.dumps(
            [
                {"index": i, "date": stamp, "summary": "净水器价格", "url": "https://forged.cn"}
                for i in (1, 2, 3)
            ]
        )
        return io.BytesIO(
            json.dumps(
                {
                    "output": {
                        "search_info": {"search_results": refs},
                        "choices": [{"message": {"content": content}}],
                    }
                }
            ).encode()
        )

    monkeypatch.setattr(
        ai_search, "build_opener", lambda *_: type("O", (), {"open": staticmethod(open_request)})()
    )
    monkeypatch.setattr(news, "download", offline)
    with TestClient(app) as c:
        get_runtime().change_model_config(
            {"provider": "qwen", "model": "qwen-plus", "api_key": "test-only"}
        )
        path, _ = create(c, news_query="净水器", search_mode="ai", use_ai=False)
        text = c.post(path + "/dry-run?version=1").json()["preview"]
        assert "https://product.cn/main" in text and "千问联网" in text
        assert "localhost" not in text and "forged" not in text


def test_monthly_limit(tmp_path, monkeypatch):
    from app.tools import ai_search

    monkeypatch.setattr(ai_search, "LIMIT", 1)
    db = tmp_path / "limits.sqlite"
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    ai_search.reserve(db, stamp)
    with pytest.raises(ValueError, match="达上限"):
        ai_search.reserve(db, stamp)
    ai_search.reserve(db, stamp + timedelta(days=32))
