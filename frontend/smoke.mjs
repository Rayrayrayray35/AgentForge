// Only run against an empty, isolated workspace on port 8784.
import assert from "node:assert/strict";
import { chromium } from "playwright";
const url = "http://127.0.0.1:8784";
const b = await chromium.launch({ channel: process.env.CHROME || "chrome" });
const p = await b.newPage({
  viewport: { width: 1360, height: 900 },
  locale: "zh-CN",
});
const errors = [];
p.setDefaultTimeout(9000);
p.on("pageerror", (e) => errors.push(e.message));
const click = (name) =>
  p.getByRole("button", { name, exact: true }).first().click();
const see = (text) => p.getByText(text, { exact: true }).first().waitFor();
async function shot(name) {
  await p.mouse.move(0, 0);
  await p.waitForTimeout(280);
  if (process.env.SHOTS)
    await p.screenshot({
      path: process.env.SHOTS + "/" + name + ".png",
      fullPage: true,
    });
}
const json = (path) =>
  p.evaluate(async (path) => {
    const r = await fetch("/api/" + path, {
      headers: { "X-Auth-Token": localStorage.getItem("agentforge_token") },
    });
    if (!r.ok) throw Error("request failed " + path);
    return r.json();
  }, path);
const nav = (name) =>
  p.locator(".side nav a").filter({ hasText: name }).click();
const idle = () => p.locator(".loading").waitFor({ state: "hidden" });
async function login(role) {
  await see("登录本地工作区");
  await p.locator(".demo-accounts button").filter({ hasText: role }).click();
  await click("登录");
  await p.locator(".side").waitFor();
  await idle();
}
async function account() {
  await p
    .locator(".identity button:visible,.round.mobile:visible")
    .first()
    .click();
}
async function logout() {
  await account();
  await click("退出登录");
}
async function refresh() {
  await account();
  await click("刷新数据");
  await idle();
}
const confirm = () => p.locator("[role=alertdialog] button").last().click();
async function publish() {
  await click("发布版本");
  await confirm();
  await click("立即运行");
  await see("运行时间线");
}
async function size(width, name) {
  await p.setViewportSize({ width, height: 844 });
  await idle();
  await p.waitForTimeout(160);
  const extra = await p.evaluate(
    () =>
      Math.max(
        document.documentElement.scrollWidth,
        document.querySelector(".content")?.scrollWidth || 0,
      ) - innerWidth,
  );
  assert.ok(extra <= 1, name + " overflow " + extra);
}
try {
  await p.goto(url);
  await see("登录本地工作区");
  await shot("login");
  await login("普通用户");
  assert.equal((await json("specs")).length, 0, "Use a new, empty database");
  await shot("home");
  await click("创建简报");
  await click("生成草稿");
  await see("请先描述需要生成的简报");
  await click("AI 行业日报");
  await click("生成草稿");
  await p.getByLabel("简报名称", { exact: true }).fill("人工智能行业日报");
  await p.getByLabel("重复频率").selectOption("monthly");
  await p.getByLabel("执行时间").fill("07:30");
  await p.getByText(/跨日后无法/).waitFor();
  await p.getByLabel("执行时间").fill("08:30");
  await p.getByLabel("重复频率").selectOption("weekly");
  for (const name of ["周二", "周三", "周四", "周五"]) {
    const el = p.getByRole("button", { name, exact: true });
    if ((await el.getAttribute("aria-pressed")) === "true") await el.click();
  }
  await p.locator(".next-times time").nth(2).waitFor();
  await shot("config");
  await size(390, "plan");
  await shot("plan-mobile");
  await size(1360, "plan");
  await see("已暂存到此浏览器");
  await p.reload();
  await click("恢复草稿");
  await p.locator(".next-times time").nth(2).waitFor();
  await click("保存并预览");
  await see("试运行预览");
  await see("离线模拟 · 示例数据");
  assert.equal((await json("specs"))[0].schedule, "30 0 * * 1");
  assert.equal((await json("runs")).length, 0);
  await shot("studio");
  await publish();
  await shot("runs");
  await click("前往审批");
  await see("简报预览");
  assert.equal(
    await p
      .locator(".records button:not(:disabled)")
      .filter({ hasText: "批准投递" })
      .count(),
    0,
  );
  await logout();
  await login("审批人员");
  await see("批准投递");
  await p.locator(".toast").first().waitFor({ state: "hidden", timeout: 6000 });
  await shot("approve");
  await click("快照对比");
  await shot("diff");
  await click("批准投递");
  await confirm();
  await idle();
  const run = (await json("runs")).at(-1);
  assert.equal(run.state, "delivered");
  assert.equal(
    (await json("runs/" + run.id + "/trace")).tool_calls.filter(
      (t) => t.tool === "send_digest",
    ).length,
    1,
  );
  await logout();
  await login("系统管理员");
  await click("切换外观");
  await p.locator(".toast").first().waitFor({ state: "hidden", timeout: 6000 });
  await shot("night");
  await click("切换外观");
  await nav("我的简报");
  await p.locator(".brief-entry").first().click();
  await click("编辑配置");
  await p.getByLabel("简报名称", { exact: true }).fill("行业新闻");
  await click("保存草稿");
  await confirm();
  await click("校验并预览");
  await publish();
  await click("前往审批");
  await click("拒绝");
  await confirm();
  await idle();
  assert.equal((await json("runs")).at(-1).state, "rejected");
  await nav("我的简报");
  await p.locator(".brief-entry").first().click();
  await p.getByLabel("历史版本").selectOption("1");
  await click("打开最新版本");
  await click("立即运行");
  await click("前往审批");
  await see("批准投递");
  for (const [field, value] of [
    ["expires_at", "2020-01-01T00:00:00Z"],
    ["recipient", "unverified"],
  ]) {
    await p.route("**/api/approvals", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      data.at(-1)[field] = value;
      await route.fulfill({ response, json: data });
    });
    await refresh();
    if (field === "expires_at") {
      await see("已过期");
      assert.equal(await p.getByText("批准投递", { exact: true }).count(), 0);
    } else {
      await p
        .getByText(/不匹配|无法核验/)
        .first()
        .waitFor();
      assert.ok(await p.getByRole("button", { name: "批准投递" }).isDisabled());
    }
    await p.unrouteAll();
    await refresh();
    await see("批准投递");
  }
  await p.route("**/api/runs", (r) =>
    r.fulfill({ status: 503, json: { detail: "offline" } }),
  );
  await refresh();
  await p.getByText(/服务暂不可用/).waitFor();
  await p.unrouteAll();
  await refresh();
  await nav("今天");
  await shot("today");
  await click("通知中心");
  await click("关闭面板");
  await p.waitForTimeout(80);
  await p.keyboard.press("Control+k");
  await p.locator("dialog input").fill("行业");
  await p.keyboard.press("Escape");
  for (const w of [320, 390, 768, 1024, 1280, 1440]) {
    for (const tab of ["我的简报", "审批", "运行记录", "今天"]) {
      await nav(tab);
      await size(w, tab);
    }
    if (w === 390) await shot("mobile");
  }
  await p.locator(".manage button").filter({ hasText: "系统中心" }).click();
  await click("手动备份");
  await p
    .getByText(/已创建备份/)
    .first()
    .waitFor();
  await shot("system");
  await size(390, "system");
  await account();
  await p.locator("dialog button").filter({ hasText: "模型设置" }).click();
  await see("模型与 API");
  await click("测试连接");
  await see("请先填写 API Key，再测试连接。");
  await shot("model-check");
  await p.route("**/api/specs", (r) => r.abort("failed"));
  await refresh();
  await see("重新连接");
  await p.unrouteAll();
  await p
    .getByRole("button", { name: "重新连接" })
    .waitFor({ state: "hidden", timeout: 12000 });
  await idle();
  await size(390, "model");
  if (process.env.LIVE_NEWS === "1") {
    assert.equal((await json("model")).api_key_set, false);
    await size(1360, "model");
    await nav("今天");
    await testNews();
    await testCampus();
  }
  assert.deepEqual(errors, []);
  console.log(
    "PASS: three roles, drafts, scheduling, versions, approval, failure states, backups and responsive layouts",
  );
} catch (e) {
  await shot("failure");
  console.error((await p.locator("body").innerText()).slice(0, 700), errors);
  throw e;
} finally {
  await b.close();
}

async function testNews() {
  p.setDefaultTimeout(20000);
  let realActivity = false;
  p.on("response", (r) => {
    if (r.url().includes("/api/progress/") && r.status() === 200)
      realActivity = true;
  });
  const before = (await json("runs")).length;
  await click("创建简报");
  await p.locator("details.defaults summary").click();
  await p.getByLabel("默认数量").selectOption("7");
  await p.getByLabel("默认采集").selectOption("online");
  await p
    .locator("details.defaults")
    .getByLabel("简报格式")
    .selectOption("short");
  await size(390, "default settings");
  await size(1360, "default settings");
  await click("保存偏好");
  await p
    .getByLabel("简报需求")
    .fill("工作日早上八点半汇报三条人工智能领域热门新闻");
  await click("生成草稿");
  await p.getByLabel("搜索关键词").waitFor();
  const form = p.locator(".form .news-settings");
  assert.equal(await form.getByLabel("最多条数").inputValue(), "3");
  assert.equal(await form.getByLabel("简报格式").inputValue(), "short");
  assert.equal(await form.getByLabel("新闻排序").inputValue(), "popular");
  await click("专业模式");
  await see("工具目录");
  await shot("expert");
  await click("普通模式");
  await form.getByLabel("最多条数").selectOption("5");
  await see("需求与配置有差异");
  await shot("conflict");
  await click("按需求调整");
  assert.equal(await form.getByLabel("最多条数").inputValue(), "3");
  assert.equal(await p.getByLabel("搜索关键词").inputValue(), "人工智能");
  const time = await p.getByLabel("执行时间").inputValue();
  assert.equal(time, "08:30");
  await size(390, "live config");
  await shot("news-mobile");
  await size(1360, "live config");
  await shot("news-config");
  await click("保存并预览");
  await see("试运行预览");
  await idle();
  const digest = p.locator(".digest-reader").first();
  await digest.waitFor({ timeout: 4000 });
  const links = await digest
    .locator("a")
    .evaluateAll((links) => links.map((a) => a.href));
  console.log(
    "news",
    links.map((a) => new URL(a).hostname),
  );
  assert.ok(links.length > 0 && links.length <= 3);
  assert.equal(new Set(links).size, links.length);
  assert.ok(
    links.every((a) => a.startsWith("https://") && !a.includes("example.com")),
  );
  assert.equal((await json("runs")).length, before);
  assert.ok((await digest.innerText()).includes("未配置 API Key"));
  await digest.scrollIntoViewIfNeeded();
  await shot("news-preview");
  if (process.env.SHOTS)
    await digest.screenshot({ path: process.env.SHOTS + "/detail-news.png" });
  await size(390, "live preview");
  await digest.scrollIntoViewIfNeeded();
  await shot("news-brief-mobile");
  await size(1360, "live preview");
  await publish();
  await idle();
  await click("前往审批");
  await see("简报预览");
  assert.equal((await json("runs")).length, before + 1);
  assert.ok((await p.locator(".digest-reader .news-link").count()) > 0);
  await shot("news-record");
  assert.deepEqual(errors, []);
  assert.ok(realActivity, "no authenticated activity response");
  console.log(
    "PASS: live feeds, preferences, modes, progress, conflict resolution, citations and approval",
  );
}

async function testCampus() {
  await nav("今天");
  const before = (await json("runs")).length;
  await click("创建简报");
  await p
    .getByLabel("简报需求")
    .fill("每周一北京时间 18:00 汇总高校招生、竞赛和奖学金公告。");
  await click("生成草稿");
  const form = p.locator(".form .news-settings");
  const query = p.getByLabel("搜索关键词");
  await query.waitFor();
  assert.equal(await query.inputValue(), "高校招生、竞赛和奖学金");
  await form.getByLabel("最多条数").selectOption("5");
  const order = form.getByLabel("新闻排序");
  for (const key of ["recent", "popular", "authority", "combined"]) {
    await order.selectOption(key);
    assert.equal(await order.inputValue(), key);
  }
  const ai = form.getByRole("switch", { name: "AI 生成简报" });
  if ((await ai.getAttribute("aria-checked")) === "true") await ai.click();
  await click("保存并预览");
  await see("试运行预览");
  await idle();
  const digest = p.locator(".digest-reader").first();
  await digest.waitFor();
  assert.ok((await digest.innerText()).includes("综合推荐"));
  console.log((await digest.innerText()).slice(0, 1200));
  assert.deepEqual(await digest.locator(".digest-topic").allTextContents(), [
    "高校招生",
    "竞赛",
    "奖学金",
  ]);
  const links = await digest
    .locator("a")
    .evaluateAll((els) => els.map((a) => a.href));
  assert.ok(
    links.length >= 3 &&
      links.length <= 5 &&
      new Set(links).size === links.length,
  );
  assert.ok(
    links.every((a) => a.startsWith("https://") && !a.includes("example.com")),
  );
  assert.equal((await json("runs")).length, before);
  if (process.env.SHOTS)
    await digest.screenshot({
      path: process.env.SHOTS + "/campus.png",
      style: ".digest-reader { max-height: none !important; }",
    });
  await size(390, "campus mobile");
  console.log("PASS: free campus live preview", links.length);
}
