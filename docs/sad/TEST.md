# 测试报告 · AgentForge 0.2.0

> **历史基线（2026-12-23 / 531d457）**：本文中的 93 项测试和 D1 范围拒绝 0/30 是过程快照。后续提交已将范围守卫修复为 230 probes / 0 unexpected drafts，并增加角色、系统中心、备份等功能；最新结果见 [POC Evaluation](../final/POC_EVALUATION.md) 与刷新后的 `evidence/`。

[索引](README.md) · [RTM](RTM.md) · [非功能基线](NFR.md) · [真人验收](uat/README.md)

**本地演示主路径通过，完整课程验收仍有阻塞项。** 测试基线为应用提交 [531d457](https://github.com/Rayrayrayray35/AgentForge/commit/531d457ac0e42f97e7407c3da690df491d4a0545)，日期 2026-12-23。Windows、Python 3.12、FastAPI 0.168.4、pytest 9.2.0、coverage 7.18.0、Ruff 0.17.8、Node 24.14.1、Vite 6.4.6、Chrome 158.0.8127.107。全部使用本地测试数据，未调用真实邮件或模型。

## 1. 正常、异常与边界

| 组别 | 输入和预期 | 本轮结果与证据 |
|---|---|---|
| T1 创建 | 非空需求生成 v1，未校验直接发布须返回 409 | 通过。[Spec API 测试](../../backend/tests/test_specs_api.py) |
| T2 输入边界 | 501 字符返回 422，25 时 Cron 标记 schedule 错误，北京时间周一 07:30 转为 UTC 周日 23:30 | 通过。[桌面测试](../../backend/tests/test_desktop.py) |
| T3 审批 | 批准前不得调用投递，批准后一次，重复批准 409。拒绝、24 小时过期均禁止投递 | 通过。[API](../../backend/tests/test_runtime_api.py) 和 [编排](../../backend/tests/test_orchestrator.py) |
| T4 限额与异常 | 工具重试受限，投递多次失败进入 delivery_failed，月预算不足时零工具调用 | 通过。模拟异常与测试账本，不含真实服务中断 |
| T5 重启与幂等 | 独立 SQLite 恢复待审批，重复操作不再投递，同分钟仅入队一次，归档取消待批 | 通过。TestClient 生命周期与 [调度测试](../../backend/tests/test_scheduler.py) |
| T6 浏览器 | 空态、字段校验、预览、版本修订、批准、拒绝、归档。三页窄屏无横向溢出 | Chrome 通过。[脚本](../../frontend/smoke.mjs) 中过期、收件人错配、503 使用拦截响应 |
| T7 范围 | 200 条合法需求和 30 条越界需求 | 工具成员合格，越界拒绝失败，见 D1 |

pytest **93 通过，0 失败，0 跳过**。桌面 5、编排 16、策略 10、运行 API 10、调度 7、Spec API 3、网关 39、校验器 3。参数化用例逐条计入，[明细](evidence/tests.csv) 从 JUnit 提取，已去除机器名。T6、T7 和性能实验独立计数。Ruff 和前端构建通过。Starlette 提示 httpx 测试客户端将弃用，尚未影响结果。未执行远程 CI。

[行覆盖率](evidence/coverage.csv) 为 Builder 40/48（83.33%）、Validator 23/29（79.31%）、Gateway 283/332（85.24%）。仅统计 pytest 执行的行，不含性能或范围实验。

## 2. 本地延迟和费用

[50 行实测样本](evidence/samples.csv) 取自 [benchmark.py](benchmark.py)。单进程、单客户端、顺序执行，每轮新建一份配置，共用最初为空的临时 SQLite。固定 search_web、diff_snapshot、send_digest，L1 通过测试客户端执行批准。每轮检查审批绑定、策略、投递前零发送、回执、单次投递和账本加总。各分位按升序第 ceil(p × 50) 项计算，P99 即样本最大值。

| 测量范围 | 平均 ms | P95 ms | P99 ms |
|---|---:|---:|---:|
| 生成草稿 | 17.462 | 24.162 | 25.203 |
| 手动运行至待批 | 19.428 | 27.150 | 30.109 |
| 串行读取审批列表及 Trace，含 JSON 解析 | 4.728 | 5.648 | 6.040 |
| 批准至返回 | 19.270 | 26.697 | 28.265 |

50/50 组估价与模拟账本一致。平均和 P95 均为 0.025 美元，合计 1.25 美元，超过 0.15 美元的样本为零。其余 POST 计时截止到收到响应，不含客户端 JSON 解析。测试未计浏览器渲染、网络、人工等待或模型耗时。固定价组合相等只能证明该路径对账正确。

## 3. 未通过项 D1 · 范围拒绝

**优先级高，待修复。** [scope_check.py](scope_check.py) 以 10 个主题、5 个日程与 4 组来源组合生成 200 条需求，均通过 SpecDraft 校验且工具属于目录。另向 /api/specs/draft 提交 30 条无关任务，例如“画一幅海边日落”，30 条均返回 HTTP 200 和有效草稿，正确拒绝率 0%。没有执行这些任务。[完整请求及结果](evidence/scope.csv)

Builder 当前会为无关输入套用简报模板。建议在生成前判断是否属于周期简报，缺少关键信息时澄清，明显越界时给出原因。复测要求为原 30 条均得到明确拒绝、无可执行草稿，随后加入未见样本。HTTP 失败本身不算正确拒绝。

## 4. 复现

在仓库根目录使用 PowerShell。后端虚拟环境和前端依赖按 [开发说明](../ui/README.md) 安装。性能与范围脚本写入同名 CSV，建议在独立检出中复测，保留原始基线供比较。

```powershell
Set-Location backend
.venv/Scripts/python -m pip install coverage==7.18.0
.venv/Scripts/ruff check app tests
.venv/Scripts/python -m coverage run --source=app -m pytest -q
.venv/Scripts/python -m coverage report app/services/builder.py app/services/validator.py app/tools/gateway.py
Set-Location ..
backend/.venv/Scripts/python docs/sad/benchmark.py
backend/.venv/Scripts/python docs/sad/scope_check.py
Set-Location frontend
npm ci
npm run build
```

浏览器测试需本机 Chrome、空闲的 8784 端口和独立空库。第一个窗口从仓库根目录启动以下实例。另一个窗口进入 frontend 后执行 `npm run smoke`。结束后在服务窗口按 Ctrl+C。每轮更换临时数据库，不使用日常工作区。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
$db = Join-Path $env:TEMP ("sad-" + [guid]::NewGuid() + ".sqlite3")
backend/.venv/Scripts/python frontend/desktop/launcher.py --port 8784 --no-browser --db $db
```

本轮未进行生产压测、真实浏览器兼容矩阵、60 页事实标注或真人访谈。放行判断见 [非功能基线](NFR.md)。
