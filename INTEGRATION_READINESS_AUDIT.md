# local-ai-test-center 外围工程集成前兼容性审计

| 项 | 内容 |
| --- | --- |
| 审计日期 | 2026-10-30 |
| 审计对象 | 核心项目 `local-ai-test-center-ci` + 五个外围工程（位于 `D:\练手练习\ai-外包\`） |
| 审计基线 | 当前工作区状态（分支 `fix/false-positive-run-status`，含未提交改动；`app/results.py` 为未跟踪新文件） |
| 审计方式 | 只读代码检查 + 无副作用的内存内契约验证；未运行会写项目数据的脚本 |
| 约束遵守 | 未修改任何现有代码、`requirements.txt`、Git 分支/远程仓库/CI；未读取 `.env` 或真实密钥；未输出任何真实凭据 |
| 重要声明 | 外围工程“211 项测试通过”等数字来自其交付报告；本次审计未重跑外围测试。审计中实际执行的是：核心结果文件校验、报告生成器契约的内存内映射、Mock 场景配置的内存内校验、Streamlit 组件形状探测、Streamlit 运行时默认配置探测 |

---

## 实施进度（2026-10-30 更新）

审计结论保留为决策依据；以下为获批后的实际实施状态：

| 阶段 | 状态 | 产物 | 验证 |
| --- | --- | --- | --- |
| 1. 报告生成器 | 完成 | `integrations/report_adapter.py`、`integrations/archive_results.py` | 契约测试；真实结果 169 条端到端生成 HTML/JSON/CSV |
| 2. Mock API | 完成 | `integrations/config.mock.json`、`integrations/mock/scenarios.ollama.json`、`LATC_CONFIG` 覆盖 | 真实 Mock 进程 + 核心用例 3 passed；429/500/超时错误映射已确认 |
| 3. 异常数据集 | 完成（部分转换） | `integrations/dataset_adapter.py` | 204 条中 185 条提示词草稿、102 条 Mock 草稿、38 条明确不支持、**0 条可直接执行** |
| 4. Streamlit | 完成（不改外设源码） | `integrations/streamlit_adapter.py`、`integrations/streamlit/viewer.py`、`run.ps1` | 组件契约与 AppTest 渲染通过；真实启动仅绑定 `127.0.0.1`，遥测关闭 |
| 5. 知识库 | 保持独立 | 无代码依赖 | 仅在集成文档中引用 |

最终回归：未设置外部项目环境变量时 **200 passed，15 skipped**；设置四个 `*_SRC` 后 **206 passed，9 skipped**（共 215 项）。完整使用说明见 [docs/INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md)。

---

## 0. 执行摘要（先看结论）

| 外围项目 | 结论 | 一句话理由 |
| --- | --- | --- |
| test-report-generator | **READY WITH ADAPTER** | 离线、无网络、契约清晰；核心结果需一个字段映射适配器（已做内存内验证） |
| mock-api-server | **READY WITH ADAPTER** | 不改核心客户端即可接入；适配物是一份 Ollama 形状的场景 JSON + 切换 `base_url` |
| streamlit-test-ui | **NEEDS FIX** | 数据形状需适配器；且默认监听 `0.0.0.0`、默认开启使用统计上报，与其“本地/无遥测”声明不符，集成前必须先加配置修复 |
| ai-api-exception-dataset | **READY WITH ADAPTER** | 204 条不能直接变成核心测试输入；仅 64 条 `model_business_error` 可经转换器部分映射，HTTP/网络域应转成 Mock 场景 |
| ai-api-testing-knowledge-base | **KEEP SEPARATE** | 教学资产，无可安装包、无运行时接口；可复用的是思路而非代码 |

**总体风险等级：中。** 若把 Streamlit 按当前默认配置直接接入，风险升为**高**（局域网可访问 + 遥测外发）。

**推荐首批范围：** 先做“零核心代码改动”的报告生成器适配器；Mock 与数据集转换放在第二批；Streamlit 在完成本地化加固后再评估；知识库保持独立。

---

## 1. 核心项目现状

### 1.1 目录结构

```text
local-ai-test-center-ci/
├─ app/
│  ├─ cases.py            # 测试用例加载与规则校验
│  ├─ client.py           # Ollama HTTP 客户端、响应解析、请求日志
│  ├─ config.py           # config.json 加载与校验
│  ├─ doctor.py           # 环境自检 CLI
│  ├─ errors.py           # 项目异常体系
│  ├─ result_plugin.py    # pytest 结构化结果插件
│  ├─ results.py          # 结构化结果 schema + 校验（新增/未跟踪）
│  ├─ validation.py       # 回答规则（contains/regex/json）
│  └─ web.py              # 本地 Web 控制台 + pytest 子进程管理
├─ data/test_cases.json   # 提示词用例（id/prompt/rules）
├─ reports/               # 运行产物（HTML + JSON，被 .gitignore 忽略）
├─ tests/                 # 单元、故障模拟、真实 API、前端 DOM
├─ web/                   # 原生 HTML/CSS/JS 控制台
├─ config.json            # base_url / model / timeout / cases 路径
├─ pytest.ini             # testpaths=tests，默认生成 HTML 报告
├─ requirements.txt       # requests / pytest / pytest-html
└─ .github/workflows/tests.yml  # Python 3.10–3.14 矩阵
```

### 1.2 核心 API 请求流程

1. `app/config.py:49-90` 读取并校验 `config.json`，得到 `Settings(base_url, model, timeout_seconds, test_cases_path)`。
2. `app/client.py:91-115` 的 `send_prompt()` 组装 Ollama `/api/chat` 请求：
   `{"model": ..., "messages": [{"role": "user", "content": prompt}], "stream": false}`；若规则含 `json_object`，额外加 `"format": "json"`。
3. `app/client.py:69-89` 统一处理超时、连接失败、其他传输异常，并转换为项目异常。
4. `app/client.py:66-67` 设置 `session.trust_env = False`，避免本地请求被系统代理接管。
5. `app/web.py:113-144` 的 `get_bootstrap()` 在页面加载时额外请求 `/api/tags` 做健康检查。

### 1.3 响应解析流程

- `app/client.py:23-34` `check_response()`：要求 HTTP 200、合法 JSON、顶层为对象。
- `app/client.py:37-55` `extract_answer()`：要求 `message` 对象、`content` 字符串且去空白后非空。
- `app/client.py:127-139` `list_models()`：要求 `{"models": [{"name": "..."}]}`。
- `app/validation.py:42-65` 对回答执行 `contains_any` / `contains_all` / `regex` / `json_object` 规则。

**结论：核心客户端是 Ollama 形状，不是 OpenAI 形状。** 任何 Mock 若返回 `choices[0].message.content`，核心会报“响应中缺少 message 字段”。

### 1.4 异常处理机制

- `app/errors.py` 定义 `ConfigError` 与 `OllamaError` 子类：
  `OllamaConnectionError`、`OllamaTimeoutError`、`OllamaRequestError`、`OllamaHTTPError`、`OllamaResponseError`。
- 客户端把 `requests` 异常翻译为上述类型；响应结构错误使用 `OllamaResponseError`。
- Web 层按类型映射 HTTP 状态：`ValueError→400`、`RuntimeError→409`、`ConfigError→500`（`app/web.py:561-571`）。
- `app/doctor.py:22-40` 在 CLI 层捕获 `ConfigError` / `OllamaError` 并给出可读提示。

### 1.5 测试执行机制

- `app/web.py:47-110` `build_pytest_command()` 用参数数组构造 pytest 命令，不经过 shell。
- `app/web.py:348-429` `RunManager._execute()` 启动子进程，注入 `PYTHONUTF8=1` 与 `LATC_RUN_ID=<run_id>`，实时收集 stdout。
- `app/result_plugin.py:16-23` 通过 `--results-json` 注册收集器；`pytest_sessionfinish` 原子写入结果文件。
- `tests/conftest.py:14-59` 提供 `--run-api`、`--model`、`--api-timeout`、`--case-id`；未显式开启时真实 API 用例被跳过。
- `tests/test_api.py` 每个提示词执行三项断言：HTTP 200、响应契约、回答质量。

### 1.6 测试结果保存方式

- `app/results.py:36-61` `build_results_payload()` 生成固定结构：

```json
{
  "run_id": "...",
  "finished_at": "...",
  "exit_status": 0,
  "summary": {"total": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0,
               "collection_errors": 0, "duration": 0.0},
  "tests": [{"nodeid": "...", "name": "...", "outcome": "passed",
              "duration": 0.0, "message": ""}]
}
```

- `app/web.py:26-27` 输出路径**固定**为 `reports/web-results.json` 与 `reports/web-report.html`。
- 每次运行覆盖同一文件；`reports/*.json`、`reports/*.html` 被 `.gitignore` 忽略。
- `app/results.py:64-118` 强校验字段、枚举、计数一致性、逐项统计一致性。
- `reports/test-results.json` 是旧格式遗留文件，当前代码中**没有**任何引用（`grep` 无命中），不应作为集成输入。

### 1.7 Streamlit 页面结构

**核心项目没有 Streamlit。** 控制台是原生 HTML/CSS/JS，由 `ThreadingHTTPServer` 提供固定静态文件白名单（`app/web.py:36-41`）。Streamlit 只存在于外围 `streamlit-test-ui`。

### 1.8 历史记录机制

**核心项目没有运行历史。** 只有当前一次运行的 `reports/web-results.json`；`RunManager` 状态在内存中，服务重启即丢失。报告生成器与 Streamlit 的“历史对比”目前都没有数据来源，需要额外做运行归档。

### 1.9 当前依赖关系

| 依赖 | 版本约束 | 用途 |
| --- | --- | --- |
| requests | `>=2.31,<3` | Ollama HTTP 调用 |
| pytest | `>=8,<10` | 测试框架 |
| pytest-html | `>=4,<5` | 自包含 HTML 报告 |

Python 声明为 3.10+；GitHub Actions 矩阵覆盖 3.10–3.14（`.github/workflows/tests.yml`）。

### 1.10 核心现状关键结论

1. 核心的结果契约是“pytest 视角”（nodeid/name/outcome/duration 秒/message），不是“业务用例视角”（case_id/title/category/status/duration_ms/error_code）。
2. 核心没有 `started_at`、`target`、`category`、`error_code`，也没有运行历史归档。
3. 核心的结果文件固定路径、固定文件名、每次覆盖。
4. 核心客户端只认 Ollama 形状；这与 Mock 的默认 OpenAI 形状存在结构性差异，但可通过场景配置消除。
5. 核心 CLI 直接跑 pytest 时 `LATC_RUN_ID` 为空，生成的结果无法通过 `results_validation_error`（`app/results.py:70-71` 要求非空 `run_id`）。适配器必须自己补 `run_id`，或只消费 Web 启动的运行结果。

---

## 2. 五个外围项目现状

### 2.1 test-report-generator

| 项 | 内容 |
| --- | --- |
| 目录结构 | `src/report_generator/{loader,metrics,charts,render_html,exporter,__main__}.py`；`examples/run-00{1,2,3}.json`；`tests/` |
| 对外接口 | CLI：`python -m report_generator <run.json...> [--output-dir reports]` |
| 输入 Schema | 顶层 `schema_version="1.0"`、`run_id`、`started_at`、`finished_at`、`target`、`results[]`；单条 `case_id`、`title`、`category`、`status∈{passed,failed,error,skipped}`、`duration_ms≥0`、`error_code?`、`error_message?`；**未知字段拒绝**（`loader.py:18,32`），`results` 至少 1 条（`loader.py:39`） |
| 输出 | `report.html`、`summary.json`、`details.csv` |
| Python 依赖 | `pandas>=2.2,<4`、`matplotlib>=3.8,<4`、`pydantic>=2.6,<3`、`pytest>=8,<10`；声明 Python ≥3.11 |
| 运行入口 | `python -m report_generator`；退出码 0 成功 / 2 输入错误 |
| 测试方式 | pytest，`pythonpath=src`；测试覆盖 loader/metrics/charts/exporter/HTML/CLI |
| 隐性依赖 | **无**。不 import 其他外围项目；无网络；无环境变量；只读写 CLI 指定路径 |
| 可安装性 | **无 `pyproject.toml` / `setup.py`**，不能 `pip install -e`；只能靠 `sys.path` 指向 `src` 或增加打包文件 |

### 2.2 mock-api-server

| 项 | 内容 |
| --- | --- |
| 目录结构 | `src/mock_api_server/{app,config,engine,recorder,__main__}.py`；`examples/scenarios.*.json`；`tests/` |
| 对外接口 | CLI：`python -m mock_api_server --config <scenarios.json>`；HTTP：`/__mock/health` + 任意配置路径 |
| 输入 Schema | `server{host,port}`（host 仅回环）、`recording{enabled,file,max_body_bytes,skip_headers}`、`default_response`、`scenarios[]{id,priority,match{method,path,body_contains},response{status,headers,body},behavior{delay_ms,hold_ms,hold_indefinitely,probability}}` |
| 输出 | HTTP 响应；可选 JSONL 请求记录（脱敏头、截断 body） |
| Python 依赖 | `fastapi>=0.110,<1`、`uvicorn>=0.29,<1`、`pydantic>=2.6,<3`、`pytest>=8,<10`、`httpx>=0.27,<1`；声明 Python ≥3.11 |
| 运行入口 | `python -m mock_api_server --config ...` |
| 测试方式 | pytest，FastAPI 进程内测试 + httpx，无真实 socket |
| 隐性依赖 | **无**。不 import 其他外围项目；只监听回环；无出网客户端 |
| 关键能力 | 任意 `path` + 任意 `dict` body，因此可以模拟 Ollama 的 `/api/chat` 与 `/api/tags`；`hold_ms` 可模拟超时；`status` 可模拟 4xx/5xx |

### 2.3 streamlit-test-ui

| 项 | 内容 |
| --- | --- |
| 目录结构 | `streamlit_app.py`（demo 入口）+ `st_test_ui/` 8 个组件 + `tests/` |
| 对外接口 | Python 组件函数：`render_status_summary(results)`、`render_result_filters(results)`、`render_history(runs)` 等；纯逻辑函数可单测 |
| 输入 Schema | 结果字典需含 `case_id`、`title`、`domain`、`category`、`severity`、`status`、`duration_ms`、`error_code`；历史需含 `run_id`、`date`、`total`、`passed`、`failed`、`p95_ms`；任务/日志/请求各有独立形状（见 `st_test_ui/demo_data.py:50-143`） |
| 输出 | Streamlit 页面（浏览器） |
| Python 依赖 | `streamlit>=1.49,<2`、`pandas>=2.0,<4`、`pytest>=8,<10`；声明 Python ≥3.11 |
| 运行入口 | `streamlit run streamlit_app.py`（默认 8501） |
| 测试方式 | 13 项纯逻辑 pytest + 8 项官方 `AppTest` |
| 隐性依赖 | **无跨项目 import**；但包内使用绝对导入 `from st_test_ui...`，且**无 `pyproject.toml`**，复用需把项目根加入 `sys.path` 或补齐打包文件 |
| 安全默认值 | `browser.gatherUsageStats=True`；`server.address` 未设置（Streamlit 默认绑定通配地址）。二者与其 README“本地渲染 / 无遥测”声明冲突 |

### 2.4 ai-api-exception-dataset

| 项 | 内容 |
| --- | --- |
| 目录结构 | `data/cases.json`（204 条）、`data/summary.json`、`schema/case_schema.json`、`scripts/{generate,validate,detect_duplicates,summarize}.py`、`tests/` |
| 对外接口 | 数据文件 + 三个 CLI 脚本（校验/去重/统计） |
| 输入 Schema | 顶层 `schema_version="1.0"`、`cases[]`；单条 `id`、`domain`、`category`、`title`、`severity`、`input.request{method,path,headers,body}`、`input.simulation?`、`expected_behavior{http_status,description,client_handling}`、`purpose`、`applicable_scenario` |
| 输出 | 校验/去重/统计结果；`summary.json` 统计 |
| Python 依赖 | `jsonschema>=4.21,<5`、`pytest>=8,<10`；声明 Python ≥3.11 |
| 运行入口 | `python scripts/validate_cases.py ...` 等 |
| 测试方式 | pytest，覆盖生成器、三脚本、Schema、配额、ID 连续性 |
| 隐性依赖 | **无**跨项目 import；无网络；只读写本地文件 |
| 分布 | HTTP 92 / 网络 48 / 业务 64；28 类；critical 8 / high 88 / medium 100 / low 8 |
| 可转换性实测 | 204 条中 **185 条**可从 `input.request.body.messages[0].content` 提取 prompt；**0 条**含机器可断言字段（无 `assertions`/`rules`）；`expected_behavior` 全是自然语言 |

### 2.5 ai-api-testing-knowledge-base

| 项 | 内容 |
| --- | --- |
| 目录结构 | `docs/ch01~ch09` + `code/ch01~ch09` + `code/common/{fake_llm,fake_http}.py` + `tests` 分散在各章 |
| 对外接口 | **无稳定运行时接口**；`FakeLLM.complete()` 与 `FakeAPI` + `httpx.MockTransport` 仅用于教学测试 |
| 输入 Schema | 各章自定义；无统一结果 Schema |
| Python 依赖 | `pytest>=8,<10`、`httpx>=0.27,<1`；声明 Python ≥3.11 |
| 运行入口 | `pytest`（`pythonpath=code`） |
| 测试方式 | 112 项（README 与交付报告口径）；零网络、零等待 |
| 隐性依赖 | **无**跨项目 import；`FakeAPI` 使用 `http://mock-atlas.local` 仅作为 MockTransport 的 base_url，不会真实解析 |
| 复用价值 | 可复用“失败分类/重试策略/假 LLM/确定性测试”的设计思路；代码不可直接接入核心（核心用 `requests`，知识库用 `httpx.MockTransport`） |

### 2.6 额外发现：`ai-test-ecosystem`

`D:\练手练习\ai-外包\ai-test-ecosystem\` 目前**只有一份需求分析文档**，规划了 `mock-ai-server`、`test-data-forge`、`result-analyzer`、`result-dashboard`、`ecosystem-common` 五个模块。它与现有五个外围项目在职责上高度重叠（Mock、数据集、报告、面板、共享模型），且尚无代码。

**结论：不属于本次五个外围工程，不要并行启动。** 若启动，必须先决定它取代哪些现有外围项目，否则会出现两套 Mock/报告/面板。

---

## 3. 兼容性矩阵

### 3.1 与核心项目的兼容性

| 外围项目 | 接入点 | 直接可用？ | 需要的适配 | 结论 |
| --- | --- | --- | --- | --- |
| test-report-generator | 读取核心结果 JSON | **否**：字段名、单位、必填项不同；未知字段被拒绝 | 结果→RunResult 映射（已内存内验证可通过 Pydantic 校验） | READY WITH ADAPTER |
| mock-api-server | 替代 Ollama 的 `base_url` | **是（配置级）**：不改客户端；需新增 Ollama 形状场景 | 场景 JSON（`/api/chat`、`/api/tags`）+ 切换 `config.json.base_url` | READY WITH ADAPTER |
| streamlit-test-ui | 读取结果/历史做展示 | **否**：组件直接读核心结果会 `KeyError: 'status'`（已实测） | 结果→组件字典映射；历史归档；本地化配置 | NEEDS FIX（先加固） |
| ai-api-exception-dataset | 转成核心提示词用例 / Mock 场景 | **否**：核心用例只认 `prompt+rules`；数据集无机器断言 | BIZ 子集转换器；HTTP/网络域转 Mock 场景 | READY WITH ADAPTER（部分） |
| ai-api-testing-knowledge-base | 无运行时接入点 | 不适用 | 仅文档/思路引用 | KEEP SEPARATE |

### 3.2 外围项目之间的兼容性

| 组合 | 关系 | 冲突 |
| --- | --- | --- |
| report-generator × mock/dataset/streamlit/KB | 无 import、无共享包 | 无 |
| mock × dataset | 数据集 HTTP/网络域可生成 Mock 场景 | 概念互补，但需转换器；无代码依赖 |
| streamlit × report-generator | 都可消费“运行结果”，但输入 Schema 不同 | 需要两个独立适配器，或统一中间模型 |
| 五个项目 × 同一 pytest 会话 | 各自有 `tests/`、`conftest.py`、`pytest.ini` | **高风险**：重复模块名（`tests/test_app.py` 同时存在于 mock 与 streamlit；多个 `tests/conftest.py`），在父目录统一跑 pytest 会 import 冲突/rootdir 混淆；应保持“一项目一进程一 rootdir” |
| Python 版本 | 核心 3.10+；五个外围均声明 3.11+ | 若合并 CI，核心的 3.10 任务会失败；需决定提升下限或分开跑 |
| 端口 | 核心 8765、Mock 8000、Streamlit 8501 | 无冲突 |

---

## 4. 依赖冲突分析

### 4.1 版本约束汇总

| 依赖 | 核心 | 报告生成器 | Mock | Streamlit | 数据集 | 知识库 | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Python | 3.10+ | ≥3.11 | ≥3.11 | ≥3.11 | ≥3.11 | ≥3.11 | **最低版本冲突**：合并环境需 ≥3.11，或核心 3.10 CI 保持独立 |
| pytest | ≥8,<10 | ≥8,<10 | ≥8,<10 | ≥8,<10 | ≥8,<10 | ≥8,<10 | 兼容 |
| requests | ≥2.31,<3 | — | — | — | — | — | 兼容 |
| httpx | — | — | ≥0.27,<1 | — | — | ≥0.27,<1 | 兼容；与 requests 可共存 |
| pydantic | — | ≥2.6,<3 | ≥2.6,<3 | — | — | — | 兼容 |
| pandas | — | ≥2.2,<4 | — | ≥2.0,<4 | — | — | 兼容（合并后有效下限 2.2） |
| matplotlib | — | ≥3.8,<4 | — | — | — | — | 仅报告生成器 |
| fastapi/uvicorn | — | — | ≥0.110,<1 / ≥0.29,<1 | — | — | — | 仅 Mock |
| streamlit | — | — | — | ≥1.49,<2 | — | — | 仅 Streamlit |
| jsonschema | — | — | — | — | ≥4.21,<5 | — | 仅数据集 |
| pytest-html | ≥4,<5 | — | — | — | — | — | 仅核心 |

### 4.2 冲突结论

1. **没有硬性版本冲突。** 五个外围项目之间没有互相 import，也没有共享包；同名依赖的区间可同时满足。
2. **有 Python 下限冲突。** 五个外围声明 3.11+，核心 CI 仍包含 3.10。集成后的统一测试矩阵必须去掉 3.10，或让外围测试单独跑 3.11+。
3. **有测试框架层面的冲突。** 不是依赖版本，而是 pytest rootdir / 模块名：多个 `tests/conftest.py`、多个 `test_app.py`。不要把它们放进同一个 pytest 会话。
4. **依赖体量显著增加。** 合并环境会多出 pandas、matplotlib、fastapi、uvicorn、pydantic、httpx、jsonschema、streamlit。核心当前“零前端依赖、仅 3 个直接依赖”的定位会被稀释。
5. **没有 lock 文件。** 五个外围只有上界约束；交付报告也如实指出未建立 lock/CI 矩阵。集成后建议按项目分别锁定环境，不要求合并成单一虚拟环境。
6. **无安装元数据。** 四个 Python 包（报告生成器、Mock、Streamlit、数据集）均无 `pyproject.toml`/`setup.py`。适配器若以 `sys.path` 方式引用，需在文档中固定路径；若希望 `pip install -e`，必须先给外围补打包文件（属于外围改动，需另行批准）。

---

## 5. 数据结构差异

### 5.1 字段级对照

| 语义 | 核心 `web-results.json` | 报告生成器 `RunResult` | Streamlit 结果字典 | 数据集 `case` |
| --- | --- | --- | --- | --- |
| 运行标识 | `run_id`（可空，CLI 场景） | `run_id`（必填非空） | `run_id`（历史） | 无“运行”概念 |
| 开始时间 | **无** | `started_at`（必填） | `date`（历史展示） | 无 |
| 结束时间 | `finished_at` | `finished_at`（必填） | 无 | 无 |
| 被测目标 | **无** | `target`（必填） | 无 | 无 |
| Schema 版本 | **无** | `schema_version="1.0"`（必填） | 无 | `schema_version="1.0"` |
| 用例标识 | `nodeid` | `case_id` | `case_id` | `id`（`EXC-...`） |
| 标题 | `name` | `title` | `title` | `title` |
| 分类 | **无** | `category`（必填） | `category` | `category` |
| 异常域 | **无** | 无 | `domain` | `domain` |
| 严重程度 | **无** | 无 | `severity` | `severity` |
| 状态 | `outcome∈{passed,failed,error,skipped}` | `status` 同名枚举 | `status` 同名枚举 | **无执行状态**；只有 `expected_behavior.http_status` |
| 耗时 | `duration`（**秒**，float） | `duration_ms`（**毫秒**，float） | `duration_ms` | 无 |
| 错误码 | **无** | `error_code?` | `error_code` | 无（`category` 近似） |
| 错误信息 | `message`（pytest longrepr 截断） | `error_message?` | 无 | `expected_behavior.client_handling`（自然语言） |
| 汇总 | `summary{total,passed,failed,errors,skipped,collection_errors,duration}` | 由 `results` 计算 | `tasks` / `history` 自定义 | `summary.json` 是数据集统计，不是运行结果 |
| 额外字段 | 允许 | **拒绝**（`extra=forbid`） | 容忍但组件按固定键读取 | **拒绝**（Schema `additionalProperties:false`） |

### 5.2 关键差异

1. **单位不同**：核心是秒，报告生成器/Streamlit 是毫秒。适配器必须 ×1000。
2. **状态语义不同**：核心 `error` 表示 pytest setup/teardown 错误；数据集没有“运行状态”，只有预期 HTTP 状态码。
3. **核心缺少报告所需的三个必填字段**：`started_at`、`target`、`category`。其中 `started_at` 无法从现有结果精确恢复；只能用 `finished_at - summary.duration` 近似，或修改核心结果插件补字段。
4. **核心缺少错误码**：`message` 是 pytest 文本，无法稳定映射为 `error_code`；报告生成器的“按错误码分类”会全部落到 `(未记录)`。
5. **空运行问题**：核心在收集失败时可能产生 `tests=[]` 且 `collection_errors>0`；报告生成器要求 `results` 至少 1 条，会直接拒绝。适配器需生成一条合成用例（如 `COLLECTION-ERROR`）或跳过报告。
6. **数据集无法直接变成核心用例**：核心用例只接受 `id/prompt/rules`，规则仅 4 种；数据集的 204 条里 0 条有机器可断言字段。只能人工/规则映射，不能“批量直转”。
7. **Streamlit 的筛选维度在核心不存在**：`domain`、`severity` 在核心结果中没有来源；适配器若强行填默认值，筛选器会展示误导性的分布。

---

## 6. 需要新增的 Adapter

> 原则：**优先做“核心之外”的独立适配器**，不改核心源码；这样可回滚、可单独测试，也不影响现有 169 项收集结果。

### A1. 核心结果 → 报告生成器输入（必需，低风险）

建议位置：`integrations/report_adapter.py`（新目录）。

映射规则（已用内存内脚本验证可被 `RunResult.model_validate` 接受）：

| 报告字段 | 来源 | 说明 |
| --- | --- | --- |
| `schema_version` | 常量 `"1.0"` | |
| `run_id` | 核心 `run_id` | 为空时拒绝适配并提示“请通过 Web 控制台运行或注入 LATC_RUN_ID” |
| `started_at` | `finished_at - summary.duration`（近似）或后续核心补字段 | 近似值需在报告中标注 |
| `finished_at` | 核心 `finished_at` | |
| `target` | 读取 `config.json` 的 `model` + `base_url` | 建议格式 `ollama:<model>@<base_url>` |
| `results[].case_id` | `nodeid` | |
| `results[].title` | `name` | |
| `results[].category` | 从 `nodeid` 推导（测试文件/模块名） | 不是业务分类，需在文档中说明 |
| `results[].status` | `outcome` | 枚举一致 |
| `results[].duration_ms` | `duration * 1000` | 保留 2 位小数 |
| `results[].error_code` | `null` | 核心无错误码 |
| `results[].error_message` | `message` | 空字符串转 `null` |

必须处理：空运行/收集错误、额外字段剥离、`run_id` 为空、单次/多次运行（历史对比）。

### A2. 运行归档（报告生成器历史对比 / Streamlit 历史的前置条件）

建议位置：`integrations/archive_results.py`。

- 每次运行后把 `reports/web-results.json` 复制为 `reports/history/<finished_at>_<run_id>.json`。
- 不修改 `app/result_plugin.py` 也能做（外部监听/运行后复制）。
- 若要“运行结束时自动归档”，才需要改核心（见第 7 节）。
- 注意：`reports/` 已被 `.gitignore` 忽略，归档目录不会进版本库。

### A3. 核心结果 → Streamlit 组件数据（可选，中风险）

建议位置：`integrations/streamlit_adapter.py`。

- `results[]`：`case_id=nodeid`、`title=name`、`status=outcome`、`duration_ms=duration*1000`、`error_code=None`。
- `domain` / `severity`：核心没有真实来源。建议**不要伪造**，而是缩小使用范围：
  - 优先复用 `status_display`、`charts`（状态/延迟）、`history`、`json_viewer`；
  - `result_filters` 的 domain/severity 筛选需要改造数据契约或禁用这两维；
  - `task_cards` / `request_detail` 需要“任务/请求”概念，核心结果不提供，不建议接。
- `history[]`：`run_id`、`date`、`total`、`passed`、`failed`、`p95_ms`；`p95_ms` 从归档结果计算（与 Pandas 线性插值一致）。

### A4. 数据集 → 核心用例 / Mock 场景（部分可行）

建议位置：`integrations/dataset_adapter.py` + `integrations/mock/`。

- **`model_business_error`（64 条）**：可提取 prompt（多数在 `input.request.body.messages[0].content`），但规则需人工/映射：
  - `biz_empty_completion`：核心的 `extract_answer` 会直接报“回答为空白”，无法用现有规则表达“期望空内容”；只能作为负向用例，需核心扩展。
  - `biz_response_schema_violation`：可映射为 `json_object`。
  - `biz_garbled_encoding` / `biz_usage_statistics_mismatch` / `biz_stream_interrupted`：核心规则体系无法表达。
  - `biz_truncated_output`：可用 `contains_any` 做弱断言，但不可靠。
- **`http_error`（92 条）→ Mock 场景**：用 `match.body_contains` 匹配数据集里的特征字符串，`response.status` 用 `expected_behavior.http_status`，body 用统一错误结构。这是最自然的复用方式。
- **`network_anomaly`（48 条）→ Mock 行为/测试夹具**：`net_degraded_slow_response` 用 `delay_ms`；`net_connection_timeout`/`hold_*` 用挂起；`net_connection_refused`/`dns_failure`/`ssl_handshake_error` 无法由 Mock 配置直接产生，需要核心的故障模拟测试或进程级夹具。
- **不要声称“204 条全部转换为测试”**：可机器断言的只有预期 HTTP 状态这一维度。

### A5. Ollama 形状的 Mock 场景（必需，配置级）

建议位置：`integrations/mock/scenarios.ollama.json`。

已用内存内 `MockConfig.model_validate` 验证可接受的最小场景：

```json
{
  "server": {"host": "127.0.0.1", "port": 8000},
  "recording": {"enabled": true, "file": "logs/requests.jsonl"},
  "scenarios": [
    {"id": "ollama-tags", "match": {"method": "GET", "path": "/api/tags"},
     "response": {"status": 200, "body": {"models": [{"name": "deepseek-r1:8b"}]}}},
    {"id": "ollama-chat", "match": {"method": "POST", "path": "/api/chat"},
     "response": {"status": 200, "body": {"message": {"role": "assistant", "content": "2"}}}}
  ]
}
```

接入步骤（不改核心客户端代码）：

1. 新增上述场景文件；
2. 新增 `config.mock.json`，`base_url` 改为 `http://127.0.0.1:8000`，`model` 与场景里的模型名一致；
3. 让核心读取该配置（见 A6）；
4. 启动 Mock 后运行 `python -m pytest --run-api --case-id addition`，预期 3 项通过；
5. 结束后切回真实 `config.json`。

### A6. 核心配置覆盖（可选，需改核心；建议推迟）

当前 `load_config()` 在 `app/web.py:79`、`tests/conftest.py:64`、`app/doctor.py` 都是无参调用，Web/pytest 没有 `--config` 入口。若不改核心，只能手动切换 `config.json`（数据文件改动，不是代码改动，但会污染工作区）。

若要“真实 Ollama / Mock 双模式共存”，需要：

- `app/config.py` 增加配置路径解析（环境变量或参数）；
- `app/web.py:79`、`tests/conftest.py:64` 传入路径；
- 新增 `tests` 覆盖配置选择。

这属于核心代码修改，**本次不执行**，列入待批准项。

### A7. 结果补 `started_at`（可选，需改核心；建议推迟）

若要精确的历史对比，建议在 `app/results.py:36-61` 的 payload 中新增 `started_at`，并在 `app/result_plugin.py` 记录会话开始时间。若只做近似，A1 的 `finished_at - duration` 足够。

---

## 7. 预计修改文件清单

### 7.1 推荐方案：适配器外置（第一阶段零核心代码改动）

新增文件（全部为新文件，不改现有代码）：

| 文件 | 作用 |
| --- | --- |
| `integrations/__init__.py` | 适配器包 |
| `integrations/report_adapter.py` | 核心结果 → 报告生成器 `RunResult` |
| `integrations/archive_results.py` | 运行结果归档（供历史对比） |
| `integrations/streamlit_adapter.py` | 核心结果/归档 → Streamlit 组件字典 |
| `integrations/dataset_adapter.py` | 数据集 → 核心用例子集 / Mock 场景 |
| `integrations/mock/scenarios.ollama.json` | Ollama 形状的 Mock 场景 |
| `integrations/config.mock.json` | Mock 模式的独立配置 |
| `tests/test_integration_report_adapter.py` | 映射、空运行、单位、额外字段、`run_id` 校验 |
| `tests/test_integration_streamlit_adapter.py` | 结果/历史字典形状、p95 计算 |
| `tests/test_integration_dataset_adapter.py` | 数据集筛选、prompt 提取、规则映射 |
| `docs/INTEGRATION_GUIDE.md` | 使用说明、回滚方式、已验证命令 |

可能修改的现有文件（仅在需要“自动归档/双配置”时才动，需单独批准）：

| 文件 | 改动 | 风险 |
| --- | --- | --- |
| `app/result_plugin.py` | 增加 `started_at`（可选） | 低；需同步 `results.py` 校验与测试 |
| `app/config.py` | 支持配置路径参数/环境变量 | 低-中；影响所有调用方 |
| `app/web.py` | `load_config()` 传路径；可选自动归档 | 中；会触碰运行生命周期 |
| `tests/conftest.py` | `load_config()` 传路径 | 低 |
| `.github/workflows/tests.yml` | 增加外围/适配器集成任务（Python 3.11+） | 中；不要与核心 3.10 矩阵混跑 |
| `requirements-dev.txt`（新增） | 适配器测试依赖（pydantic/pandas 等） | 低 |
| `README.md` | 记录 Mock/报告/Streamlit 的可选模式 | 低 |
| `config.json` | Mock 演示时切换 `base_url`（用完还原） | 低，但属于数据文件改动 |

### 7.2 明确不改的文件

- 五个外围工程的任何源码、`requirements.txt`、测试；
- 核心的 `app/client.py`、`app/cases.py`、`app/validation.py`、`app/errors.py`；
- `pytest.ini`；
- Git 分支、远程仓库、CI 触发器。

---

## 8. 集成风险等级

| 项目/动作 | 等级 | 主要风险 | 缓解 |
| --- | --- | --- | --- |
| 报告生成器适配器 | **低** | 字段映射错误、单位错误、空运行被拒 | 适配器单测 + 用 `reports/web-results.json` 做黄金样例；已内存验证 Pydantic 接受 |
| Mock 接入 | **中** | 把 Mock 结果误当真实模型质量；切换配置污染；超时/挂起行为差异 | 独立 `config.mock.json`；冒烟只跑 `addition`；报告标注“Mock 模式”；记录文件脱敏 |
| 数据集转换 | **中-高** | 自然语言预期被当成机器断言；覆盖率虚高；HTTP/网络域映射不完整 | 只转换可机械验证的字段；分类列出“不可转换”清单；不宣称 204 全接入 |
| Streamlit 复用 | **高（当前默认配置）/ 中（加固后）** | 默认 `0.0.0.0` 暴露到局域网；默认使用统计外发；数据形状 `KeyError`；依赖重 | 先加 `.streamlit/config.toml`：`server.address="127.0.0.1"`、`browser.gatherUsageStats=false`；仅独立进程运行；不并入核心 Web |
| 知识库 | **低（保持独立）** | 误把教学代码当生产组件 | 不接入运行时，只引用文档/模式 |
| 五个项目合并测试 | **高** | pytest rootdir/模块名冲突；Python 3.10 不兼容；依赖体量膨胀 | 一项目一进程一 rootdir；集成任务固定 3.11+ |
| **总体** | **中** | 适配器可控；Streamlit 默认配置是唯一“必须先修”的点 | 分阶段、可回滚、先离线后联调 |

---

## 9. 推荐集成顺序

### 阶段 0：基线冻结（不改代码）

1. 记录当前核心离线基线：`python -m pytest`（预期 160 passed / 9 skipped，共 169 收集项，以实际输出为准）。
2. 保存一份 `reports/web-results.json` 作为适配器黄金样例。
3. 明确“以 `reports/web-results.json` 为唯一输入”，忽略旧的 `reports/test-results.json`。
4. 决定统一 Python 下限（建议集成环境 3.11+，核心 3.10 CI 保留但不在同一 job 跑外围）。

### 阶段 1：报告生成器适配器（最低风险，先做）

- 新增 A1 + A2；
- 用黄金样例生成 `report.html/summary.json/details.csv`；
- 不改核心任何源码；
- 验收：适配器单测全绿 + 报告可打开 + 核心原有测试不受影响。

### 阶段 2：Mock 接入（不改客户端）

- 新增 A5 + `config.mock.json`；
- 启动 Mock（8000），跑核心 `--run-api --case-id addition`；
- 验证 `/api/tags` 健康检查、`/api/chat` 正常响应、429/500/超时场景的错误映射；
- 验收：核心 3 项真实 API 用例在 Mock 下通过；切回真实 Ollama 后行为不变。

### 阶段 3：数据集转换（先 BIZ，后 HTTP/网络）

- 先做 `model_business_error` 的可机械映射子集（schema violation 等），明确“不可转换”清单；
- 再把 `http_error` 转成 Mock 场景，`network_anomaly` 转成行为/故障夹具；
- 验收：转换产物通过核心 `load_test_cases` 校验；数据集三门槛仍为 0 错误/0 重复；不宣称全量覆盖。

### 阶段 4：Streamlit 复用（加固后，独立进程）

- 先加 `.streamlit/config.toml` 修复绑定与遥测（**这是前置条件**）；
- 再做 A3，只接 `status_display` / `charts` / `history` / `json_viewer`；
- 独立运行 `streamlit run`，不并入核心 `ThreadingHTTPServer`；
- 验收：默认只监听 `127.0.0.1`；无使用统计外发；组件对核心结果不抛 `KeyError`。

### 阶段 5：知识库（保持独立）

- 不接入运行时；
- 在集成文档中引用其“失败分类/重试/假 LLM”章节；
- 验收：核心/外围代码零改动。

---

## 10. 每个阶段的回归测试要求

| 阶段 | 必须执行的回归 | 通过标准 | 额外检查 |
| --- | --- | --- | --- |
| 0 基线 | 核心 `python -m pytest`；`python -m app.doctor`（有 Ollama 时） | 与 README 基线一致（160 passed / 9 skipped）；无新增失败 | 结果文件通过 `results_validation_error`；浏览器 DOM 测试通过 |
| 1 报告适配器 | 适配器单测 + 核心全量离线测试 | 映射用例覆盖：正常/失败/错误/跳过/空运行/`run_id` 空/额外字段/单位换算；核心测试数量与结果不变 | 生成的 `report.html` 可打开；`summary.json` 的 total 与核心 `summary.total` 一致 |
| 2 Mock | Mock 自身测试 + 核心 `--run-api --case-id addition` + 错误场景 | Mock 下 3 项通过；429/500/超时分别触发正确的 `OllamaHTTPError`/`OllamaTimeoutError`；切回真实配置后核心行为不变 | Mock 记录文件不含 `Authorization`/Cookie；只监听 `127.0.0.1` |
| 3 数据集 | 数据集三门槛 + 转换器单测 + 核心离线测试 | `validate=0`、`duplicates=0`、统计符合预期；转换产物通过 `load_test_cases`；不新增“伪断言” | 明确记录可转换/不可转换数量；不把自然语言当断言 |
| 4 Streamlit | Streamlit 自身测试 + 适配器单测 + 启动冒烟 | 默认绑定 `127.0.0.1`；`gatherUsageStats=false`；组件消费核心结果无 `KeyError`；无外部网络请求 | 不并入核心 Web；不修改核心依赖 |
| 5 知识库 | 知识库自身 `pytest`（如需要） | 112 项通过（以其真实输出为准） | 核心/外围代码零改动 |

**通用门禁：**

- 每个阶段结束后，核心 `python -m pytest` 必须保持基线，不允许因集成导致原有测试被跳过或失败。
- 任何“开关型”集成（Mock 模式、Streamlit 模式）都必须有明确回滚步骤。
- 报告与文档中必须标注数据来源：真实 Ollama / Mock / 数据集转换，不能混称。

---

## 11. 安全检查

| 检查项 | 结果 | 证据 / 说明 |
| --- | --- | --- |
| 不必要的网络请求 | **Streamlit 有风险，其余基本干净** | 报告生成器/数据集无网络；知识库仅 `httpx.MockTransport`；Mock 仅回环监听；核心仅访问配置的 Ollama。**Streamlit 默认 `browser.gatherUsageStats=True`**，会向 Streamlit 发送使用统计；默认 `server.address` 未设置，Streamlit 绑定通配地址（`0.0.0.0`/`::`），不是仅回环 |
| 环境变量读取 | **未发现密钥读取** | 五个外围 `grep os.environ/getenv/dotenv` 均无命中；核心仅使用 `LATC_RUN_ID`、`PYTHONUTF8`，并把 `os.environ` 复制给 pytest 子进程（`app/web.py:354-356`），不读取/记录密钥 |
| 敏感数据记录 | **低风险，但需注意结果内容** | 数据集与 Streamlit demo 使用虚构占位符 `Bearer demo-token-local`，非真实凭据；Mock 记录默认脱敏 `authorization/cookie/x-api-key/x-auth-token/x-access-token`，body 截断（`recorder.py:50-80`）；核心失败信息会把模型实际回答写入结果 `message`（`tests/test_api.py:31-34`），若未来接真实云端 API，提示词/回答会落盘到 `reports/`（已被 `.gitignore` 忽略，但仍在本地） |
| 不必要的文件访问 | **未发现越界访问** | 外围只读写自身示例/配置/输出路径；无 `Path.home()`/`expanduser`/绝对盘符（`grep` 无命中）；核心只读 `config.json`、`data/test_cases.json`、`reports/` |
| 动态执行代码 | **未发现** | 五个外围无 `eval`/`exec`/`subprocess`/`os.system`；核心仅用 `subprocess.Popen` 参数数组启动 pytest（`app/web.py:359-369`），不经过 shell |
| 不安全的依赖 | **未发现已知不安全依赖，但有供应链面** | 均为主流库；外围已加上界；但**无 lock 文件**，Streamlit/pandas/matplotlib 体量大；集成后建议按项目锁版本，不合并成单一环境 |
| 隐式系统操作 | **有几处需知情** | 核心启动可选自动打开浏览器（`app/web.py:594-597`）；Streamlit 启动本地服务并可能打开浏览器；Mock 绑定 8000；报告生成器创建输出目录；数据集脚本写 `summary.json`；核心 `sys.stdout.reconfigure`（外围 CLI 也有）。均为本地操作，但集成文档应列出 |
| HTML/注入 | **低风险** | 报告生成器对动态文本使用 `html.escape`（`render_html.py:32,44`）；核心报告页有 CSP 与 `X-Frame-Options`（`app/web.py:31-35,445-462`）；Streamlit 由框架转义 |
| 本次审计合规 | **通过** | 未读取 `.env`/真实 Token/个人数据；未修改任何代码/依赖/分支/CI；未运行会写入项目数据的脚本 |

**安全结论：** 唯一需要“先修再做”的是 Streamlit 的默认绑定地址与使用统计。其余外围项目在本地离线场景下没有发现越权网络、密钥读取或动态执行。

---

## 12. 额外发现与需要确认的事项

1. **`ai-test-ecosystem` 是第六个目录，但只有需求文档。** 它与五个外围项目职责重叠；在明确取舍前不要启动，否则会出现两套 Mock/报告/面板/共享模型。
2. **`reports/test-results.json` 是旧格式遗留物**，当前代码无任何引用；它包含 `started_at/python_version/test_mode` 等旧字段，容易误导适配器开发者。集成时只认 `reports/web-results.json`。
3. **核心结果文件固定覆盖。** 报告生成器的“历史对比”与 Streamlit 的“历史记录”都需要先做归档（A2），否则永远只有一次运行。
4. **核心 CLI 直接运行 pytest 时 `run_id` 为空**，结果无法通过核心自身校验；适配器必须拒绝或补 ID。
5. **报告生成器拒绝空运行**（`results` 至少 1 条）。核心收集失败时会产生空 `tests`，适配器需合成一条收集错误用例或跳过。
6. **pytest 合并运行的 rootdir/模块名冲突**：不要在 `ai-外包` 父目录一次性跑所有项目；每个项目独立 `pytest`，或使用独立 rootdir/import mode。
7. **Python 下限**：五个外围均声明 ≥3.11，核心 CI 仍含 3.10；集成矩阵需要显式决策。
8. **无打包元数据**：四个 Python 包不能 `pip install -e`；适配器用 `sys.path` 是可接受的临时方案，长期建议补 `pyproject.toml`（属于外围改动，需另行批准）。
9. **Streamlit 的“无遥测/本地渲染”声明与默认配置不符**：已在第 11 节给出修复方式（`.streamlit/config.toml`），但本次未修改。
10. **`build_results_payload` 的 `collection_errors` 只计数、不保留内容**（`app/results.py:55-58`），而报告生成器需要逐条错误信息；适配器只能看到数量，看不到收集错误详情。若需要报告展示收集错误，需核心补字段。

---

## 13. 结论与待批准事项

### 13.1 结论

- **报告生成器**：可以开始集成，但必须先有结果适配器；适配器已在内存内验证可通过其 Pydantic 契约。
- **Mock API**：可以在不改核心客户端的情况下接入；适配物是一份 Ollama 形状场景 JSON + 配置切换。
- **Streamlit**：先做安全加固（绑定回环、关闭使用统计），再做数据适配；建议独立进程运行，不并入核心 Web。
- **异常数据集**：不能直接转换；只能做 BIZ 子集的可机械映射，HTTP/网络域转成 Mock 场景/故障夹具，且必须如实标注覆盖边界。
- **知识库**：保持独立，仅引用其思路。
- **五个项目之间**：无硬性依赖冲突；但有 Python 下限、pytest rootdir、依赖体量、无打包元数据四类集成约束。

### 13.2 等待人工批准的事项

1. 是否批准 **阶段 0 + 阶段 1**（基线冻结 + 报告生成器适配器，零核心源码改动）？
2. 是否接受“**一项目一进程一 rootdir**”的测试策略，而不是合并 pytest 会话？
3. 集成环境的 Python 下限是否统一为 **3.11+**（核心 3.10 CI 保留但独立）？
4. 是否允许后续为外围补 `pyproject.toml`（当前不属于五个项目源码修改范围，需单独授权）？
5. Streamlit 是否确认按“独立进程 + 回环绑定 + 关闭使用统计”的方式接入？如不接受，建议直接 **KEEP SEPARATE**。
6. 是否需要在核心结果中新增 `started_at` / 收集错误详情；还是接受适配器的近似值？

**在获得上述批准前，不进行任何代码修改。**
