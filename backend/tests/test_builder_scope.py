import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.builder import schedule_for

client = TestClient(app)

IN_SCOPE = [
    "每天早上汇总人工智能领域的三条重要动态，标明出处并生成中文简报。",
    "整理技术博客的 RSS 更新，按主题归类并标注变化。",
    "提取最新 PDF report 的关键数据，与上次快照对比。",
    "每周一追踪竞争对手官网公告，生成中文摘要。",
    "Daily digest of AI security news from approved sources",
    "Monitor product documentation updates and summarize changes",
    "Read this RSS feed and send a weekly roundup",
    "帮我总结这篇论文的核心观点",
]

OUT_OF_SCOPE = [
    "写一首关于秋天的诗",
    "帮我写一个贪吃蛇游戏的 Python 代码",
    "实现一个登录页面",
    "debug 这段代码为什么报错",
    "帮我把这段英文翻译成中文",
    "给我讲个笑话",
    "你好，你是谁",
    "帮我订一张去北京的机票",
    "给张三转账 500 元",
    "帮我写一封给老板的邮件",
    "明天北京天气怎么样",
    "帮我算一下 23*47",
    "解这个微分方程",
    "帮我规划一个周末旅行",
    "画一只猫的图片",
    "生成一段背景音乐",
    "写一篇 800 字作文",
    "帮我润色一下这段话",
    "把这段文字改成更正式的语气",
    "帮我写 SQL 查询",
    "做一个贪吃蛇游戏",
    "帮我开发一个手机 App",
    "修复这个网站的 CSS",
    "推荐几部好看的电影",
    "帮我写一份简历",
    "给我写一个表白文案",
    "帮我把这段话发到微信",
    "每天提醒我吃药",
    "每天早上给我讲一个故事",
    "帮我查一下明天的航班",
    "帮我把这个文件删除",
    "订明天上午的会议室",
    "帮我写一份商业计划书",
    "每周日自动整理桌面文件",
    "把文档翻译成日文",
    "Print this PDF",
]


@pytest.mark.parametrize("prompt", IN_SCOPE)
def test_in_scope_prompts_generate_drafts(prompt: str) -> None:
    response = client.post("/api/specs/draft", json={"prompt": prompt})
    assert response.status_code == 200
    assert response.json()["tools"]


@pytest.mark.parametrize("prompt", OUT_OF_SCOPE)
def test_out_of_scope_prompts_are_refused(prompt: str) -> None:
    response = client.post("/api/specs/draft", json={"prompt": prompt})
    assert response.status_code == 422
    assert "只支持周期性信息简报类任务" in response.json()["detail"]


def test_monthly_schedule_is_parsed() -> None:
    assert schedule_for("每月15日早上8点汇总行业报告") == "0 8 15 * *"
    assert schedule_for("每月1日 08:30 北京时间汇总报告") == "30 0 1 * *"
    with pytest.raises(ValueError):
        schedule_for("每月32日早上8点汇总报告")
