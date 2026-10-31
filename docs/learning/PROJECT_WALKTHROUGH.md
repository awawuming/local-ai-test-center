# 《local-ai-test-center 项目完整代码导读》

> ⚠️ 版本提示（2026-10-30）：本文基于优化前的 `b24f358`。Top 3 优化已落地，结果 schema、ERROR/collection error 语义、刷新轮询和 CI 已变化，差异见 [OPTIMIZATION_CHANGELOG.md](OPTIMIZATION_CHANGELOG.md)。

> 分析基线：`fix/false-positive-run-status` 分支，提交 `b24f358`，工作区干净。
> 运行环境：Windows 11、Python 3.14.4、pytest 9.2.0、pytest-html 4.2.0、requests 2.34.2。
> 实测结果：离线套件收集 164 项，`155 passed, 9 skipped`；真实 API 用例 `addition` 实测 `3 passed`（约 67.56 秒）。
>
> 说明：本次分析对象是当前 Git 仓库目录 `local-ai-test-center-ci`。同级目录 `local-ai-test-center` 不是 Git 仓库，是较早的快照副本，代码量明显更少，不作为依据。仓库里还存在未合并分支 `feat/test-reports`（取消运行、doctor 测试、Markdown 报告等），本次不分析该分支，避免把未合入的能力误写成现有功能。

---

## 1. 这个项目到底是什么

它是一个**本地 Ollama 模型的自动化测试工具 + 网页控制台**：

- 用 `requests` 调用本机 Ollama 的 `/api/chat`；
- 用 pytest 组织离线单元测试、故障模拟测试和可选的真实模型测试；
- 用确定性规则（关键词、正则、JSON 字段）检查模型回答；
- 用自定义 pytest 插件把逐项结果写成 JSON；
- 用 Python 标准库 `ThreadingHTTPServer` 提供本地网页控制台，网页里点一下就能启动一次 pytest 子进程，并轮询展示日志和结果；
- 用 pytest-html 生成自包含 HTML 报告，由本地服务转发给浏览器。

它**不是**：

- 不是模型性能基准（没有吞吐、延迟分位数、并发压测）；
- 不是通用 API 测试平台（请求体结构固定为 Ollama chat）；
- 不是生产级 Web 服务（只监听 `127.0.0.1`，单用户、单任务）；
- 不是一套独立的前端框架应用（无构建步骤、无外部依赖）。

理解这一点很重要：项目的设计取舍几乎都围绕“**本地、可复现、可学习**”，而不是“通用、可扩展、高并发”。

---

## 2. 真实目录树与文件职责

```text
local-ai-test-center-ci/
├─ app/
│  ├─ __init__.py          # 只导出 OllamaClient / Settings / load_config
│  ├─ cases.py             # 加载 data/test_cases.json，校验 id/prompt/rules，产出 PromptCase
│  ├─ client.py            # Ollama HTTP 客户端；check_response / extract_answer；异常翻译
│  ├─ config.py            # config.json 读取与严格校验；Settings 冻结数据类；PROJECT_ROOT
│  ├─ doctor.py            # 命令行环境检查（配置、用例、Ollama、模型是否已安装）
│  ├─ errors.py            # ConfigError + OllamaError 异常族
│  ├─ result_plugin.py     # pytest 插件：采集逐项结果，原子写入 --results-json
│  ├─ validation.py        # 回答质量规则：contains_any / contains_all / regex / json_object
│  └─ web.py               # 本地 HTTP 服务、请求校验、命令构建、子进程生命周期、结果校验
├─ data/test_cases.json    # 3 组提示词与规则（addition / capital / json_format）
├─ docs/images/            # README 截图
├─ reports/                # 运行产物（.gitignore 排除 html/css/js/json/png）
├─ tests/
│  ├─ conftest.py          # --run-api / --model / --api-timeout / --case-id；api_case / api_response fixture
│  ├─ test_api.py          # 真实 Ollama 集成测试（9 项，默认 skip）
│  ├─ test_client.py       # OllamaClient 单元测试（Mock Session）
│  ├─ test_config.py       # 配置与用例数据校验
│  ├─ test_errors.py       # 超时/连接/传输异常翻译
│  ├─ test_response.py     # HTTP 状态码与响应结构
│  ├─ test_validation.py   # 回答规则
│  ├─ test_result_plugin.py# pytester 驱动的插件回归
│  ├─ test_web.py          # 命令构建、真实 socket HTTP、RunManager 子进程生命周期
│  ├─ test_frontend_dom.py # 用本机 Chrome/Edge 无头模式跑真实 DOM 断言
│  └─ frontend/dom_check.js# DOM 断言脚本，结果序列化进 <pre id="dom-test-result">
├─ web/
│  ├─ index.html           # 控制台结构
│  ├─ styles.css           # 深色主题
│  ├─ app.js               # 原生 JS：bootstrap、轮询、渲染、toast、复制日志
│  └─ favicon.svg
├─ .github/workflows/tests.yml # Python 3.10–3.14 矩阵，只跑 python -m pytest
├─ config.json             # base_url / model / timeout_seconds / test_cases_file
├─ pytest.ini              # addopts、testpaths、markers、日志格式
├─ requirements.txt        # requests、pytest、pytest-html
├─ README.md / README.en.md
└─ 启动测试中心.bat         # 检查 Python、补装依赖、启动 python -m app.web
```

### 你提到的模块名与真实实现的对应关系

| 你预期的名字 | 项目里的真实位置 | 说明 |
|---|---|---|
| `OllamaClient` | `app/client.py:58` | 同名类存在 |
| `ResponseParser` | `app/client.py:23`、`app/client.py:37` | **没有类**，是两个纯函数 `check_response` / `extract_answer` |
| `ResponseEvaluator` | `app/validation.py:68` | **没有类**，是函数 `validate_answer` 与 `validate_rule` |
| `ResultCollector` | `app/result_plugin.py:27` | 同名类存在，是 pytest 插件 |
| `HTMLReport` | **不存在** | HTML 报告由第三方 `pytest-html` 生成，`app/web.py` 只负责在 `/report` 转发文件 |

不要把“预期的类名”硬套到项目上。这个项目刻意用“模块 + 纯函数”表达解析和评价逻辑，只有有状态的东西（客户端、收集器、运行管理器）才用类。

---

## 3. 架构总览

```mermaid
flowchart TB
  subgraph FE["web/ 原生前端"]
    IDX["index.html"]
    JS["app.js"]
  end

  subgraph WEB["app/web.py 本地服务"]
    H["ConsoleHandler<br/>HTTP 路由与安全校验"]
    CMD["build_pytest_command<br/>参数校验"]
    BOOT["get_bootstrap<br/>配置/用例/健康检查"]
    RUN["RunManager<br/>单任务 + 子进程生命周期"]
    VALID["_results_validation_error<br/>结果契约校验"]
  end

  subgraph CORE["业务与数据层"]
    CFG["config.py<br/>Settings"]
    CASES["cases.py<br/>PromptCase"]
    VAL["validation.py<br/>回答规则"]
    CLI["client.py<br/>OllamaClient"]
    ERR["errors.py<br/>异常族"]
  end

  subgraph TEST["pytest 子进程"]
    CONF["tests/conftest.py<br/>选项与 fixture"]
    API["tests/test_api.py<br/>真实模型"]
    OFF["其余离线测试"]
    PLUG["app/result_plugin.py<br/>ResultCollector"]
    HTML["pytest-html<br/>web-report.html"]
  end

  OLLAMA["Ollama /api/chat"]
  JSONF["reports/web-results.json"]

  IDX --> JS
  JS -->|"GET /api/bootstrap"| H
  JS -->|"POST /api/run"| H
  JS -->|"GET /api/status 轮询"| H
  JS -->|"GET /report"| H

  H --> BOOT
  H --> CMD
  H --> RUN
  BOOT --> CFG
  BOOT --> CASES
  BOOT --> CLI
  CMD --> CFG
  CMD --> CASES
  RUN -->|"subprocess.Popen"| CONF
  RUN --> VALID

  CONF --> API
  CONF --> OFF
  API --> CLI
  API --> VAL
  CLI --> ERR
  CLI -->|"HTTP"| OLLAMA
  CASES --> VAL

  TEST --> PLUG
  PLUG --> JSONF
  RUN -->|"读取"| JSONF
  TEST --> HTML
  H -->|"读取并转发"| HTML
```

这张图的重点不是“模块很多”，而是三条边界：

1. **浏览器只和 web.py 说话**，不直接接触 Ollama。
2. **web.py 不 import pytest 测试代码**，它只启动子进程，通过文件和环境变量交换结果。
3. **Ollama 访问只发生在 client.py**，测试和其他模块拿到的是已经翻译过的项目异常。

---

## 4. 三个入口

### 4.1 命令行 pytest

```text
python -m pytest                 # 离线；真实 API 用例被 conftest 加 skip
python -m pytest --run-api       # 包含真实模型
python -m pytest --run-api -m api --case-id addition
```

入口文件是 `pytest.ini` + `tests/conftest.py`。`conftest.py` 不是普通测试文件，它负责：

- 注册命令行选项（`tests/conftest.py:14-28`）；
- 按 `--case-id` 反选用例、未给 `--run-api` 时给 `api` 用例加 skip（`tests/conftest.py:31-59`）；
- 提供 `settings`、`api_case`、`api_response_cache`、`api_response` 四个 fixture（`tests/conftest.py:62-100`）。

### 4.2 网页控制台

```text
双击 启动测试中心.bat
或 python -m app.web --port 8765 --no-browser
```

`app/web.py:646` 的 `main()` 创建只绑定 `127.0.0.1` 的 `ConsoleServer`，用 `ThreadingHTTPServer` 处理并发请求。浏览器页面加载后由 `web/app.js:459` 的 `loadBootstrap()` 拉取 `/api/bootstrap`。

### 4.3 环境自检

```text
python -m app.doctor
```

`app/doctor.py:16` 依次检查 Python 版本、配置、用例文件、Ollama 连接、目标模型是否在 `/api/tags` 清单中。它**不依赖 pytest**，是给人和启动脚本用的独立诊断入口。

---

## 5. 核心调用链

### 5.1 真实 API 测试链（命令行）

从 `data/test_cases.json` 的一条用例开始：

```text
pytest 收集 tests/test_api.py
  → api_case fixture（参数化，来源 load_test_cases）
  → settings fixture（load_config + 命令行覆盖）
  → api_response fixture
      → 若 rules 含 json_object，则 response_format="json"
      → OllamaClient.send_prompt(prompt, response_format=...)
          → _request("POST", chat_url, json=payload)
              → requests.Session.request(...)
                  → Ollama /api/chat
  → 同一个响应被 3 个测试复用：
      test_status_code      → 断言 HTTP 200
      test_response_contract→ check_response + extract_answer
      test_answer_quality   → validate_answer(answer, case.rules)
```

关键细节：

- `api_response_cache` 是 **module 级 fixture**，`api_response` 是 function 级。三个测试共享同一个 case 的一次模型请求（`tests/conftest.py:86-100`）。没有这层缓存，同一提示词会被请求 3 次。
- `json_format` 用例必须走 Ollama 的 `format: "json"`，否则模型可能输出 Markdown 代码围栏，`json_object` 规则会失败。这是提交 `1a05251` 修复的问题（`app/client.py:91-104`、`tests/conftest.py:91-99`）。
- `check_response` 只负责“HTTP 契约”，`extract_answer` 只负责“回答结构契约”，`validate_answer` 只负责“业务质量契约”。三者分开，失败信息才能区分“接口坏了”“响应格式变了”“模型没听话”。

### 5.2 离线测试链

```text
python -m pytest
  → conftest 未收到 --run-api
  → 所有带 api marker 的用例被 add_marker(skip)
  → test_client / test_config / test_errors / test_response / test_validation
    / test_result_plugin / test_web / test_frontend_dom 正常执行
```

注意：离线模式**仍然会收集** 9 个真实 API 用例，只是给它们打 skip。所以“收集数 164、执行 155、跳过 9”是正常现象，不是漏跑。

### 5.3 网页一次运行的完整生命周期

```mermaid
sequenceDiagram
  autonumber
  participant B as 浏览器 app.js
  participant S as ConsoleHandler
  participant M as RunManager
  participant P as pytest 子进程
  participant C as ResultCollector
  participant F as reports/web-results.json
  participant O as Ollama

  B->>S: POST /api/run {suite, model, timeout_seconds, case_ids}
  S->>S: 校验 Host / Origin
  S->>S: _read_json_body()
  S->>S: build_pytest_command(options)
  S->>M: start(command, suite)
  M->>M: 生成 run_id，状态置 running
  M-->>S: 202 + snapshot
  S-->>B: run snapshot
  M->>P: Popen(python -m pytest ... , env.LATC_RUN_ID=run_id)
  B->>S: GET /api/status（每 700ms）
  S-->>B: snapshot（output 增量已累积）
  P->>O: 真实 API 用例请求（若启用）
  O-->>P: HTTP 响应
  P->>C: pytest_runtest_makereport
  C->>F: pytest_sessionfinish 原子写入
  P-->>M: 进程退出码
  M->>F: 读取结果并校验 run_id / schema
  M->>M: 计算 status = passed 或 failed
  B->>S: GET /api/status
  S-->>B: 终态 snapshot + results
  B->>B: renderRun / renderStats / renderResults
  B->>S: GET /report
  S-->>B: 自包含 HTML 报告
```

逐步拆开：

1. `startRun()`（`web/app.js:397`）阻止默认提交，检查真实 API 至少选一组提示词，清空上一轮视图，POST `/api/run`。
2. `ConsoleHandler.do_POST()`（`app/web.py:617`）先 `_request_is_local()`，再 `_origin_is_allowed()`，再检查路径是否为 `/api/run`。
3. `_read_json_body()`（`app/web.py:570`）限制 `Content-Length` 在 1–16384 字节，要求 `application/json`，UTF-8 解码，JSON 解析。
4. `build_pytest_command()`（`app/web.py:128`）验证 suite、model、timeout、case_ids，并**用参数数组**构造命令，不经过 shell。
5. `RunManager.start()`（`app/web.py:259`）加锁检查是否已有运行，生成 32 位 `run_id`，重置状态，起 daemon 线程。
6. `_execute()`（`app/web.py:429`）启动子进程，环境变量写入 `LATC_RUN_ID`、`PYTHONUTF8=1`，stdout/stderr 合并为管道，逐行累积输出（最多保留最后 250000 字符）。
7. 子进程里的 `-p app.result_plugin` 注册 `ResultCollector`；它在每个测试阶段收集 outcome，在 `pytest_sessionfinish` 写 `reports/web-results.json`（先写 `.tmp` 再 `replace`，避免读到半截文件）。
8. `_load_results()`（`app/web.py:287`）读取文件，依次分类为 `missing / unreadable / invalid / stale / valid`，并用 `_results_validation_error()` 做完整契约校验。
9. `_execute()` 的 `finally` 块（`app/web.py:480-498`）**无论前面发生什么**都写入终态，保证前端不会永远停在 `running`。
10. 前端轮询 `/api/status`，`renderRun()`（`web/app.js:301`）更新状态、提示、日志、统计和逐项结果。

### 5.4 结果收集链

```mermaid
flowchart TD
  A["pytest 开始单个测试"] --> B["setup 阶段报告"]
  B --> C["call 阶段报告"]
  C --> D["teardown 阶段报告"]
  B --> E["ResultCollector.pytest_runtest_makereport"]
  C --> E
  D --> E
  E --> F["entry.duration += report.duration"]
  E --> G{"when == call<br/>或 failed<br/>或 skipped?"}
  G -->|否| H["保持默认 passed"]
  G -->|是| I["按优先级 passed < skipped < failed 更新 outcome"]
  I --> J["failed/skipped 时保存 longrepr 前 6000 字符"]
  H --> K["pytest_sessionfinish"]
  J --> K
  K --> L["Counter 统计 passed/failed/skipped"]
  L --> M["写 .tmp 后 replace 为 web-results.json"]
```

这样设计的原因：

- 一个测试有 setup/call/teardown 三次报告，但结果表只想显示一行，所以用 `nodeid` 合并。
- `duration` 要把三个阶段都算上，所以每次报告都累加。
- setup 失败、teardown 失败在 pytest 里叫 ERROR，但项目的统一结果模型只有 passed/failed/skipped，所以它们都被归为 `failed`。这是**有意的简化**，也是当前状态语义的局限（详见测试矩阵文档）。
- 后发生的 skip 不能覆盖先发生的 failure，所以有 `_OUTCOME_PRIORITY`（`app/result_plugin.py:14`）。

### 5.5 HTML 报告链

```mermaid
flowchart LR
  A["pytest 运行"] --> B["pytest-html 插件"]
  B --> C["reports/web-report.html<br/>自包含单文件"]
  D["浏览器点击 查看完整报告"] --> E["GET /report"]
  E --> F["ConsoleHandler.do_GET"]
  F --> G["REPORT_PATH.read_bytes()"]
  G --> H["_send_bytes + CSP / X-Frame-Options"]
  H --> I["浏览器渲染报告"]
  C --> G
```

项目里**没有**自己的 `HTMLReport` 类。报告的生成完全交给 pytest-html；项目自己负责的是：

- 在 `build_pytest_command()` 里指定 `--html=reports/web-report.html --self-contained-html`；
- 在 `do_GET("/report")` 里读取文件并附加安全响应头；
- 文件不存在时返回 404 和“报告尚未生成，请先运行一次测试”。

---

## 6. 模块逐个分析

### 6.1 `app/errors.py` — 异常族

**负责**：定义项目可识别的错误类型。

```python
class ConfigError(Exception): ...
class OllamaError(RuntimeError): ...
class OllamaConnectionError(OllamaError): ...
class OllamaTimeoutError(OllamaError): ...
class OllamaRequestError(OllamaError): ...
class OllamaHTTPError(OllamaError): ...
class OllamaResponseError(OllamaError): ...
```

**不负责**：捕获异常、记录日志、决定 HTTP 状态码。

**设计原因**：调用方可以只捕获 `OllamaError` 处理所有模型通信问题，也可以精确捕获 `OllamaTimeoutError` 做不同提示。继承 `RuntimeError` 表示“运行时环境问题”，与“参数错误” `ValueError` 区分开。

**如果去掉**：所有调用方只能捕获 `requests` 异常或 `Exception`，测试也无法断言“到底失败在哪一层”。

**异常去向**：

- `ConfigError` → `doctor.main()` 捕获并返回 1；`web.do_GET/do_POST` 捕获并返回 500。
- 各类 `OllamaError` → 测试断言；`get_bootstrap()` 捕获后把消息放进 `ollama.error`；真实 API 测试中会变成 pytest 的 setup error。

### 6.2 `app/config.py` — 配置

**负责**：读取 JSON、校验字段类型和范围、把相对用例路径解析为绝对路径、提供 `chat_url`/`tags_url` 派生属性。

**不负责**：读取测试用例内容（`cases.py` 负责）、发起网络请求、决定默认模型。

关键点：

- `Settings` 是 `frozen=True` 的 dataclass（`app/config.py:17`），避免运行中被意外修改；需要覆盖超时时用 `dataclasses.replace`（`app/web.py:200`、`tests/conftest.py:70`）。
- `base_url.rstrip("/")` 后再拼 `/api/chat`，避免出现 `//api/chat`（`app/config.py:60`）。
- `timeout_seconds` 拒绝 `bool`、`NaN`、`Infinity`、`<=0`（`app/config.py:69-76`）。`True` 是 `int` 的子类，如果不显式排除，`timeout=True` 会被当成 1 秒。
- 相对 `test_cases_file` 以**配置文件所在目录**为基准，而不是当前工作目录（`app/config.py:81-83`）。这让 `python -m pytest` 从任意目录启动都能找到数据。

**如果去掉这层校验**：错误会延迟到发请求时才暴露，甚至出现 `timeout=None` 导致 requests 无限等待。

### 6.3 `app/client.py` — Ollama 客户端与响应契约

**负责**：

- 构造请求（模型、消息、`stream=False`、可选 `format`）；
- 把 `requests` 的超时/连接/其他传输异常翻译成项目异常，并保留 `__cause__`；
- 检查 HTTP 200、JSON 顶层对象、`message.content` 字符串且非空白；
- 用 `trust_env=False` 绕过系统代理。

**不负责**：回答质量规则（`validation.py`）、重试、流式响应、并发。

`check_response()`（`app/client.py:23`）和 `extract_answer()`（`app/client.py:37`）是纯函数，不依赖 `OllamaClient`。这样测试可以直接喂字典，不用构造 HTTP 响应。

`_request()`（`app/client.py:69`）的异常捕获顺序很重要：

```python
except requests.exceptions.Timeout          # 先
except requests.exceptions.ConnectionError  # 再
except requests.exceptions.RequestException # 最后
```

`Timeout` 和 `ConnectionError` 都是 `RequestException` 的子类，顺序反了就会被更宽的异常吞掉。

`send_prompt()` 只返回**原始 `Response`**，不解析。这样 `test_api.py` 可以分别断言 HTTP 状态和业务结构；如果一开始就解析，HTTP 500 和 JSON 结构错误会混在一起。

**设计取舍**：`chat()` 是一个便利方法（`app/client.py:122`），生产路径没有使用它，测试用它验证“一条龙”行为。它存在是为了给学习者一个最小可读的调用示例，不增加生产耦合。

**如果去掉 `trust_env=False`**：本机若设置了 `HTTP_PROXY`/`HTTPS_PROXY`，`127.0.0.1` 也可能被代理接管。本次分析就实际遇到了这个现象：默认 `requests.get("http://127.0.0.1:11434/api/tags")` 返回 `ProxyError`，指向 `192.168.1.5:8502`；设置 `trust_env=False` 后返回 200。这不是理论风险。

### 6.4 `app/validation.py` — 回答评价

**负责**：校验规则定义本身；对回答执行确定性检查；返回**所有**失败原因列表。

**不负责**：发请求、决定 exit code、把失败写进报告。

四种规则：

| 类型 | 字段 | 检查方式 | 失败示例 |
|---|---|---|---|
| `contains_any` | `values: [str]` | 至少一个子串出现 | `["2","二"]` 都没出现 |
| `contains_all` | `values: [str]` | 所有子串都出现 | 缺少 `北京` |
| `regex` | `pattern: str` | `re.search` | 不匹配 `^答案：.+$` |
| `json_object` | `expected: dict` | `json.loads` 后逐字段相等 | 字段值不对 / 顶层不是对象 |

`validate_rule()`（`app/validation.py:13`）在**调用模型之前**就拒绝非法规则，`cases.py` 加载数据时会调用它。`validate_answer()`（`app/validation.py:68`）先检查空白回答，再逐条执行规则。

**为什么不用 LLM 评价**：项目目标是可复现、可解释、零额外依赖。用另一个模型打分会让失败原因不可复现，也会把测试成本翻倍。

**已知局限**：

- `contains_any` 的 `values` 只检查“非空字符串”，`" "`（空格）能通过校验，可能在回答里意外命中。
- 空白回答会同时产生“模型回答为空白”和规则失败两条信息（如果规则非空），信息略有重复。
- 正则没有回溯超时保护；恶意/错误的正则可能拖慢测试。

### 6.5 `app/cases.py` — 用例数据

**负责**：读取 `cases` 数组，校验 `id` 唯一、`prompt` 非空、`rules` 非空且每条合法，产出不可变 `PromptCase`。

**不负责**：执行规则、发请求、决定哪些用例被选中（`conftest` 负责）。

**设计原因**：把“数据错误”和“模型错误”分开。配置/数据错误应在请求前失败，避免浪费时间调用模型。

**小不一致**：`prompt` 会 `strip()` 后保存（`app/cases.py:57`），`case_id` 只校验非空、不 strip。带首尾空格的 id 会被接受并原样保存，CLI 的 `--case-id` 必须完全一致才能匹配。

### 6.6 `app/result_plugin.py` — 结构化结果

**负责**：注册 `--results-json`；收集每个 nodeid 的最终 outcome 和总耗时；在 session 结束时原子写入 JSON。

**不负责**：判断整体运行是否通过（web.py 负责）、生成 HTML、展示结果。

**为什么用 pytest 插件而不是让测试自己写文件**：测试文件不该关心报告格式；插件只观察 report，不改变 pytest 的正常输出；所有测试自动被覆盖，不需要每个测试手动记录。

**为什么用 `.tmp + replace`**：web 进程和 pytest 子进程并发，`replace` 在 Windows 上也是原子的（同目录同卷），避免 web 读到写了一半的 JSON。

**契约风险**：这里输出的字段名和取值范围，是 `app/web.py:67` 校验逻辑的“另一半”。两边没有共享常量或共享测试，详见 `PR_REVIEW_CASEBOOK.md` 案例 5。

### 6.7 `app/web.py` — 本地控制台

这是项目里最大的模块（677 行），可以分成五块：

1. **常量与工具**（25–125）：路径、suite 集合、CSP、结果校验辅助函数。
2. **命令构建**（128–191）：把网页选项翻译成 pytest 参数数组。
3. **bootstrap**（194–225）：配置、用例、Ollama 健康检查。
4. **RunManager**（228–498）：单任务状态机、子进程生命周期、结果读取与判定。
5. **HTTP 层**（501–673）：路由、Host/Origin 校验、JSON 请求体、静态文件、报告转发、启动入口。

**负责**：本地 HTTP 服务、输入校验、进程管理、结果可信度判断。

**不负责**：模型调用细节、回答规则、报告 HTML 生成、前端渲染。

**安全设计**：

- 只绑定 `127.0.0.1`（`app/web.py:655`）。
- `Host` 必须是 `127.0.0.1`/`localhost`，端口必须为空或等于实际端口（`app/web.py:540-548`）。
- 带 `Origin` 的请求必须同源（`app/web.py:550-559`）。
- 静态文件只允许固定白名单（`app/web.py:36-41`），不拼接用户路径。
- 报告页附加 CSP：`default-src 'none'`、`connect-src 'none'`、`form-action 'none'`、`base-uri 'none'`（`app/web.py:31-35`）。
- 响应头包含 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`（`app/web.py:514-531`）。

**并发设计**：`ThreadingHTTPServer` + `RunManager` 内部 `threading.Lock`。HTTP 请求可以并发，但同一时刻只允许一个 pytest 进程；第二个 `/api/run` 返回 409。

**结果可信度设计**：`_results_validation_error()` 不只是“能不能渲染”，还检查：

- 顶层对象、`run_id`/`finished_at` 非空字符串；
- `exit_status` 非负整数且排除 bool；
- `summary` 四个计数非负整数，`total == passed + failed + skipped`；
- `tests` 数量等于 `total`；
- 每条测试的 `nodeid`/`name` 非空、`outcome` 在枚举内、`duration` 有限非负、`message` 字符串；
- 逐项统计与 `summary` 一致。

这相当于在“不可信的子进程输出”和“浏览器渲染”之间加了一道 schema 防火墙。

### 6.8 `app/doctor.py` — 环境诊断

**负责**：给人看的检查结果；模型缺失时给出 `ollama pull` 建议。

**不负责**：运行测试。

**注意**：当前分支没有 `tests/test_doctor.py`（`feat/test-reports` 分支有，但未合并）。`doctor.main()` 的返回码和分支没有自动化覆盖，只能靠手工验证。

### 6.9 `web/app.js` — 前端状态机

**负责**：拉 bootstrap、渲染模型/用例、提交运行、轮询状态、渲染统计和表格、toast、复制日志、根据四种状态字段决定提示文案。

**不负责**：校验结果 schema（后端已做）、直接访问 Ollama。

所有动态内容用 `textContent` 写入，不用 `innerHTML`，这是本项目重要的 XSS 防护习惯。

**关键函数**：

| 函数 | 位置 | 作用 |
|---|---|---|
| `executionHint(run, meta, resultHint)` | `web/app.js:73` | 决定执行提示；失败时按 `execution_status`/`returncode`/`result_status` 排序 |
| `logWarning(run)` | `web/app.js:86` | 把 `output_status` 映射为日志警告 |
| `completionMessage(run)` | `web/app.js:91` | 生成完成 toast |
| `renderStats(summary, elapsed)` | `web/app.js:232` | 通过率、耗时、跳过/失败计数 |
| `renderResults()` | `web/app.js:260` | 按筛选条件渲染表格 |
| `renderRun(run)` | `web/app.js:301` | 主渲染入口 |
| `loadBootstrap()` | `web/app.js:363` | 初始化 |
| `pollRun()` | `web/app.js:380` | 700ms 轮询，失败 1800ms 重试 |
| `startRun(event)` | `web/app.js:397` | 提交运行 |

---

## 7. 关键函数逐个解释

### 7.1 `build_pytest_command(options)`

`app/web.py:128`

- 输入：网页 POST 的 JSON 对象。
- 输出：`list[str]`，可直接交给 `subprocess.Popen`。
- 关键行为：
  - suite 必须是 `{"all","offline","api","errors","response"}` 之一，且必须是 `str`；先判类型再判集合，避免 `["offline"]` 触发 `TypeError: unhashable type`。
  - 真实 API 套件（`all`、`api`）要求 `model` 非空且 ≤200 字符、`timeout_seconds` 是 1–1800 的有限数字、`case_ids` 非空且都是字符串、不重复、都存在于当前用例文件。
  - 用 `--case-id` 逐个追加，不用逗号拼接。
  - `errors`/`response` 追加 `-m <marker>`；`api` 追加 `-m api`；`all` 不加 marker。
- 为什么返回数组：避免 shell 注入和 Windows 引号解析问题。
- 失败方式：`ValueError`（400）、`ConfigError`（500）。

### 7.2 `get_bootstrap()`

`app/web.py:194`

- 读取配置和用例；用 `replace` 把健康检查超时压到最多 3 秒；调用 `list_models()`。
- Ollama 不可用时**不抛错**，而是返回 `{"online": false, "models": [], "error": "..."}`，让页面仍能展示离线测试能力。
- 配置/用例错误会让 `ConfigError` 继续向上抛，由 `do_GET` 转成 500。

### 7.3 `RunManager.start(command, suite)`

`app/web.py:259`

- 加锁检查 `status == "running"`，否则生成 `uuid4().hex`。
- 重置整个状态字典，记录 `_started_monotonic` 用于实时计算 elapsed。
- 释放锁后启动 daemon 线程，立即返回快照。
- 潜在边界：如果 `thread.start()` 本身抛异常（极端资源不足），状态会停在 `running`，没有 try/except 复位。概率低，但属于未覆盖路径。

### 7.4 `RunManager._execute(command, run_id)`

`app/web.py:429`

这是整个项目最复杂的函数，核心是“**分类，而不是吞掉**”：

```python
returncode = -1
execution_status = "start_failed"
result_status = "missing"
output_status = "failed"
results = None
...
finally:
    passed = (
        execution_status == "completed"
        and returncode == 0
        and result_status == "valid"
        and results is not None
        and results["summary"]["failed"] == 0
        and results["exit_status"] == returncode
    )
    self._state["status"] = "passed" if passed else "failed"
```

六个条件缺一不可。特别注意：

- `returncode == 0` 不够：如果结果文件缺失/过期/格式坏，仍然 failed。
- `summary.failed == 0` 不够：如果结构化结果和真实退出码不一致，仍然 failed。
- `execution_status == "completed"` 不够：无法确认退出码时，即使结果看起来通过，也不判定为 passed。

### 7.5 `_collect_stdout(process)`

`app/web.py:319`

逐行读取 `process.stdout`，任何异常都捕获并返回 `"partial"`。这是**有意为之**的宽泛捕获：这里位于工作线程，异常如果逃出去会杀死线程、留下未回收的子进程。注释明确写了 `# noqa: BLE001 - must never crash the worker`。

注意它捕获的是 `Exception`，不会吞掉 `KeyboardInterrupt`/`SystemExit`（`BaseException`）。

### 7.6 `_reap_process(process, stdout_drained)`

`app/web.py:334`

- 如果 stdout 正常读完：给子进程 10 秒宽限，`process.wait(timeout=10)`。
- 如果 stdout 读取中断：子进程可能阻塞在写满的管道上，直接 `poll()`，还活着就 `terminate()`。
- `_terminate_and_reap()` 在 terminate 后再等 10 秒，超时则 `kill()` 再等 10 秒。
- terminate 抛 `OSError` 时，`_recheck_after_failed_terminate()` 先 `poll()`，因为子进程可能在 terminate 和 poll 之间自己退出了。
- 所有等待都有上限，避免一个卡死的子进程永久阻塞 worker。

### 7.7 `_load_results(run_id)`

`app/web.py:287`

分类结果文件：

| 情况 | `result_status` | 是否展示结果 |
|---|---|---|
| 文件不存在 | `missing` | 否 |
| 读取失败（OSError/编码错误） | `unreadable` | 否 |
| JSON 解析失败 | `invalid` | 否 |
| 顶层不是对象 | `invalid` | 否 |
| `run_id` 缺失/为空 | `invalid` | 否 |
| `run_id` 与本次不符 | `stale` | 否 |
| schema 校验失败 | `invalid` | 否 |
| 全部通过 | `valid` | 是 |

`run_id` 检查解决的是“读到上一次运行的旧结果”这个真实竞态。

### 7.8 `_results_validation_error(payload)`

`app/web.py:67`

返回第一个不可信原因，全部通过返回 `None`。它比“能不能渲染”更严格，属于**信任边界**：子进程写出的文件不能直接喂给前端。

### 7.9 `ConsoleHandler` 的请求处理

- `_request_is_local()`：解析 `Host`，要求主机名是 localhost/127.0.0.1，端口为空或等于实际端口。
- `_origin_is_allowed()`：没有 Origin 视为允许（非浏览器客户端）；有 Origin 必须 `http` 且 `netloc` 与 Host 完全一致（忽略大小写）。
- `_discard_body()`：拒绝请求前把未读 body 读掉，避免 Windows 上连接被重置。
- `_read_json_body()`：长度 1–16384、`application/json`、UTF-8、合法 JSON。
- `do_GET`：`/api/bootstrap`、`/api/status`、`/report`、静态白名单、404；捕获 `FileNotFoundError`、`ConfigError`、`OSError`。
- `do_POST`：只允许 `/api/run`；捕获 `ValueError`→400、`RuntimeError`→409、`ConfigError`→500。

### 7.10 `tests/conftest.py` 的 fixture

- `settings`（session）：加载配置，应用 `--model`/`--api-timeout` 覆盖。
- `api_case`（function，参数化）：每个用例一条参数。
- `api_response_cache`（module）：每个测试模块一个字典。
- `api_response`（function）：同模块内同一 case 只请求一次。

为什么 `api_response_cache` 是 module 而不是 session：fixture 的参数化实例和模块边界更容易推理；session 级缓存跨模块共享，可能在用例 id 重复时产生意外复用。对当前单模块 API 测试，两者行为相同。

---

## 8. 接口契约汇总

### 8.1 `config.json`

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| `base_url` | string | 是 | 非空，http/https，去尾部 `/` |
| `model` | string | 是 | 非空，trim |
| `timeout_seconds` | number | 是 | 有限、>0，拒绝 bool |
| `test_cases_file` | string | 否 | 默认 `data/test_cases.json`；相对路径基于配置文件目录 |

### 8.2 `data/test_cases.json`

```json
{
  "cases": [
    {
      "id": "addition",
      "prompt": "只回答数字：1+1等于几？...",
      "rules": [{"type": "contains_any", "values": ["2", "二"]}]
    }
  ]
}
```

- `cases` 必须是非空数组；
- 每项 `id` 非空且唯一，`prompt` 非空，`rules` 非空；
- 每条规则必须能通过 `validate_rule`。

### 8.3 Ollama `/api/chat` 响应契约

项目只接受：

```json
{
  "message": {
    "content": "非空字符串"
  }
}
```

顶层必须是对象，`message` 必须是对象，`content` 必须是字符串，`strip()` 后不能为空。其他字段一律忽略。

### 8.4 结构化结果契约（`reports/web-results.json`）

```json
{
  "run_id": "32 位十六进制",
  "finished_at": "ISO 8601 字符串",
  "exit_status": 0,
  "summary": {
    "total": 1,
    "passed": 1,
    "failed": 0,
    "skipped": 0,
    "duration": 0.005
  },
  "tests": [
    {
      "nodeid": "tests/test_client.py::test_context_manager_closes_session",
      "name": "test_context_manager_closes_session",
      "outcome": "passed",
      "duration": 0.0004,
      "message": ""
    }
  ]
}
```

约束见 7.8。`outcome` 只允许 `passed`、`failed`、`skipped`。

### 8.5 运行快照契约（`/api/status`）

| 字段 | 含义 |
|---|---|
| `run_id` | 本次运行 id；空闲时为空串 |
| `suite` | 本次测试范围 |
| `status` | `idle` / `running` / `passed` / `failed` |
| `execution_status` | `null` / `completed` / `start_failed` / `reap_failed` |
| `result_status` | `null` / `valid` / `missing` / `unreadable` / `invalid` / `stale` |
| `output_status` | `null` / `complete` / `partial` / `failed` |
| `output` | 最多最后 250000 字符的 pytest 输出 |
| `results` | 校验通过的结果对象或 `null` |
| `returncode` | 子进程退出码或 `null` |
| `elapsed` | 运行中实时计算，结束后固定 |

### 8.6 HTTP 接口

| 方法 | 路径 | 成功 | 常见失败 |
|---|---|---|---|
| GET | `/api/bootstrap` | 200 配置+用例+健康+当前运行 | 403 非本地；500 配置/文件错误 |
| GET | `/api/status` | 200 快照 | 403 非本地 |
| POST | `/api/run` | 202 运行快照 | 400 参数；403 非本地/跨站；404 路径；409 忙；500 配置 |
| GET | `/report` | 200 HTML + CSP | 403；404 未生成 |
| GET | `/`、`/styles.css`、`/app.js`、`/favicon.svg` | 200 | 403、404 |

### 8.7 环境变量与命令行选项

| 名称 | 产生方 | 消费方 | 作用 |
|---|---|---|---|
| `LATC_RUN_ID` | `RunManager._execute` | `ResultCollector.pytest_sessionfinish` | 把 run_id 写进结果，防止旧结果被误用 |
| `PYTHONUTF8=1` | `RunManager._execute` | Python 子进程 | 强制 UTF-8，减少 Windows 编码问题 |
| `--run-api` | web 命令 / 用户 | `tests/conftest.py` | 显式启用真实模型测试 |
| `--model` | web 命令 / 用户 | `settings` fixture | 覆盖配置模型 |
| `--api-timeout` | web 命令 / 用户 | `settings` fixture | 覆盖超时 |
| `--case-id` | web 命令 / 用户 | `pytest_collection_modifyitems` | 选择真实 API 用例 |
| `--results-json` | web 命令 / 用户 | `app.result_plugin` | 指定结构化结果文件 |

---

## 9. 数据流图

### 9.1 正常请求流程

```mermaid
flowchart LR
  U["用户选择 suite/model/timeout/case_ids"] --> V["build_pytest_command 校验"]
  V --> Q["pytest 参数数组"]
  Q --> P["pytest 子进程"]
  P --> C["OllamaClient.send_prompt"]
  C --> O["Ollama /api/chat"]
  O --> R["HTTP 200 + message.content"]
  R --> X["check_response + extract_answer"]
  X --> G["validate_answer 规则"]
  G --> L["ResultCollector"]
  L --> J["web-results.json"]
  J --> W["_load_results + schema 校验"]
  W --> S["/api/status 快照"]
  S --> F["app.js renderRun"]
  F --> UI["统计卡 / 结果表 / toast"]
```

### 9.2 异常请求流程

```mermaid
flowchart TD
  A["send_prompt"] --> B{"请求结果"}
  B -->|"Timeout"| C["OllamaTimeoutError"]
  B -->|"ConnectionError"| D["OllamaConnectionError"]
  B -->|"其他 RequestException"| E["OllamaRequestError"]
  B -->|"HTTP 非 200"| F["OllamaHTTPError"]
  B -->|"200 但 JSON 非法"| G["OllamaResponseError"]
  B -->|"200 但字段缺失/空白"| G
  C --> H["pytest setup error"]
  D --> H
  E --> H
  F --> H
  G --> H
  H --> I["ResultCollector 记为 failed"]
  I --> J["exit_status 非 0"]
  J --> K["web status = failed"]
  K --> L["前端展示失败/错误提示"]
```

### 9.3 测试结果收集流程

```mermaid
flowchart TD
  A["pytest 运行"] --> B["makereport: setup"]
  B --> C["makereport: call"]
  C --> D["makereport: teardown"]
  B --> E["ResultCollector 合并 nodeid"]
  C --> E
  D --> E
  E --> F["优先级: passed < skipped < failed"]
  F --> G["sessionfinish"]
  G --> H["Counter 统计"]
  H --> I["写 .tmp"]
  I --> J["replace 为 web-results.json"]
  J --> K["web 读取"]
  K --> L{"run_id 匹配?"}
  L -->|否| M["stale，丢弃"]
  L -->|是| N{"schema 合法?"}
  N -->|否| O["invalid，丢弃"]
  N -->|是| P["valid，展示"]
```

### 9.4 HTML 报告生成流程

```mermaid
flowchart TD
  A["pytest 命令包含 --html=reports/web-report.html"] --> B["pytest-html 生成自包含文件"]
  B --> C["浏览器 GET /report"]
  C --> D{"文件存在?"}
  D -->|否| E["404 报告尚未生成"]
  D -->|是| F["读取字节"]
  F --> G["附加 CSP / X-Frame-Options / nosniff"]
  G --> H["浏览器渲染"]
```

---

## 10. 异常传播路径

```mermaid
flowchart TB
  subgraph LOW["最底层"]
    R1["requests.Timeout"]
    R2["requests.ConnectionError"]
    R3["requests.RequestException"]
    R4["ValueError / JSONDecodeError"]
    R5["OSError / UnicodeDecodeError"]
  end

  subgraph CLIENT["client.py"]
    E1["OllamaTimeoutError"]
    E2["OllamaConnectionError"]
    E3["OllamaRequestError"]
    E4["OllamaHTTPError / OllamaResponseError"]
  end

  subgraph TEST["pytest 层"]
    T1["测试内 pytest.raises"]
    T2["fixture setup error"]
    T3["ResultCollector: failed"]
    T4["exit_status != 0"]
  end

  subgraph WEB["web.py"]
    W1["get_bootstrap: 捕获 OllamaError<br/>转成 ollama.error"]
    W2["do_GET/do_POST: ConfigError → 500"]
    W3["build_pytest_command: ValueError → 400"]
    W4["RunManager: 分类为 start_failed / reap_failed / missing / invalid / stale"]
    W5["finally: status 一定离开 running"]
  end

  subgraph UI["app.js"]
    U1["resultStatusHints / executionStatusHints"]
    U2["toast / 行内提示 / 日志警告"]
  end

  R1 --> E1
  R2 --> E2
  R3 --> E3
  R4 --> E4
  R5 --> W4
  E1 --> T1
  E2 --> T2
  E3 --> T2
  E4 --> T1
  T2 --> T3
  T3 --> T4
  T4 --> W4
  E1 --> W1
  E2 --> W1
  W2 --> U1
  W3 --> U1
  W4 --> U1
  U1 --> U2
```

用表格再确认一次：

| 异常/状态 | 产生位置 | 谁捕获 | 最终表现 |
|---|---|---|---|
| `requests.Timeout` | `Session.request` | `_request` | `OllamaTimeoutError`，保留 `__cause__` |
| `requests.ConnectionError` | `Session.request` | `_request` | `OllamaConnectionError` |
| 其他 `RequestException` | `Session.request` | `_request` | `OllamaRequestError` |
| HTTP 非 200 | `check_response` | 无（向上抛） | `OllamaHTTPError` |
| JSON 非法 | `check_response` | 无 | `OllamaResponseError` |
| 字段缺失/空白 | `extract_answer` | 无 | `OllamaResponseError` |
| 配置字段非法 | `load_config` | `doctor` / `do_GET` / `do_POST` | 退出码 1 或 HTTP 500 |
| 网页参数非法 | `build_pytest_command` | `do_POST` | HTTP 400 |
| 已有运行 | `RunManager.start` | `do_POST` | HTTP 409 |
| 子进程启动失败 | `Popen` | `_execute` 内部分类 | `start_failed`，status failed |
| stdout 读取失败 | `_collect_stdout` | 自捕获 | `output_status=partial`，不一定影响最终判定 |
| 结果文件缺失/损坏/过期 | `_load_results` | 自捕获 | `missing/unreadable/invalid/stale`，status failed |
| 退出码无法确认 | `_reap_process` | 自捕获 | `reap_failed`，status failed |
| 前端字段缺失 | `renderRun` | 前端容错 | 使用默认 hint，不崩溃（DOM 测试覆盖） |

---

## 11. 运行状态机

```mermaid
stateDiagram-v2
  [*] --> idle
  idle --> running: POST /api/run
  running --> passed: 6 个通过条件全部满足
  running --> failed: 任一条件不满足
  passed --> running: 下一次运行
  failed --> running: 下一次运行
  note right of running
    execution_status / result_status /
    output_status 在同一次运行内逐步填充
  end note
```

`status` 是**总闸门**；另外四个字段是**解释信息**，用来回答“为什么失败”：

- `execution_status`：进程有没有正常启动、有没有确认退出。
- `result_status`：结果文件有没有、能不能读、是不是本次、schema 对不对。
- `output_status`：日志采集是否完整。
- `returncode`：真实退出码；`None` 表示无法确认。

---

## 12. 初学者最容易误解的 15 个点

1. **`status == "passed"` 不等于 `pytest` 退出码为 0**。它要求六个条件同时满足（见 7.4）。退出码 0 但结果文件缺失，仍然是 failed。

2. **`skipped` 不等于失败**。9 个真实 API 用例在离线模式下 skipped，exit code 仍是 0，web 判定 passed。skipped 是“未执行”，不是“执行失败”。

3. **HTTP 200 不等于业务成功**。`check_response` 之后还有 JSON、字段、类型、空白检查；`validate_answer` 之后还有业务规则。三层都可能失败。

4. **Mock 测试通过不等于 Ollama 可用**。`test_errors.py` 用假异常验证“翻译逻辑”，它证明的是代码分支，不是本机服务状态。

5. **“快速离线”仍然收集真实 API 用例**。只是加了 skip marker。看到 9 个 skipped 不是 bug。

6. **`all` 不是“离线 + API 两个 marker 的并集”**。它不给 `-m` 过滤，会跑全部测试，并用 `--case-id` 把未选中的真实 API 用例反选掉。

7. **pytest 不会自动加载 `app.result_plugin`**。必须显式 `-p app.result_plugin`；这是 web 命令里固定加上的。`pytest.ini` 里没有注册它。

8. **`run_id` 不是装饰**。没有它，上一次运行的 `web-results.json` 可能被当成本次结果，导致“旧绿盖新红”。

9. **四个状态字段含义不同**。`status` 是结论，`execution_status` 是进程事实，`result_status` 是文件事实，`output_status` 是日志事实。把它们混成一个布尔值会丢失排障信息。

10. **pytest 的 ERROR 在项目结果里变成了 failed**。`ResultCollector` 只有 passed/failed/skipped 三个枚举；setup/teardown 错误 `report.outcome == "failed"`。所以 UI 上不会出现“错误”这个独立类别。

11. **`trust_env=False` 不是多余设置**。本次实测：默认 session 访问 `127.0.0.1:11434` 被系统代理拦截成 `ProxyError`；关闭 env 信任后返回 200。

12. **HTML 报告不是项目自己生成的**。没有 `HTMLReport` 类；是 pytest-html 生成，web.py 只负责转发和加安全头。

13. **README 的测试数量已经过期**。README 写的是“126 collected, 117 passed, 9 skipped”（`README.md:204`），当前实际是 164 collected、155 passed、9 skipped。读文档时要以 `pytest --collect-only` 和实际运行为准。

14. **页面在运行中刷新后不会自动恢复轮询**。`loadBootstrap()` 只调用 `renderRun(data.run)`，没有在 `run.status === "running"` 时调用 `pollRun()`（`web/app.js:363-378`）。服务端仍在跑，但页面不会自动更新，需要再刷新或重新触发。这是当前代码的真实缺陷，不是“设计如此”。

15. **终端里显示的 `$ python pytest --verbose` 少了一个 `-m`**。`app/web.py:455` 用 `' '.join(command[2:])`，把 `command = [python, -m, pytest, --verbose]` 显示成了 `python pytest --verbose`。实际执行的命令是对的，显示是错的。测试 `test_execute_reads_matching_results_and_marks_passed` 还把这个错误显示写进了断言。

---

## 13. 阅读这个项目的建议顺序

1. `app/errors.py`（5 分钟）：先认识错误类型。
2. `app/config.py` + `data/test_cases.json`（15 分钟）：知道输入长什么样。
3. `app/client.py`（30 分钟）：一条请求怎么发、怎么解析、怎么翻译异常。
4. `app/validation.py` + `app/cases.py`（20 分钟）：回答怎么被判分。
5. `tests/conftest.py` + `tests/test_api.py` + `tests/test_client.py`（30 分钟）：测试怎么组织、Mock 怎么用。
6. `app/result_plugin.py` + `tests/test_result_plugin.py`（30 分钟）：pytest 插件和结果契约。
7. `app/web.py` 的 `RunManager`（60 分钟）：进程生命周期和可信度判定。
8. `web/app.js` 的 `renderRun` / `pollRun`（30 分钟）：状态怎么变成界面。
9. `tests/test_web.py` + `tests/frontend/dom_check.js`（60 分钟）：回归测试怎么写。

阅读时始终问三个问题：

- 这段代码在**防哪种失败**？
- 如果删掉它，**哪个测试会失败**？
- 这个失败最终会以**哪个状态字段**出现在界面上？
