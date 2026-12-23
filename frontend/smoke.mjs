// Run against a disposable, empty local demo instance only.
import assert from "node:assert/strict";
import { chromium } from "playwright";
const url = "http://127.0.0.1:8784";
const json = async (path) => (await fetch(url + "/api/" + path)).json();
const browser = await chromium.launch({
  channel: process.env.CHROME || "chrome",
});
const p = await browser.newPage({
  viewport: { width: 1360, height: 900 },
  locale: "zh-CN",
});
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
p.on("dialog", (d) => d.accept());
p.setDefaultTimeout(5000);
const click = (name) => p.getByRole("button", { name, exact: true }).click();
const see = (text) => p.getByText(text, { exact: true }).first().waitFor();
const shot = async (name) => {
  await p.mouse.move(1, 1);
  await p.waitForTimeout(240);
  if (process.env.SHOTS)
    await p.screenshot({
      path: process.env.SHOTS + "/" + name + ".png",
      fullPage: true,
    });
};
const firstRun = async () => (await json("runs")).at(-1);
try {
  await p.goto(url);
  await see("本地演示");
  assert.equal(
    (await json("specs")).length,
    0,
    "Use a fresh demo server on port 8784",
  );
  await shot("home");
  await click("运行记录");
  await see("还没有运行记录");
  await click("审批队列");
  await see("暂无审批记录");
  await click("简报工作室");
  await click("生成草稿");
  await see("请先描述需要生成的简报");
  await p.getByLabel("使用示例").selectOption({ index: 1 });
  await click("生成草稿");

  await p.waitForFunction(
    () => document.querySelector("input[maxlength]").value.length > 0,
  );
  await p.getByLabel("简报名称").fill("人工智能行业日报");
  const cron = p.getByLabel("执行计划");
  await cron.fill("0 25 * * *");
  await click("保存并校验");
  await p.getByText("请输入有效的五段 Cron", { exact: false }).waitFor();
  await cron.fill("0 8 * * *");
  await click("保存并校验");
  await see("校验通过");
  await shot("studio");
  await click("试运行");
  await see("试运行预览 · 不投递、不计费");
  assert.equal((await json("runs")).length, 0);
  await click("关闭预览");
  await click("发布版本");
  await click("立即运行");
  await see("运行时间线");
  await shot("runs");
  const run = await firstRun();
  assert.equal(run.state, "awaiting_approval");
  assert.equal(
    (await json("runs/" + run.id + "/trace")).tool_calls.some(
      (t) => t.tool === "send_digest",
    ),
    false,
  );
  await click("前往审批");
  await see("批准投递");
  await shot("approvals");
  await click("快照对比");

  await p.locator(".plus").waitFor();
  await shot("diff");
  await click("批准投递");
  await see("已投递");
  assert.equal((await firstRun()).state, "delivered");
  assert.equal(
    (await json("runs/" + run.id + "/trace")).tool_calls.filter(
      (t) => t.tool === "send_digest",
    ).length,
    1,
  );
  await click("简报工作室");
  await p.getByLabel("简报名称").fill("人工智能行业动态");
  await click("保存草稿");
  await click("校验简报");
  await click("发布版本");
  await click("立即运行");
  await click("前往审批");
  await click("拒绝");
  await see("已拒绝");
  assert.equal((await firstRun()).state, "rejected");
  assert.equal((await firstRun()).spec_version, 2);
  await click("简报工作室");
  await p.getByLabel("历史版本").selectOption("1");
  await see("打开最新版本");
  await click("打开最新版本");
  await click("立即运行");
  await click("前往审批");
  await see("批准投递");
  await p.route("**/api/approvals", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.at(-1).expires_at = "2020-01-01T00:00:00Z";
    await route.fulfill({ response, json: data });
  });
  await click("刷新数据");
  await see("已过期");
  assert.equal(await p.getByText("批准投递").count(), 0);
  await p.route("**/api/runs", (r) =>
    r.fulfill({ status: 503, json: { detail: "offline" } }),
  );
  await click("刷新数据");
  await p.getByText(/服务暂不可用/).waitFor();
  await p.unrouteAll();
  await click("刷新数据");
  await see("批准投递");
  await p.route("**/api/approvals", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.at(-1).recipient = "unverified";
    await route.fulfill({ response, json: data });
  });
  await click("刷新数据");
  await p.getByText(/审批与运行记录不匹配/).waitFor();
  assert.equal(
    await p.getByRole("button", { name: "批准投递" }).isDisabled(),
    true,
  );
  await p.unrouteAll();
  await click("刷新数据");
  await p.setViewportSize({ width: 390, height: 844 });
  for (const name of ["审批队列", "运行记录", "简报工作室"]) {
    await p.locator("nav button").filter({ hasText: name }).click();
    await p.locator(".loading").waitFor({ state: "hidden" });
    assert.equal(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      true,
      name,
    );
  }
  await shot("mobile");
  await click("归档");
  await see("已归档");
  assert.equal((await firstRun()).state, "cancelled");
  assert.deepEqual(errors, []);
  console.log(
    "PASS: validation, publish, trace, diff, approve, revision, reject, history, expired & offline fixtures, 390px layout",
  );
} catch (e) {
  console.error((await p.locator("body").innerText()).slice(0, 1200), errors);
  throw e;
} finally {
  await browser.close();
}
