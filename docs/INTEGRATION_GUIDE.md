# 外设集成指南

本文档说明核心项目 `local-ai-test-center` 与五个外设项目的接入方式、运行命令、已知限制和回滚步骤。所有命令在仓库根目录用 PowerShell 5.1 执行。

## 目标与边界

- 核心运行时不被外设依赖，外设也不会被核心自动启动。
- 适配器只做数据转换，不修改核心客户端、不改变 `reports/web-results.json` 的结构。
- 除特别说明外，适配器不访问网络、不读取 `.env` 或任何密钥文件。
- 外部项目默认位于 `D:\练手练习\ai-外包\`；下文用 `<外设根目录>` 表示可替换路径。

## 目录

```text
integrations/
├─ report_adapter.py        # 核心结果 → report-generator 输入
├─ archive_results.py       # 核心结果 → reports/history/
├─ dataset_adapter.py       # 异常数据集 → 可审计转换目录
├─ streamlit_adapter.py     # 核心结果 → Streamlit 组件输入
├─ config.mock.json         # 指向本地 Mock 的核心配置
├─ mock/scenarios.ollama.json
└─ streamlit/
   ├─ viewer.py             # 可选查看器（读取转换后的 JSON）
   └─ run.ps1               # 回环绑定 + 关闭遥测的启动脚本
```

## 1. 运行核心测试并归档

```powershell
python -m pytest -m api --run-api
python -m integrations.archive_results reports\web-results.json
```

归档文件写入 `reports\history\`。核心本身没有历史机制；每次运行仍会覆盖 `reports\web-results.json`，历史只来自归档目录。重复 `run_id` 或同名文件会自动追加序号，不会覆盖旧文件。 多个归档进程可以安全写入同一目录；只有完整写完的 JSON 才会发布。非 Windows 的归档目录需支持同目录硬链接，无法安全写入时命令会报错，不降级为覆盖。

## 2. 报告生成器

```powershell
python -m integrations.report_adapter reports\web-results.json --output-dir reports\report-input
$env:PYTHONPATH = "<外设根目录>\test-report-generator\src"
$inputs = (Get-ChildItem reports\report-input\*.json).FullName
python -m report_generator $inputs --output-dir reports\report-output
```

多次运行时按时间顺序传文件，最后一个必须是“当前运行”；通配符顺序不保证，建议显式列出文件。

- `report_adapter` 把 pytest 的 `nodeid/outcome/秒` 转换为报告所需的 `case_id/status/毫秒`。
- 输出文件名为 `run-可读片段-SHA256.json`，以完整 `run_id` 区分，原 ID 在 JSON 中不变。同一 ID 重导出覆盖其带哈希的新文件；旧版无哈希导出文件不会自动删除或迁移。整目录重导出时请使用新输出目录，以免后续报表重复读到旧文件。
- 只要 pytest 有收集错误，报告都会追加一条 `COLLECTION_ERROR` 汇总；已经执行的用例保留原状。核心结果只有错误数量，外设无法恢复具体收集错误。
- 核心没有 `started_at` 和 `target`：前者用 `finished_at - summary.duration` 推导，后者默认取 `config.json` 的 `ollama:<model>@<base_url>`；可用 `--target` 覆盖。
- 命令行运行产生的 `run_id` 可能为空；这种结果会被拒绝，请通过 Web 控制台运行或注入 `LATC_RUN_ID`。
- 空运行会合成 `NO-TESTS` 或 `COLLECTION-ERROR` 用例，满足报告生成器“至少一条结果”的要求。

## 3. Mock API

```powershell
$env:PYTHONPATH = "<外设根目录>\mock-api-server\src"
python -m mock_api_server --config integrations\mock\scenarios.ollama.json
```

另开一个窗口：

```powershell
$env:LATC_CONFIG = "integrations\config.mock.json"
python -m pytest -m api --run-api --case-id addition
```

- `LATC_CONFIG` 只影响配置选择；显式传入的 `--config` 路径优先于环境变量，环境变量优先于默认 `config.json`。
- Mock 只监听回环地址；场景覆盖 `addition`、`capital`、`json`、超时、429、500、慢响应和 `/api/tags`。
- `send_prompt` 不校验 HTTP 状态码，429/500 不会抛异常；需要验证错误映射时使用 `request_chat`/`chat`。
- 请求记录写入 `integrations\mock\logs\requests.jsonl`，敏感头会被脱敏；已确认不会记录 `Authorization`。
- 使用完毕后按 `Ctrl+C` 停止；若端口被占用，先确认监听进程再结束。

## 4. 异常数据集

```powershell
python -m integrations.dataset_adapter "<外设根目录>\ai-api-exception-dataset\data\cases.json" --output reports\dataset-catalog.json --report reports\dataset-conversion.md
```

真实数据集转换结果：

| 项目 | 数量 |
| --- | ---: |
| 案例总数 | 204 |
| 可提取提示词（草稿） | 185 |
| Mock 场景草稿 | 102 |
| Mock 需人工编写 | 64 |
| Mock 不支持 | 38 |
| 核心可直接执行 | **0** |

限制必须明确：

- 数据集只描述预期行为，没有机器可校验的断言；所有案例都需要人工补充核心规则，不能直接写入 `data\test_cases.json`。
- 153 条案例的请求体与其他案例完全相同，Mock 无法仅凭 `method/path/body` 区分；HTTP 与网络场景必须在独立 Mock 进程中逐条回放。
- Mock 不支持连接拒绝、连接阶段超时、DNS 失败、TLS 握手失败、TCP reset、响应截断。
- 业务异常只提供 `simulation` 参数，完整响应体需要人工编写。
- 转换目录不会复制请求头，`Authorization` 等字段不会进入输出。

## 5. Streamlit 组件复用

```powershell
python -m integrations.streamlit_adapter reports\web-results.json --history-dir reports\history --output reports\streamlit-view.json
powershell -NoProfile -ExecutionPolicy Bypass -File integrations\streamlit\run.ps1 -StreamlitProject "<外设根目录>\streamlit-test-ui"
```

浏览器访问 `http://127.0.0.1:8501`。启动脚本会：

- 设置 `STREAMLIT_SERVER_ADDRESS=127.0.0.1`，只绑定回环地址；
- 设置 `STREAMLIT_BROWSER_GATHER_USAGE_STATS=false`，关闭遥测；
- 设置 `STREAMLIT_SERVER_HEADLESS=true`，不自动打开浏览器；
- 把外设组件库加入 `PYTHONPATH`，不改动外设源码。

视图数据只包含 `status`、`duration_ms` 等真实字段；核心没有 `domain`/`severity`，适配器不会伪造。当前只复用 `status_display`、`charts`、`history`、`json_viewer` 四个组件，筛选器、任务卡片等仍使用外设自带的虚构演示数据。

## 6. 知识库

`ai-api-testing-knowledge-base` 保持独立：不复制内容、不建立运行时依赖。需要引用时在文档中链接其原位置，避免知识库更新后出现两份不一致的副本。

## 运行模式对照

| 模式 | 选择方式 | 用途 | 注意事项 |
| --- | --- | --- | --- |
| 真实 Ollama | 默认 `config.json` | 验证真实模型与网络 | 需要本地模型服务 |
| Mock | `LATC_CONFIG=integrations\config.mock.json` | 稳定复现错误与超时 | 不要同时占用 8000 端口 |
| 数据集草稿 | `integrations.dataset_adapter` 输出 | 人工筛选提示词与异常行为 | 0 条可直接执行 |
| Streamlit 查看 | `streamlit-view.json` | 查看通过率、延迟、历史 | 只读展示，不触发测试 |

## 回滚

1. 删除环境变量覆盖：
   ```powershell
   Remove-Item Env:LATC_CONFIG -ErrorAction SilentlyContinue
   ```
2. 停止 Mock / Streamlit 进程，确认端口已释放。
3. 仅删除本次生成的产物（不要删除整个 `reports`）：
   ```powershell
   Remove-Item reports\dataset-catalog.json, reports\dataset-conversion.md, reports\streamlit-view.json -ErrorAction SilentlyContinue
   ```
4. 代码层面全部是新增文件；`app\config.py` 的 `LATC_CONFIG` 覆盖是可选行为，不设置时与原逻辑一致。若不再需要该能力，再回退 `app\config.py` 和 `app\doctor.py` 的环境变量支持。

## 验证

```powershell
$env:REPORT_GENERATOR_SRC = "<外设根目录>\test-report-generator"
$env:MOCK_API_SERVER_SRC = "<外设根目录>\mock-api-server"
$env:EXCEPTION_DATASET_SRC = "<外设根目录>\ai-api-exception-dataset"
$env:ST_TEST_UI_SRC = "<外设根目录>\streamlit-test-ui"
python -m pytest -q -o addopts=
```

未设置外部项目环境变量时，外部契约测试会跳过，核心测试仍应全部通过。

## 未纳入本次范围

- 外设项目的打包元数据（`pyproject.toml`）与独立发布。
- 跨项目 CI：五个外设不在本仓库，且未配置远程地址；当前只在本地用 `*_SRC` 运行契约测试。
- 核心结果新增 `started_at`、`target`、业务 `category`、`error_code` 等字段；这会改变结果 schema，需单独评审。
- 将 204 条异常数据集自动转成可执行断言；数据集中没有机器可校验的期望答案。

## 已知限制

- 核心结果不记录 `started_at`、`target`、业务 `category`、`error_code`；报告适配器只能推导或按测试文件归类。
- 核心没有内置历史；跨运行趋势依赖 `reports\history\`。
- 数据集适配器不会自动生成断言，也不会伪造完整响应体。
- Streamlit 查看器依赖外设的 `st_test_ui` 包和 Python 3.11+；核心 `requirements.txt` 不包含 Streamlit。
