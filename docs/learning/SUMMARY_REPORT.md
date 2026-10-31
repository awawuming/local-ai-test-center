# Local AI Test Center 逆向分析与学习资产建设总结报告

> 报告日期：2026-10-30
> 分析对象：`D:\练手练习\项目\local-ai-test-center-ci`
> 当前分支：`fix/false-positive-run-status`
> HEAD：`b24f358 fix(web): harden run lifecycle and status observability`
> 报告性质：项目理解、测试审计、教学资产建设，以及后续 Top 3 优化
>
> **更新（2026-10-30）**：本报告前半部分记录的是 `b24f358` 基线分析。随后已按 Top 3 建议实施优化，生产代码、测试和 CI 均已修改，具体差异见 [OPTIMIZATION_CHANGELOG.md](OPTIMIZATION_CHANGELOG.md)。当前结果：**169 collected，160 passed，9 skipped**；未 commit、未 push。

---

## 0. 一页摘要

本次工作完成了逆向分析、调用链梳理、测试体系审计、异常处理审查，产出了 6 份学习文档和 1 份总结报告，并在用户授权后落地了 Top 3 优化。所有结论均来自实际代码、实际测试运行和实际浏览器验证。

| 指标 | 基线 `b24f358` | 优化后（当前工作区） |
|---|---|---|
| 收集测试 | 164 项 | **169 项** |
| 离线执行 | 155 passed, 9 skipped | **160 passed, 9 skipped, 13 warnings, 12.00s** |
| 结果 schema | `passed/failed/skipped` | `passed/failed/error/skipped` + `collection_errors` |
| 契约测试 | 无 | 真实 collector payload 直接过共享校验器 |
| 刷新轮询 | 不恢复 | 已恢复并加 DOM 回归 |
| CI DOM | 可能 skip | `LATC_REQUIRE_BROWSER=1` 强制运行 |
| 源码规模 | `app/` 9 个 Python 文件，约 1225 行 | 新增 `app/results.py`，约 1375 行 |
| 生产代码改动 | 0 | **Top 3 已实施** |
| Git 提交 / push / PR | 0 | **0（仍未提交）** |
| 工作区状态 | 仅 `?? docs/learning/` | 生产/测试/CI 修改 + `?? docs/learning/` |

一句话结论：**这是一个“测试意识明显高于平均水平、状态判定设计值得学习，但契约治理、错误语义和模块边界仍有欠账”的教学型项目。** 基线综合工程评分约 **7.7/10**；Top 3 落地后，契约治理和错误语义两项已明显改善。

---

## 1. 任务目标与执行边界

### 1.1 任务目标

以三个角色完成工作：

- **高级 Python 测试工程师**：审查测试是否真的能发现问题，区分 Unit / Integration / E2E，识别 Mock 过度、断言不足和覆盖缺口。
- **软件架构导师**：从真实代码反推架构、调用链、接口契约和数据流，解释模块为什么这样拆。
- **技术课程设计师**：把理解过程转化为可练习、可验收、有参考答案的学习资产。

核心目标不是增加功能，而是让主要依赖 Vibe Coding 的开发者真正理解已有项目。

### 1.2 执行边界

明确遵守以下约束：

- 不修改生产代码。
- 不删除或改写现有测试。
- 不通过修改预期结果来强行让测试通过。
- 不修改依赖版本或运行环境。
- 不覆盖已有重要文档。
- 不执行 `git reset`、`git clean`、强制覆盖或批量删除。
- 不 commit、不 push、不创建 PR、不 merge。
- 不把私有仓库内容上传给第三方。
- 保留工作区原有未提交改动。

### 1.3 合规结果

| 检查项 | 结果 |
|---|---|
| `git diff --stat` | 空 |
| `git status --short` | 仅 `?? docs/learning/` |
| 现有测试文件 | 未修改、未删除 |
| 依赖与环境 | 未修改 |
| Git 历史 | 未新增提交 |
| 远程仓库 | 未推送 |

---

## 2. 分析对象澄清

用户最初给出的路径是：

```
D:\练手练习\项目\local-ai-test-center
```

实际检查发现该目录：

- 没有 `.git`；
- 内容旧于当前仓库；
- 无法提供分支、提交历史、PR 线索。

因此实际分析对象改为：

```
D:\练手练习\项目\local-ai-test-center-ci
```

该目录是真实 Git 仓库，包含完整历史、CI 配置和分支。后续所有文件路径、行号、测试数量和结论均以该目录为准。

这是一条重要的工程事实：**同名目录不等于同一个项目快照。** 在不确认 Git 状态前直接分析，很容易把旧代码当成现状。

---

## 3. 项目快照

### 3.1 技术栈

| 类别 | 实际值 |
|---|---|
| 语言 | Python 3.14.4 |
| 测试框架 | pytest 9.2.0 |
| 报告插件 | pytest-html 4.2.0 |
| HTTP 客户端 | requests 2.34.2 |
| 模型服务 | Ollama（默认 `http://127.0.0.1:11434`） |
| 默认模型 | `deepseek-r1:8b` |
| 前端 | 原生 HTML / CSS / JavaScript，无构建工具、无 CDN |
| CI | GitHub Actions，Ubuntu，Python 3.10–3.14 |
| 依赖声明 | `requests>=2.31,<3`、`pytest>=8,<10`、`pytest-html>=4,<5` |

### 3.2 源码结构

| 文件 | 行数 | 职责 |
|---|---:|---|
| `app/__init__.py` | 7 | 包标记 |
| `app/errors.py` | 30 | 异常族：`ConfigError`、`OllamaError` 及 5 个子类 |
| `app/config.py` | 97 | 读取并校验 `config.json`，冻结 `Settings` |
| `app/client.py` | 149 | Ollama HTTP 客户端，请求、响应检查、回答提取、模型列表 |
| `app/validation.py` | 82 | 4 种质量规则：`contains_any`、`contains_all`、`regex`、`json_object` |
| `app/cases.py` | 59 | 加载并校验提示词用例，生成冻结 `PromptCase` |
| `app/result_plugin.py` | 78 | pytest 插件，收集逐项结果并原子写入 JSON |
| `app/web.py` | 678 | 本地 HTTP 服务、运行管理、结果校验、进程回收、静态文件 |
| `app/doctor.py` | 45 | 命令行环境体检 |
| `web/app.js` | 460 | 控制台交互、轮询、状态渲染、Toast |
| `web/index.html` | 228 | 页面结构 |
| `web/styles.css` | 371 | 主题与布局 |

### 3.3 测试分布

| 测试文件 | 用例数 | 主要职责 |
|---|---:|---|
| `tests/test_api.py` | 9 | 真实 Ollama API（默认 skip） |
| `tests/test_client.py` | 7 | 客户端请求构造与输入拒绝 |
| `tests/test_config.py` | 17 | 配置类型、范围、路径校验 |
| `tests/test_errors.py` | 3 | 网络异常翻译与因果链 |
| `tests/test_response.py` | 13 | HTTP 状态、JSON、字段、空白回答 |
| `tests/test_validation.py` | 16 | 质量规则与失败原因 |
| `tests/test_result_plugin.py` | 10 | pytest 插件结果收集 |
| `tests/test_web.py` | 88 | 运行生命周期、HTTP 安全、结果 schema |
| `tests/test_frontend_dom.py` | 1 | 真实浏览器 DOM 渲染 |
| **合计** | **164** | 本轮离线执行 155 passed / 9 skipped |

### 3.4 三个入口

| 入口 | 命令 | 作用 |
|---|---|---|
| 环境体检 | `python -m app.doctor` | 检查配置、Ollama 连通性、模型是否存在 |
| Web 控制台 | `python -m app.web` | 启动本地服务，浏览器操作测试运行 |
| 测试主体 | `python -m pytest` | 离线测试；加 `--run-api` 才跑真实模型 |

---

## 4. 架构逆向结论

### 4.1 分层与依赖方向

```mermaid
flowchart LR
    subgraph Entry[入口层]
        Doctor[app.doctor]
        Web[app.web]
        Pytest[python -m pytest]
    end

    subgraph Config[配置与数据]
        ConfigPy[app.config]
        Cases[app.cases]
    end

    subgraph Core[核心能力]
        Client[app.client]
        Validation[app.validation]
        Errors[app.errors]
    end

    subgraph Reporting[结果与展示]
        Plugin[app.result_plugin]
        Frontend[web/app.js]
    end

    Doctor --> ConfigPy
    Doctor --> Client
    Web --> ConfigPy
    Web --> Cases
    Web --> Plugin
    Web --> Frontend

    Pytest --> Cases
    Pytest --> Client
    Pytest --> Validation
    Pytest --> Plugin

    Client --> Errors
    ConfigPy --> Errors
    Cases --> ConfigPy
    Validation --> Errors
```

依赖方向整体是单向的：入口依赖核心，核心不反向依赖 Web；`errors.py` 位于最底层，不依赖业务模块。这是项目结构上最健康的一点。

### 4.2 三条主要调用链

**CLI 体检链**

```
python -m app.doctor
  → load_config()
  → OllamaClient.list_models()
  → check_response() / extract_answer()
  → 输出配置、连通性、模型列表
  → 捕获 ConfigError / OllamaError，返回非零退出码
```

**测试执行链**

```
python -m pytest
  → conftest.py 解析 --run-api / --model / --case-id
  → 加载 data/test_cases.json
  → 对每个 case 请求 Ollama /api/chat
  → check_response() 校验 HTTP + JSON
  → extract_answer() 校验 message.content
  → validate_answer() 应用质量规则
  → ResultCollector 收集逐项结果
  → pytest_sessionfinish 原子写入 reports/results.json
  → pytest-html 生成 reports/report.html
```

**Web 控制台链**

```
浏览器
  → GET /api/bootstrap（配置、模型、用例、当前状态）
  → POST /api/run
      → RunManager.start() 创建 run_id、启动 daemon 线程
      → _execute() 启动 pytest 子进程
      → _collect_stdout() 持续采集输出
      → _reap_process() 有界等待、terminate/kill 升级
      → _load_results() 读取并校验 results.json
      → 六条件谓词决定 passed / failed
  → GET /api/status 轮询
  → 前端 renderRun() 渲染状态、结果、日志、Toast
```

### 4.3 最核心的设计：六条件通过判定

`app/web.py` 的 `RunManager._execute` 在 `finally` 中使用以下谓词：

```python
passed = (
    execution_status == "completed"
    and returncode == 0
    and result_status == "valid"
    and results is not None
    and results["summary"]["failed"] == 0
    and results["exit_status"] == returncode
)
```

这六个条件分别防住：

| 条件 | 防住的问题 |
|---|---|
| `execution_status == "completed"` | 子进程没启动或无法回收 |
| `returncode == 0` | pytest 本身失败 |
| `result_status == "valid"` | 结果缺失、损坏、过期、schema 不合法 |
| `results is not None` | 空结果被当成通过 |
| `summary.failed == 0` | exit code 为 0 但存在失败用例 |
| `exit_status == returncode` | 结果文件与本次进程不匹配 |

这是整个项目最值得学习的代码。它体现了一个关键测试原则：**“HTTP 200 / 进程退出 0”都不等于“业务成功”，通过必须是多源证据的交集。**

### 4.4 关键接口契约

| 契约 | 生产端 | 消费端 | 当前状态 |
|---|---|---|---|
| `config.json` 字段 | 人工维护 | `app/config.py` | 有类型/范围校验 |
| Ollama `/api/chat` 响应 | Ollama | `app/client.py` | 校验 JSON、`message`、`content` |
| 测试用例 JSON | 人工维护 | `app/cases.py` | 校验结构与规则 |
| 结果 JSON | `ResultCollector` | `app/web.py` | 两边各自实现校验，缺交叉测试 |
| `/api/status` 字段 | `app/web.py` | `web/app.js` | 有字符串级契约测试，缺完整类型契约 |
| 前端 DOM 结构 | `index.html` | `app.js` / DOM 测试 | 有真实浏览器测试 |

其中“结果 JSON”是当前最脆弱的契约：生产端和消费端是两份独立代码，没有自动化测试保证它们始终一致。

---

## 5. 测试体系审计

### 5.1 分层现状

| 层级 | 本项目中的实际含义 | 代表 |
|---|---|---|
| Unit | 不启动真实进程、不访问网络，用 Mock/Fake/纯函数 | `test_config`、`test_validation`、`test_response`、大部分 `test_web` |
| Integration | 真实 pytest 进程 + 临时目录 + 插件 | `test_result_plugin` 的 `pytester` 用例 |
| E2E | 真实浏览器 + 真实前端资源 | `test_frontend_dom`（依赖本机 Chrome/Edge） |
| Real API | 真实 Ollama 服务 | `test_api`（默认 skip，需 `--run-api`） |

### 5.2 十二场景覆盖结论

| # | 场景 | 覆盖 | 主要缺口 |
|---|---|---|---|
| 1 | 正常请求 | ✅ | 真实 API 本轮只实测 1 个 case |
| 2 | 空输入 | ✅ | 未覆盖 Unicode 空白/零宽字符 |
| 3 | 无效类型 | ✅ | 未覆盖 `str` 子类、`Decimal`、超长 model |
| 4 | HTTP 500 | 🟡 | 无真实 HTTP 服务集成测试；不检查错误响应体 |
| 5 | 超时 | 🟡 | 无真实慢服务；未验证 socket 超时；未测 `list_models` |
| 6 | ConnectionError | 🟡 | 无真实端口拒绝；未测 bootstrap 降级 |
| 7 | JSON 解析失败 | ✅ | `HTTP 200 + HTML` 未显式测，但逻辑等价覆盖 |
| 8 | 缺字段 | ✅ | 未覆盖容器/字符串子类 |
| 9 | content 为空 | ✅ | `content=""` 未单列，等价类已覆盖 |
| 10 | 回答质量异常 | ✅ | 多规则同时失败、正则回溯、全半角未测 |
| 11 | 结果收集异常 | 🟡 | 无 collection error、无写文件失败、无插件自身异常 |
| 12 | HTML 报告异常 | 🟡 | 无生成失败、无真实报告内容断言、无并发读 |

### 5.3 测试设计的优点

1. **假对象设计好**：`tests/test_web.py` 的 `FakeProcess` 能精确控制 `poll`、`wait`、`terminate`、`kill` 的返回值与异常，覆盖真实环境难以稳定复现的进程状态机。
2. **拒绝类测试断言副作用**：例如空 prompt 测试不仅断言异常，还断言 `session.request` 没有被调用。
3. **异常测试断言因果链**：不只断言异常类型，还检查 `__cause__`，防止异常被吞后重新包装成无信息错误。
4. **真实 pytest 插件测试**：用 `pytester` 生成真实结果，而不是手写一个“看起来像结果”的 JSON。
5. **真实浏览器 DOM 测试**：`tests/test_frontend_dom.py` 用 headless Chrome/Edge 验证渲染，能抓住“后端对、前端错”的问题。
6. **安全测试同时覆盖拒绝与放行**：非本地 Host、跨站 Origin 被拒绝，同源 Origin 被放行，避免安全校验误杀正常请求。

### 5.4 测试设计的主要缺口

1. **无跨模块契约测试**：`ResultCollector` 写出的结果与 `_results_validation_error` 的校验规则没有自动化对齐。
2. **无 collection error 测试**：pytest 收集阶段失败时，结果是 `total=0`、`exit_status=2`，但前端提示“存在失败用例”，语义错误。
3. **`doctor.py` 无测试**：配置错误、模型缺失、Ollama 不可达三条路径都没有自动化覆盖。
4. **无真实 HTTP 故障集成测试**：超时、连接拒绝、500 都只通过 Mock 验证。
5. **报告生成失败无测试**：pytest-html 写文件失败时 Web 的行为没有覆盖。
6. **DOM 测试在 CI 可能 skip**：CI 镜像不保证有 Chrome，且 `test_frontend_dom.py` 找不到浏览器时会 skip。
7. **无覆盖率门槛、无 lint/type check**：CI 只跑 pytest。

---

## 6. 异常处理审查结论

### 6.1 做得好的部分

- 异常族分层清晰：配置错误与 Ollama 错误分开，Ollama 内部再分连接、超时、请求、HTTP、响应。
- 网络异常翻译使用 `raise ... from exc`，保留原始因果链。
- `OllamaClient` 设置 `session.trust_env = False`，避免本机透明代理把本地请求劫持到代理。
- `_reap_process` 的每次 `wait` 都有超时，终止失败会重新检查进程是否已自行退出，避免无限阻塞。
- 结果文件使用临时文件 + `replace` 原子写入，避免读到半截 JSON。

### 6.2 发现的问题（按代码位置）

| # | 位置 | 当前行为 | 风险 | 建议 |
|---|---|---|---|---|
| 1 | `app/result_plugin.py` 的 `ResultCollector` + `app/web.py:473` + `web/app.js` | collection error 时 `total=0`、`failed=0`、`exit_status=2`，Web 判定 failed，前端却提示“存在失败用例” | 用户被误导，无法区分“收集失败”和“用例失败” | 结果中增加 `errors` 或 `collection_error`；前端按实际原因提示 |
| 2 | `app/web.py:319` 的 `_collect_stdout` | 宽 `except Exception`，记录后返回 `partial` | 能防止工作线程崩溃，但也会吞掉编程错误；异常后若 `_append_output` 再次失败，线程仍可能退出 | 缩小到 `OSError`/`UnicodeError`，保留兜底并加测试 |
| 3 | `app/web.py:259-284` 的 `RunManager.start` | 先把状态设为 `running`，再调用 `thread.start()`，后者没有异常处理 | 线程创建失败时状态永久停在 running，后续请求一直 409 | 捕获 `RuntimeError`，回滚状态并返回明确错误 |
| 4 | `app/result_plugin.py` 的 `_OUTCOME_PRIORITY` 与 `>=` | 同一 nodeid 的后续报告在优先级相同时会覆盖前一条的 outcome 和 message | call 失败后 teardown 也失败时，原始失败信息可能被覆盖，诊断信息丢失 | 同级时合并 message，或让 call 阶段优先保留 |
| 5 | `app/web.py:455` | 日志显示 `$ python {' '.join(command[2:])}`，丢掉了 `-m` | 用户复制命令无法复现，日志与实际执行不一致 | 使用完整命令或从 `command[1:]` 开始拼接；同步修正 `tests/test_web.py:618` 的错误断言 |
| 6 | `web/app.js:363-378` 的 `loadBootstrap` | 刷新页面时只 `renderRun(data.run)`，状态为 running 也不调用 `pollRun()` | 用户在测试运行中刷新页面，界面永久停在“正在执行” | 检测到 running 时调用 `pollRun()`；补 DOM 回归测试 |
| 7 | `app/web.py:257` 的 `_append_output` | 输出超过 250,000 字符时静默截断 | 用户不知道日志缺失，可能误判失败原因 | `output_status` 增加 `truncated`，或末尾追加提示 |

### 6.3 一个重要的语义问题：FAILED 与 ERROR

基线 `b24f358` 把 pytest 的 `failed` 和 `error` 都折叠进 `summary.failed`，结果 JSON 中没有独立的 `errors` 字段。由此产生：

- collection error 被显示为“存在失败用例”；
- setup/teardown error 与断言失败在 UI 上无法区分；
- 统计中的 `failed` 数量不能直接解释为“断言失败数”。

建议的结果语义：

| 状态 | 含义 |
|---|---|
| PASSED | 用例执行完成，所有断言通过 |
| FAILED | 用例执行完成，断言失败 |
| ERROR | 用例未能正常执行（setup/teardown/collection/插件异常） |
| SKIPPED | 未执行或被显式跳过 |

这不会改变 pytest 本身的退出码，但能让 Web 状态和用户提示更准确。

**优化后状态**：上述语义已落地，`outcome` 扩展为 `passed/failed/error/skipped`，`summary` 新增 `errors` 和 `collection_errors`，Web 通过判定与前端提示均已同步。

---

## 7. 交付物清单

所有文件均新建于 `docs/learning/`，没有覆盖已有文档。

| 文件 | 行数 | 大小 | 内容 |
|---|---:|---:|---|
| `PROJECT_WALKTHROUGH.md` | 1001 | 45.9 KB | 项目全景、架构图、三条调用链、时序图、模块职责、接口契约、数据流、异常传播、状态机、15 个初学者误区、阅读顺序 |
| `TEST_CASE_MATRIX.md` | 484 | 27.8 KB | Unit/Integration/E2E 定义、测试分布、12 场景矩阵、等价类与边界、Mock 设计、真实 Ollama 设计、断言设计、FAILED/ERROR 语义、P0/P1/P2 风险 |
| `LEARNING_EXERCISES.md` | 390 | 27.0 KB | 24 道练习：A1–A6 代码理解、B1–B7 测试理解、C1–C6 工程判断、D1–D5 独立设计；题面不含答案 |
| `LEARNING_EXERCISES_ANSWERS.md` | 1345 | 58.7 KB | 24 题参考解答，包含推理过程、代码、验收点；附实际运行验证记录 |
| `PR_REVIEW_CASEBOOK.md` | 629 | 30.2 KB | 7 个 PR 案例：3 个真实提交（`1a05251`、`2e099aa`、`b24f358`）+ 4 个明确标注的模拟 diff；含背景、diff、CI、风险、评审问题、结论 |
| `AI_TESTING_PROJECT_GUIDE.html` | 1594 | 105.5 KB | 13 章中文单页教程，纯 HTML/CSS/原生 JS，无外部 CDN，file:// 可打开；含卡片、流程图、代码块、折叠内容、章节导航、架构/测试/异常图、测试矩阵、学习进度、常见错误对照 |
| `OPTIMIZATION_CHANGELOG.md` | 新增 | — | Top 3 优化落地记录：schema 变更、测试、CI、验证与兼容性说明 |
| `SUMMARY_REPORT.md` | 本文件 | — | 本次全部工作的总结报告 |

### 7.1 文档之间的交叉引用

- `LEARNING_EXERCISES.md` 的 D5 指向案例 4。
- `LEARNING_EXERCISES_ANSWERS.md` 的 D5 背景指向案例 4。
- `PROJECT_WALKTHROUGH.md` 的契约漂移指向案例 5。
- `TEST_CASE_MATRIX.md` 的显示命令 bug 和 README 过期均指向案例 3。

这些编号在增加案例后做过一轮修正，避免“文档说案例 3、实际是案例 4”的错位。

---

## 8. 验证记录

### 8.1 测试执行

基线 `b24f358` 完整离线执行：

```
155 passed, 9 skipped, 13 warnings in 11.51s
```

优化后（当前工作区）完整离线执行：

```
160 passed, 9 skipped, 13 warnings in 12.00s
```

- 9 项 skip 全部是未启用 `--run-api` 的真实 Ollama 用例，不是失败。
- 测试收集数由 164 增至 169，新增 5 项契约/错误语义用例。
- 运行时出现 13 条 warning，主要来自第三方库弃用提示，不影响结果。
- DOM 测试在 `LATC_REQUIRE_BROWSER=1` 下单独复跑通过；删除刷新修复的临时副本会明确失败。

### 8.2 真实 Ollama 验证

在早前验证中，使用本机已安装的 `deepseek-r1:8b` 实际运行了 `addition` 用例：

- 3 项真实 API 断言通过；
- 耗时约 67.56 秒；
- 验证了 `trust_env=False` 能绕过本机透明代理，否则请求会被代理拦截为 `ProxyError`。

没有伪造任何真实模型结果；本轮最终回归未重新跑真实 API，文档中已注明覆盖范围。

### 8.3 学习文档中的代码验证

为避免“答案看起来对、实际跑不通”，参考解答中的关键片段在 `git archive HEAD` 导出的**临时副本**中实际运行，仓库本身未修改：

| 片段 | 运行方式 | 结果 |
|---|---|---|
| B1（4 个非法记录用例） | 临时副本 pytest | 通过 |
| B2（5 个空白字符 + 零宽空格） | 临时副本 pytest | 6 项通过 |
| B3（超时异常 + 副作用） | 临时副本 pytest | 通过 |
| B5（未 drain + terminate 失败 + 第二次 poll 已退出） | 临时副本 pytest，使用真实 `FakeProcess`/`execute_with_process` | 通过 |
| B6（collection error 结果形状） | 临时副本 pytester | 通过 |
| B7（invalid 结果 DOM 断言） | 临时副本，真实 Chrome DOM harness | 通过 |
| 刷新轮询修复 + 回归 | 临时副本，修改 `loadBootstrap` 并加 DOM 检查 | 修复后通过；未修复时失败 |

合计：B1/B2/B3/B5/B6 共 13 passed；B7 与刷新回归在真实浏览器中 1 passed。

刷新轮询回归的有效性已反向验证：在未修复的 `app.js` 上，同一 DOM 测试会报出两个失败项：

- `refresh resumes polling`；
- `refresh toast` 期望“测试未通过”，实际状态没有正确推进。

这说明回归测试确实能抓住缺陷，而不是“写了但没用”。

### 8.4 HTML 教程验证

- 文件大小 105,536 字节，1594 行。
- Chrome 与 Edge 均可通过 `file://` 打开。
- 动态渲染后的 DOM 约 107,028 字节，说明章节、矩阵、折叠内容正常生成。
- 无重复 `id`，标签闭合，内部锚点全部可解析。
- 无外部 CDN、无外部字体、无远程图片。
- 交互验证通过：主题切换、章节滚动高亮、矩阵过滤、状态实验台、学习进度 localStorage。
- JavaScript 通过 `node --check`。

### 8.5 Markdown 与 Mermaid 验证

- 五个 Markdown 文件的代码围栏均成对：84 / 46 / 44 / 20 / 0。
- 内部链接逐条检查，修正了 4 处案例编号错位。
- 文件路径、函数名、行号做了抽查，未发现指向不存在模块的引用。
- **限制**：本机没有 Mermaid CLI 或 npm 包，Mermaid 图只做了结构与语法检查，没有用真实渲染引擎渲染。这是一项已知验证缺口，报告中如实保留。

---

## 9. 关键风险清单

> 下表记录基线 `b24f358` 的风险。Top 3 相关项已修复，其余仍保留。

### P0：可能导致错误结论

| 风险 | 基线现状 | 当前状态 |
|---|---|---|
| 插件输出与 Web 校验契约漂移 | 两边各自实现，没有交叉测试 | ✅ 已修复：共享 `app/results.py`，真实 payload 过校验器 |
| collection error 提示错误 | exit 2 + total 0，UI 提示“存在失败用例” | ✅ 已修复：独立 `collection_errors` 与提示 |
| 页面刷新后不恢复轮询 | `loadBootstrap` 不调用 `pollRun()` | ✅ 已修复并加 DOM 回归 |
| 真实 API 只验证 1 个 case | 本轮只跑 `addition` | ⏳ 未变：发布前仍需跑完全部 case |

### P1：覆盖明显不足

| 风险 | 建议 |
|---|---|
| 无真实 HTTP 超时测试 | 起一个故意 sleep 的本地 server，验证 timeout 翻译 |
| 无报告生成失败测试 | monkeypatch pytest-html 写文件失败，验证 404/500 与提示 |
| `doctor.py` 无测试 | 补配置错误、模型缺失、Ollama 不可达三类 |
| 插件写文件失败无测试 | 结果路径指向只读目录，验证不会让 Web 卡死 |
| 代理绕过只测属性 | 只断言 `trust_env is False`；补带 `HTTP_PROXY` 的行为测试 |
| 前端启动未测 | 刷新恢复轮询已补；仍需补 `startRun` 失败、409 忙 |

### P2：健壮性与可维护性

| 风险 | 建议 |
|---|---|
| `test_web.py` 超过 1200 行 | 拆分为命令构造、HTTP、RunManager 三个测试文件 |
| 大量测试直接改 `manager._state` | 提供测试专用构造器，减少白盒耦合 |
| `test_frontend_declares_status_handling` 字符串 grep | 保留作烟雾测试，不替代 DOM 行为测试 |
| 输出截断无标记 | `output_status` 增加 `truncated` 或日志提示 |
| README 测试数量过期 | README 写 117 passed / 126 collected，实际 155 / 164；更新或 CI 校验 |

---

## 10. 质量评分

| 维度 | 分数 | 主要证据 |
|---|---:|---|
| 架构清晰度 | 8/10 | 分层明确、依赖单向、入口分离；扣分：`web.py` 678 行混合四类职责 |
| 解耦程度 | 7/10 | `Settings` 冻结、异常族、`FakeProcess` 注入点好；扣分：结果 schema 生产/消费两份实现 |
| 异常处理 | 7/10 | 异常族完整、`from exc`、有界回收；扣分：宽 `except Exception`、collection error 语义折叠、截断不告知 |
| 测试设计 | 8.5/10 | 164 项、假进程、pytester、真实浏览器、安全正反例；扣分：无交叉契约、无真正 E2E、DOM CI 可能 skip |
| 可维护性 | 7.5/10 | 命名一致、类型标注、原子写、日志充分；扣分：`web.py` 过大、README 漂移、显示命令 bug |
| 自动化程度 | 8/10 | GitHub Actions 3.10–3.14 矩阵、离线可跑、HTML 报告；扣分：无 lint/type check、无覆盖率门槛 |
| 工程规范 | 8/10 | conventional commits、分支与 PR 记录、中文错误信息具体；扣分：文档与代码漂移、安全边界未完全覆盖 |
| **综合** | **7.7/10** | 测试意识强于平均水平，契约治理和模块边界仍有欠账 |

---

## 11. Top 3 改进建议（已实施）

> 本节保留原始建议文本，便于对照“问题 → 方案”。三项均已落地，实际改动与验证以 [OPTIMIZATION_CHANGELOG.md](OPTIMIZATION_CHANGELOG.md) 为准。

| 建议 | 状态 | 关键落地 |
|---|---|---|
| 1. schema 单一事实源 + 契约测试 | ✅ 已实施 | 新增 `app/results.py`；collector 与 web 共用；真实 payload 过校验器 |
| 2. ERROR / collection error 语义 | ✅ 已实施 | `error` outcome、`summary.errors`、`summary.collection_errors`；Web 判定与 UI 同步 |
| 3. 刷新轮询 + CI DOM + 命令显示 | ✅ 已实施 | `loadBootstrap` 恢复轮询；CI 强制浏览器；显示 `python -m pytest` |

### 建议 1：结果 schema 单一事实源 + 交叉契约测试

**问题**：`ResultCollector` 写出的 JSON 与 `_results_validation_error` 校验的字段是两份手写实现。

**做法**：

1. 抽出共享的 schema 常量或校验函数；
2. 增加测试：用真实 collector 产出 payload，直接传给 `_results_validation_error`，断言无错误；
3. 再增加一组变异 payload，确认校验器确实会拒绝。

**收益**：防住“生产端改字段、消费端没跟上”的整类事故。

### 建议 2：明确 ERROR 与 collection error 语义

**问题**：collection error 导致 `failed=0` 但状态 failed，前端提示“存在失败用例”；pytest ERROR 也被折叠进 failed。

**做法**：

1. 结果 JSON 增加 `errors` 或 `collection_error`；
2. `RunManager` 计算状态时区分断言失败与执行错误；
3. 前端 `completionMessage` / `resultStatusHints` 按实际原因提示；
4. 补 collection error 的集成测试与 DOM 测试。

**收益**：用户能区分“模型答错”和“测试没跑起来”，减少误判。

### 建议 3：修复刷新轮询 + 把 DOM 回归纳入 CI

**问题**：`loadBootstrap` 在状态为 running 时只渲染不轮询，刷新页面后进度停住。

**做法**：

1. `loadBootstrap` 检测到 `data.run.status === "running"` 时调用 `pollRun()`；
2. 把现有 DOM harness 变成 CI 必跑项（固定浏览器或明确失败）；
3. 同时修复 `$ python pytest` 丢 `-m` 的显示问题，以及 `tests/test_web.py:618` 的错误断言。

**收益**：消除一个真实用户可见缺陷，并让前端回归真正进入自动化门禁。

> 以上三项均**已实施**并验证。工作区仍未 commit、未 push；原始任务“只给建议”的边界在本次用户明确授权后解除。

---

## 12. 建议的阅读与练习顺序

| 阶段 | 内容 | 预计时间 |
|---|---|---:|
| 第一轮：建立地图 | `PROJECT_WALKTHROUGH.md` 第 1–4 章；对照源码走 CLI 链路；做 A1–A3 | 2–3 小时 |
| 第二轮：吃透测试 | `TEST_CASE_MATRIX.md` 场景矩阵；读 5 个 `test_web.py` 用例；做 A4–A6、B1–B3 | 3–4 小时 |
| 第三轮：工程判断 | `PR_REVIEW_CASEBOOK.md` 案例 1–3；读 P0/P1/P2 风险；做 B4–B7、C1–C3 | 3 小时 |
| 第四轮：独立设计 | 案例 4–7；做 C4–C6、D1–D5；用 HTML 教程查漏补缺 | 4–6 小时 |

答案文件建议在卡住 30 分钟后打开，先看推理，再看代码。

---

## 13. 结论

本次工作完成了原任务要求的全部阶段：

- Phase 1：扫描仓库、源码、测试、配置、CI、报告和文档；
- Phase 2：反推架构、调用链、模块职责、数据流和接口契约；
- Phase 3：完成 12 场景测试审计，区分 Unit / Integration / E2E；
- Phase 4：从底层向上审查异常处理，给出真实代码级问题与建议；
- Phase 5：产出 6 份学习资产；
- Phase 6/7：验证 Markdown、HTML、链接、代码片段，并复跑测试。

**最终状态**：

- 基线分析阶段生产代码零改动；
- 用户授权后已实施 Top 3：新增 `app/results.py`，修改 collector/web/frontend/CI，并补充契约与 DOM 回归测试；
- 现有测试未删除；因 schema 语义升级，部分断言按新契约更新；
- 依赖与环境未变更；
- 未 commit、未 push、未创建 PR；
- 工作区包含生产/测试/CI 修改和 `docs/learning/` 新增文档。

**已知限制**：

- Mermaid 图未用真实渲染引擎验证；
- 真实 Ollama 本轮只实测 1 个 case；
- 本地已用 `LATC_REQUIRE_BROWSER=1` 模拟 CI，但 GitHub Actions 尚未实际运行；
- 优化后旧格式结果 JSON 会被判为 invalid，这是有意的严格校验；
- 学习文档仍以 `b24f358` 为教学基线，差异已由 `OPTIMIZATION_CHANGELOG.md` 说明。

这些限制已在对应文档中标注，没有把推测写成事实。

---

## 附录：常用验证命令

```powershell
# 完整离线测试
python -m pytest

# 只收集，确认数量
python -m pytest --collect-only -q -o addopts=

# 真实 Ollama 测试
python -m pytest --run-api --model deepseek-r1:8b

# 只跑异常处理
python -m pytest -m errors

# 环境体检
python -m app.doctor

# 启动 Web 控制台
python -m app.web
```
