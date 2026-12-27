# AgentForge 前端使用与验收

> **当前本地部署（2026-12-28）**：桌面 `启动AgentForge.cmd` 启动最新工作区项目，地址为 `http://127.0.0.1:8865`，需要先登录（`owner/owner123`、`approver/approver123`、`admin/admin123`）；登录后包含模型设置与系统中心。以下步骤保留最初前端演示记录，最新操作以 [Prototype](../final/PROTOTYPE.md) 为准。

## 2026-12-28 视觉刷新

按 GitHub `anthropics/skills` 的 `frontend-design` 指南做了一次布局与视觉方向调整，新增 `frontend/src/theme.css`：

- 登录页改为「杂志封面 + 登录表单」双栏：左侧深色封面说明 Briefing → Spec → Run → Approve 的流程，右侧保留角色说明、演示账号与表单。
- 工作区改为左侧深色索引栏：导航、连接状态、用户与刷新/退出集中在一列；主区域增加当前页面与日期顶栏。
- 颜色与字体：矿物绿底、墨绿索引栏、钴蓝主操作、黄油色导航强调；标题使用衬线展示字体，正文使用无衬线字体。
- 预算与定时状态改为一条有边界的「工作区状态带」；主要填写卡片用偏置阴影强化，其余卡片保持安静。
- 响应式：窄屏时索引栏折叠为顶部横向导航；登录页上下堆叠；已检查 1440px 与 390px 无横向溢出。

截图：[登录页](login-refresh.png) · [简报工作室](studio-refresh.png)


丁子峻 · 2454357 · [任务 #3](https://github.com/Rayrayrayray35/AgentForge/issues/3)

## 演示步骤

1. 在 SAD 文件夹中双击 AgentForge.exe。保留运行窗口，访问 [简报工作室](http://127.0.0.1:8765/)。重复打开会复用现有的本机演示服务。
2. 选择「使用示例 → AI 行业日报」或输入需求，点「生成草稿」。模板会覆盖下方配置，按需改名、选择工具、检查 Cron 和自主级别。生成器默认每天 08:00 UTC，不会自动理解所有自然语言时间。
3. 保留「快照对比」「简报投递」和 L1。点「保存并校验 → 试运行 → 关闭预览 → 发布版本 → 立即运行」。试运行不投递、不写入正式运行和账本。默认手动触发，右上可启用定时。Cron 使用 UTC，时间线使用本机时区。生成时明确输入「北京时间每周一 08:30」会换算为 UTC，请核对计划。
4. 在运行详情核对版本、策略、工具调用与成本。点「前往审批」，检查收件人、截止时间、预览和快照对比。完整预览由后端提供，审批与内容指纹绑定。快照按源数据行比较，首轮可能全部为新增。
5. 选择批准或拒绝并确认。批准只代表审批决定，最终结果以运行状态和模拟回执为准。重复运行可观察无变化的快照。修改已保存的配置会生成新版本。
6. 返回工作室，在「我的简报」选择已保存项目，在配置标题右侧选择版本。旧版本只能查看。不同页面可用右上角刷新按钮同步记录。
7. 关闭控制台或按 Ctrl+C 结束服务。默认桌面版在程序旁的 data/agentforge.sqlite3 保存记录。备份时请先退出程序。另开测试端口时通过 --db 指定独立数据库，否则仅保存在内存。仅使用演示数据，避免输入个人信息。请勿将本机服务开放给其他用户。

## 页面与 API

| 页面 | 调用 | 展示及限制 |
|---|---|---|
| 简报工作室 | GET /api/specs，POST /api/specs/draft，POST /api/specs，GET /versions，POST /revisions、/validate、/publish（后四项接在 /api/specs/{id} 下） | name、prompt、owner_id、schedule、tools、autonomy_level，按 status 和 version 推进。前端先校验必填字段、Cron 范围与投递工具，服务端 errors 和 422 定位到字段。|
| 运行记录 | POST /api/runs，GET /api/runs，GET /api/runs/{id}/trace | 传入 spec_id、spec_version 与独立幂等键，按 Run.state 展示执行状态。总额来自 Run.cost_usd，时间线取自实际调用、策略和运行时间。|
| 审批队列 | GET /api/approvals，GET /api/runs/{id}/trace，POST /api/approvals/{id}/approve 或 /reject | preview、recipient、policy_reason、expires_at 和 trace.diff。仅当 Run、Trace、Approval 一致、策略允许且处于有效待审批状态时开放操作。|

界面区分 404 记录缺失、409 状态冲突、422 字段错误、429 限流、5xx 服务异常与网络错误。提交后重读列表，不在前端直接调用投递工具。L2 在同一版本有 3 次无异常投递记录后，才可自动模拟投递给本人。归档会取消该简报的全部待审批运行。演示服务没有真实身份认证。

## 开发与复测

本分支基于运行时提交 1e9fc87。仅使用当前远程 main 会缺少审批与 Trace 功能。以下命令从仓库根目录开始，在 PowerShell 中运行。安装后端测试依赖时需显式补充 httpx。

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -e "./backend[dev]" httpx pyinstaller
Set-Location frontend
npm ci
npm run build
Set-Location ..
./frontend/desktop/build.ps1
```

打包输出在 frontend/node_modules/.pack/release/AgentForge.exe，复制到 SAD 文件夹使用。前端独立开发时在 backend 运行 .venv/Scripts/python -m uvicorn app.main:app，另一个窗口在 frontend 运行 npm run dev。Vite 代理到 127.0.0.1 的 8000 端口。

在空白测试实例运行冒烟测试，避免修改日常演示数据。第一个窗口在仓库根目录运行 `./frontend/node_modules/.pack/release/AgentForge.exe --port 8784 --no-browser`。第二个窗口在 frontend 运行 `npm run smoke`。默认使用本机 Chrome。可通过环境变量 SHOTS 指定已有截图目录。真实接口覆盖主要流程，过期、收件人不一致和 HTTP 503 由浏览器测试拦截模拟。测试结束后在第一个窗口按 Ctrl+C。

## 答辩截图

[初始页面](home.png) · [简报配置](studio.png) · [运行时间线](runs.png) · [审批预览](approvals.png) · [快照差异](diff.png) · [移动端](mobile.png)
