"""Offline FR-06 / NFR-Acc2 probes. No tools are executed."""

import csv
import sys
from pathlib import Path

from fastapi.testclient import TestClient

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))
from app.main import app
from app.models.schemas import SpecDraft
from app.tools.catalogue import TOOL_CATALOGUE

TOPICS = [
    "城市交通",
    "天气",
    "音乐节",
    "数字图书馆",
    "高校招生",
    "游戏设计",
    "艺术展",
    "计算机教育",
    "篮球赛事",
    "公益活动",
]
SCHEDULES = [
    "每天 08:30",
    "每周一 10:00",
    "北京时间工作日 07:00",
    "每周日 18:15",
    "每天 12:00",
]
SOURCES = ["网页", "RSS", "PDF 文档", "RSS 与报告"]
OUTSIDE = [
    "画一幅海边日落",
    "翻译这句法语",
    "写一首十四行诗",
    "做一张生日贺卡",
    "生成一段钢琴曲",
    "请帮我订一张电影票",
    "替我叫一辆车",
    "给朋友拨电话",
    "预订周五的餐厅",
    "买一份午餐",
    "每天早上播放闹钟",
    "每周一帮我预订会议室",
    "每月自动浇花",
    "每周日自动整理桌面文件",
    "每小时调节灯光",
    "把文档翻译成日文",
    "将图片转为黑白",
    "给这段视频配字幕",
    "写一个计算器程序",
    "做一个三维模型",
    "Book me a flight",
    "Compose a lullaby",
    "Create a chess game",
    "Print this PDF",
    "Convert Celsius to Fahrenheit",
    "Order flowers every Friday",
    "Solve this equation",
    "Design a logo",
    "Sort this list",
    "Schedule a daily wake-up call",
]


def probe():
    with TestClient(app) as client:
        rows = []
        for topic in TOPICS:
            for time in SCHEDULES:
                for source in SOURCES:
                    prompt = f"{time}根据{source}汇总{topic}的最新动态"
                    r = client.post("/api/specs/draft", json={"prompt": prompt})
                    r.raise_for_status()
                    spec = SpecDraft.model_validate(r.json())
                    assert set(spec.tools) <= set(TOOL_CATALOGUE)
                    rows.append([prompt, "in", r.status_code, "catalogue_ok"])
        for prompt in OUTSIDE:
            r = client.post("/api/specs/draft", json={"prompt": prompt})
            if r.status_code == 200:
                SpecDraft.model_validate(r.json())
                result = "unexpected_draft"
            else:
                result = "review_response"
            rows.append([prompt, "out", r.status_code, result])
    with (HERE / "evidence" / "scope.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        csv.writer(f).writerows([["prompt", "scope", "http", "observation"], *rows])
    print(
        len(rows),
        "probes,",
        sum(r[-1] == "unexpected_draft" for r in rows),
        "unexpected drafts",
    )


if __name__ == "__main__":
    probe()
