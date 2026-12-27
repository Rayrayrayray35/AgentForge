# AgentForge 新版工作台使用指南

双击学习资料下 SAD 文件夹内的 AgentForge.exe，保留程序窗口。浏览器未自动打开时访问 [本机工作台](http://127.0.0.1:8765/)。如果浏览器仍显示旧页面，按 Ctrl + F5 刷新。

## 1　登录和切换角色

登录页选择演示身份会自动填入账号，点击「登录」。点击左下角账户或窄屏右上角头像，可退出、换号、调整字号或切换浅色、深色及跟随系统模式。

| 演示身份 | 用户名 | 密码 | 操作 |
|---|---|---|---|
| 普通用户 | owner | owner123 | 创建、发布、运行、查看进度 |
| 审批人员 | approver | approver123 | 核对简报、批准或拒绝模拟投递 |
| 系统管理员 | admin | admin123 | 以上操作、全局定时、模型、备份与异常恢复 |

三个账号共用本机工作区，按操作权限区分角色。演示账号及密码公开，仅供本机课程演示。

## 2　完成第一份简报

1. 用普通用户登录。在「今天」选择「创建简报」，或按右上角加号。
2. 选「AI 行业日报」并点「生成草稿」。也可自行描述主题、频率和来源。首次体验可留空模型密钥。
3. 将频率改为「每周」，只选周一，选择北京时间 08:30。核对未来三次计划、负责人及「L1 · 投递前审批」。手动调整频率时，建议一并核对需求文字。
4. 点击「保存并预览」核对估算费用、内容和收件人。预览使用隔离环境，不生成正式运行。点「发布版本」并确认，再点「立即运行」。定时关闭期间，预览日期只作参考。
5. 打开审批查看进度。换成审批人员登录，点待办，核对收件人、版本、截止日期、简报内容和快照差异。批准前先复核弹窗，拒绝后本次不会投递。
6. 在「运行记录」核对「已模拟投递」、时间线、模拟回执与费用。按日期筛选时使用北京时间。不会发送真实邮件。

## 3　常用操作

- **查找与通知**　按 Ctrl + K 搜索简报、运行、审批。点铃铛进入待办，角标表示当前待审批数量。Esc 关闭面板。
- **保存与恢复**　编辑约 0.8 秒后自动暂存，保留 7 天。用相同浏览器、工作区与账号重新打开「创建简报」或原简报，选择恢复或丢弃。隐私窗口或清理浏览器数据可能丢失暂存，请及时保存正式草稿。
- **修改与归档**　在「我的简报」打开记录，点「编辑配置」。保存修订会生成新版本，需要再次校验和发布。归档会取消待审批并保留历史记录。
- **定时**　管理员在首页或系统中心启用，影响所有已发布简报。关闭网页后，运行窗口仍在即可继续调度。电脑关机或程序退出期间不补跑。月末计划遇到短月会跳过缺失日期，跨月无法准确表示时请选北京时间 08:00 后。
- **异常处理**　管理员在「系统中心」查看近七天趋势、最近异常、调度状态和备份。请求超时先查运行记录，再决定是否重试。恢复备份会覆盖当前数据，程序在恢复前创建副本。备份文件位于 data/backups。
- **模型与数据**　来源及投递为模拟。上游已接入 DeepSeek 和通义千问客户端，配置有效密钥后可能发送需求与摘要数据并产生供应商费用。本机数据库与备份可能保存明文密钥。演示请留空，避免提交敏感资料或公开分享数据库。
- **退出**　保存草稿后回到程序控制台按 Ctrl + C。迁移或备份时应先停止程序，将 EXE 与同目录 data 文件夹一起复制。

## 4　版本验收

已在隔离数据库对 Windows 打包程序进行本机 Chrome 演练，包含三角色、草稿恢复、预览、发布、批准与拒绝、历史版本、模拟过期、收件人不匹配、503 响应、全局搜索、备份恢复、归档取消及 320–1440 像素布局抽查。截图来自独立演示数据。未进行真实外部模型联测、真人 SUS、读屏器或完整跨浏览器认证。


## 页面与 API

| 页面 | 调用 | 展示及限制 |
|---|---|---|
| 简报工作室 | GET /api/specs，POST /api/specs/draft，POST /api/specs，GET /versions，POST /revisions、/validate、/publish（后四项接在 /api/specs/{id} 下） | name、prompt、owner_id、schedule、tools、autonomy_level，按 status 和 version 推进。前端先校验必填字段、Cron 范围与投递工具，服务端 errors 和 422 定位到字段。|
| 运行记录 | POST /api/runs，GET /api/runs，GET /api/runs/{id}/trace | 传入 spec_id、spec_version 与独立幂等键，按 Run.state 展示执行状态。总额来自 Run.cost_usd，时间线取自实际调用、策略和运行时间。|
| 审批队列 | GET /api/approvals，GET /api/runs/{id}/trace，POST /api/approvals/{id}/approve 或 /reject | preview、recipient、policy_reason、expires_at 和 trace.diff。仅当 Run、Trace、Approval 一致、策略允许且处于有效待审批状态时开放操作。|

界面区分 404 记录缺失、409 状态冲突、422 字段错误、429 限流、5xx 服务异常与网络错误。提交后重读列表，不在前端直接调用投递工具。L2 在同一版本有 3 次无异常投递记录后，才可自动模拟投递给本人。归档会取消该简报的全部待审批运行。桌面启动器默认要求演示账号登录，开发服务可通过 AGENTFORGE_REQUIRE_AUTH=1 开启相同策略。

## 开发与复测

以下命令从仓库根目录开始，在 PowerShell 中运行。安装后端测试依赖时需显式补充 httpx。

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

在空白测试实例运行冒烟测试，避免修改日常演示数据。第一个窗口在仓库根目录运行 `./frontend/node_modules/.pack/release/AgentForge.exe --port 8784 --no-browser --db "$env:TEMP/agentforge-$([guid]::NewGuid()).sqlite3"`。第二个窗口在 frontend 运行 `npm run smoke`。默认使用本机 Chrome。可通过环境变量 SHOTS 指定已有截图目录。真实接口覆盖主要流程，过期、收件人不一致和 HTTP 503 由浏览器测试拦截模拟。测试结束后在第一个窗口按 Ctrl+C。

## 初版截图存档

[初始页面](home.png) · [简报配置](studio.png) · [运行时间线](runs.png) · [审批预览](approvals.png) · [快照差异](diff.png) · [移动端](mobile.png)
