# 《local-ai-test-center 独立开发能力巩固训练》

> ⚠️ 版本提示（2026-10-30）：题目基于优化前的 `b24f358`。Top 3 优化已落地，B6、C2 等涉及 collection error / ERROR 的题目描述的是优化前行为；差异见 [OPTIMIZATION_CHANGELOG.md](OPTIMIZATION_CHANGELOG.md)。

> 使用方式：先读 `PROJECT_WALKTHROUGH.md`，再按阶段做题。题目下方**不提供答案**；参考答案与思考过程在 `LEARNING_EXERCISES_ANSWERS.md`。
> 难度：★☆☆ 基础 / ★★☆ 中等 / ★★★ 进阶。
> 所有题目都对应真实代码位置。做题时请打开对应文件，不要只凭记忆。
> 建议节奏：阶段 A 用 1–2 天，阶段 B 用 2–3 天，阶段 C 用 2 天，阶段 D 用 3–5 天。每题都要留下可检查的产物（笔记、测试文件、diff 或审查意见），不要只在脑子里想。

---

## 阶段 A：代码理解

### A1. 真实 API 一次请求的完整调用链

- **考察知识点**：pytest fixture 参数化、请求构造、响应解析、异常翻译、断言分层。
- **难度**：★★☆
- **代码位置**：`tests/conftest.py:62-100`、`tests/test_api.py`、`app/client.py:69-125`、`app/validation.py:68-81`。
- **背景**：同一个提示词会被 3 个测试使用，但只发 1 次请求。
- **任务**：画一张调用链（文字或 Mermaid），从 `data/test_cases.json` 的 `addition` 开始，一直到 `test_answer_quality` 的 `assert not failures`。必须标出：
  1. `api_case` 在哪里被参数化；
  2. `api_response_cache` 的 key 是什么；
  3. `response_format` 在什么条件下为 `"json"`；
  4. 三个测试分别断言哪一层；
  5. 如果模型服务未启动，异常会在哪个 fixture 阶段抛出。
- **提交物**：一张调用链图 + 每步一句话说明。
- **验收标准**：能准确说出“1 次请求、3 个测试”的原因；能指出 `settings` 与 `api_response_cache` 的作用域差异；不把 `check_response` 和 `validate_answer` 混为同一层。

### A2. 网页一次运行的完整链路

- **考察知识点**：前后端契约、HTTP 路由、子进程、环境变量、文件交换、轮询。
- **难度**：★★☆
- **代码位置**：`web/app.js:397-433`、`app/web.py:617-640`、`app/web.py:128-191`、`app/web.py:259-285`、`app/web.py:429-498`、`app/result_plugin.py:54-77`、`web/app.js:380-395`。
- **背景**：用户点击“开始测试”后，浏览器、web 进程、pytest 子进程三方协作。
- **任务**：列出至少 10 个步骤，写成表格：步骤 / 发生在哪个进程 / 输入 / 输出 / 失败时用户看到什么。必须包含 `run_id` 从生成到写入 JSON 再到校验的完整路径。
- **提交物**：10 行以上的步骤表。
- **验收标准**：明确 `run_id` 通过环境变量 `LATC_RUN_ID` 传递；明确 web 与 pytest 之间只通过文件交换结果；能说出 202、409、400、500 分别在什么条件下返回。

### A3. 为什么这轮“看起来正常”却被判为 failed

- **考察知识点**：状态判定、防御性校验、结果可信度。
- **难度**：★★☆
- **代码位置**：`app/web.py:429-498`，重点 `481-488`；相关测试 `tests/test_web.py:690-729`。
- **背景**：下面三种情况，pytest 退出码都是 0，但 web 可能判 failed：
  1. 结果文件里 `summary.failed = 1`；
  2. 结果文件 `exit_status = 1`，实际进程退出码 0；
  3. 结果文件不存在。
- **任务**：分别写出三个场景中 `execution_status`、`result_status`、`returncode`、`results` 的值，以及 `passed` 六个条件里哪一条不满足。不要只写“因为失败”。
- **提交物**：三行表格 + 每个场景对应的现有测试 nodeid。
- **验收标准**：六个条件逐条对照；能解释“退出码 0 为什么还不够”；能指出哪个测试已经覆盖该场景。

### A4. 异常从 socket 到界面走了哪条路

- **考察知识点**：异常链、上下文管理器、pytest 阶段、结果聚合、前端状态映射。
- **难度**：★★☆
- **代码位置**：`app/client.py:69-89`、`app/errors.py`、`tests/conftest.py:86-100`、`app/result_plugin.py:34-52`、`app/web.py:287-317`、`web/app.js:56-84`。
- **背景**：Ollama 没有启动时，用户点“真实 API 测试”。
- **任务**：追踪 `requests.exceptions.ConnectionError` 的完整路径，写出：
  1. 被翻译成哪个项目异常；
  2. 发生在 pytest 的哪个阶段（setup/call/teardown）；
  3. `ResultCollector` 最终记成什么 outcome；
  4. web 的 `status` 和 `result_status` 分别是什么；
  5. 前端最终显示哪条 hint。
- **提交物**：一条编号路径 + 每步的异常类型/字段值。
- **验收标准**：不把“连接失败”说成“断言失败”；能指出 `__cause__` 在哪里保留；能说出为什么 `result_status` 不是 `missing`（结果文件仍然会写）。

### A5. 复现 `trust_env=False` 的必要性

- **考察知识点**：requests 环境代理、Session 配置、可复现实验。
- **难度**：★★☆
- **代码位置**：`app/client.py:61-67`、`tests/test_client.py:42-45`。
- **背景**：本机存在透明/系统代理时，访问 `127.0.0.1` 也可能被代理接管。本次分析实际观察到默认 session 报 `ProxyError`，关闭 `trust_env` 后返回 200。
- **任务**：
  1. 写一个最小脚本，分别在 `trust_env=True` 和 `False` 下访问 `http://127.0.0.1:11434/api/tags`；
  2. 记录两者的异常或状态码；
  3. 解释 `requests` 合并环境变量的机制（`merge_environment_settings` / `NO_PROXY`）；
  4. 说明现有测试 `test_client_disables_environment_proxy` 为什么不足。
- **提交物**：脚本 + 运行结果 + 一段解释 + 一个更强的测试设计（不用实现）。
- **验收标准**：实验可复现；能说清“属性为 False”和“真实绕过代理”不是同一件事；不修改生产代码。

### A6. 一个测试失败后又被 skip，结果应该是什么

- **考察知识点**：pytest hook、report 阶段、outcome 优先级、终端计数与自定义计数差异。
- **难度**：★★★
- **代码位置**：`app/result_plugin.py:34-52`、`tests/test_result_plugin.py:144-164`。
- **背景**：`test_later_skip_does_not_hide_call_failure` 里，call 阶段失败，teardown 阶段又 skip。pytest 终端同时显示 failed=1、skipped=1，但插件结果里只有 1 条 failed。
- **任务**：
  1. 解释 `_OUTCOME_PRIORITY` 如何阻止 skip 覆盖 failed；
  2. 说明为什么 `entry` 以 `nodeid` 为 key 而不是每次报告新增一行；
  3. 说明 `report.when == "call" or report.failed or report.skipped` 这个条件分别放行哪些报告；
  4. 指出这种“一个测试只留一行”的归一化在什么情况下会丢失信息。
- **提交物**：四点说明 + 一个你认为会丢失信息的例子。
- **验收标准**：能区分“pytest 终端计数”和“项目 summary 计数”；能指出 setup/teardown ERROR 被折叠成 failed 的事实。

---

## 阶段 B：测试理解

### B1. 给 `list_models` 补一个非法记录测试

- **考察知识点**：参数化、异常类型、消息断言、边界数据。
- **难度**：★☆☆
- **代码位置**：`app/client.py:127-139`、`tests/test_client.py:55-59`。
- **背景**：`list_models` 要求 `models` 是数组，且每项是含字符串 `name` 的对象；否则抛 `OllamaResponseError`。
- **任务**：在 `tests/test_client.py` 新增测试（可以先写在临时文件，不要直接改仓库，除非你确认要保留）：
  1. `models` 不是数组（如 `{}`）；
  2. 数组项不是对象（如 `"x"`）；
  3. 数组项缺 `name`；
  4. `name` 不是字符串。
  用 `pytest.mark.parametrize` 合并，断言异常消息。
- **提交物**：测试代码 + 运行结果。
- **验收标准**：4 种输入都被覆盖；断言具体消息而不是只断言异常类型；不修改生产代码。

### B2. 空白字符的等价类

- **考察知识点**：等价类划分、边界值、Unicode 空白、`strip()` 行为。
- **难度**：★★☆
- **代码位置**：`app/client.py:49-55`、`app/validation.py:74-75`、`tests/test_client.py:47-52`、`tests/test_response.py:27-41`。
- **背景**：当前测试覆盖 `""`、`"   "`、`" \n"`，但没有覆盖全角空格、制表符、零宽字符。
- **任务**：
  1. 设计至少 6 个输入，分成“应拒绝”和“应接受”两类；
  2. 先预测 `str.strip()` 的结果，再实际运行验证；
  3. 写出一个参数化测试；
  4. 说明零宽空格（`​`）为什么可能不被 `strip()` 去掉，以及这是否是你想要的行为。
- **提交物**：预测表 + 实际结果 + 测试代码 + 结论。
- **验收标准**：预测与实测差异有解释；不把“未抛错”直接当成正确；能区分 `client` 层和 `validation` 层的空白判断。

### B3. 写一个“异常 + 副作用”双断言测试

- **考察知识点**：`pytest.raises`、`match`、`__cause__`、`assert_not_called`、请求参数。
- **难度**：★★☆
- **代码位置**：`tests/test_errors.py`、`app/client.py:69-89`。
- **背景**：只断言异常类型，无法证明“没有发出请求”或“异常链完整”。
- **任务**：写一个测试：当 `Session.request` 抛 `Timeout` 时：
  1. 抛出 `OllamaTimeoutError`；
  2. 消息包含超时秒数；
  3. `__cause__` 是原始异常；
  4. `session.request` 只被调用一次；
  5. 调用参数里的 `timeout` 等于 `settings.timeout_seconds`。
- **提交物**：测试代码 + 运行输出。
- **验收标准**：5 条都断言；使用 `Mock(spec=requests.Session)`；不依赖真实网络。

### B4. 把 `api_response_cache` 改成 function 作用域会怎样

- **考察知识点**：fixture 作用域、缓存、测试数量与请求数量的关系。
- **难度**：★★☆
- **代码位置**：`tests/conftest.py:81-100`、`tests/test_api.py`。
- **背景**：当前每个 case 只请求一次模型，3 个测试共享。
- **任务**：
  1. 解释 `module` 作用域和 `function` 作用域的区别；
  2. 如果改成 `function`，同一 case 的 3 个测试会发几次请求？总请求数从多少变成多少？
  3. 这是“测试隔离更好”还是“成本更高”？给出你的取舍；
  4. 设计一个既能隔离又能缓存的方案（提示：可以保留 module cache，但增加一个显式“清空缓存”的 fixture）。
- **提交物**：计算过程 + 取舍说明 + 方案伪代码。
- **验收标准**：数量计算正确；能说明缓存 key 只用 `case_id` 的风险（如果未来同一 case 在不同模型下运行）；不把“更多请求”简单等同于“更正确”。

### B5. 覆盖“stdout 读取失败 + terminate 失败 + 进程恰好已退出”

- **考察知识点**：手写 Fake、脚本化行为、分支覆盖、断言调用次数。
- **难度**：★★★
- **代码位置**：`tests/test_web.py:128-185`（FakeProcess）、`app/web.py:334-427`（reap/terminate/recheck）、`tests/test_web.py:1063-1128`（相邻路径测试）。
- **背景**：当 stdout 读取失败时，`_reap_process` 会先 `poll()`；如果此时进程还活着，就 `terminate()`。如果 `terminate()` 抛 `OSError`，`_recheck_after_failed_terminate()` 会再 `poll()` 一次，因为进程可能在两次调用之间自己退出了。
  - 现有测试覆盖了“drained + terminate 失败 + 已退出”（`test_execute_recovers_when_terminate_fails_but_process_exited`）；
  - 也覆盖了“未 drain + terminate 失败 + 仍然活着 → kill”（`test_execute_kills_when_terminate_fails_and_still_running`）；
  - **没有覆盖**“未 drain + terminate 失败 + 第二次 poll 时已退出”。
- **任务**：
  1. 继承或仿照 `FakeProcess`，让 `poll()` 第一次返回 `None`、第二次返回 `0`；
  2. 让 stdout 在读取时失败，触发“未完全 drain”路径；
  3. 断言 `terminated=True`、`killed=False`、最终 `returncode=0`、`execution_status=completed`、`status=passed`；
  4. 断言 `process.wait_calls == []`，并解释为什么这条路径不需要 `wait()`。
- **提交物**：测试代码 + 运行结果 + 第 4 点解释。
- **验收标准**：`poll()` 的调用次数与顺序正确；断言了 `process.wait_calls`；能说清 `_recheck_after_failed_terminate` 的存在理由；不修改生产代码。

### B6. 用 `pytester` 证明 collection error 的结果形状

- **考察知识点**：pytester、pytest 退出码、collection error、结果文件契约。
- **难度**：★★★
- **代码位置**：`tests/test_result_plugin.py:16-28`、`app/result_plugin.py:54-77`。
- **背景**：本次手工验证：测试文件有语法错误时，pytest 退出码 2，插件写出 `total=0, failed=0, tests=[]`，`run_id` 正常。当前仓库**没有**这个自动化测试。
- **任务**：
  1. 用 `pytester.makepyfile` 写一个语法错误的文件；
  2. 运行插件并读取 JSON；
  3. 断言 `exit_status == 2`、`summary.total == 0`、`tests == []`；
  4. 再把这个 payload 传给 `app.web._results_validation_error`，记录返回值；
  5. 解释这个返回值对 UI 意味着什么（结合 `executionHint`）。
- **提交物**：测试代码 + 运行结果 + 第 5 点分析。
- **验收标准**：不修改生产代码；能指出“schema 合法”不等于“运行成功”；能说明 UI 当前提示为什么可能误导。

### B7. 给 DOM harness 增加一个“无效结果”场景

- **考察知识点**：真实 DOM 测试、fetch 替身、状态分支、序列化断言。
- **难度**：★★★
- **代码位置**：`tests/frontend/dom_check.js`、`tests/test_frontend_dom.py`。
- **背景**：当前 DOM 测试覆盖 passed/partial/start_failed/reap_failed/stale，但没有覆盖 `result_status="invalid"`。
- **任务**：
  1. 在 `dom_check.js` 增加一个 fixture：`status="failed"`、`result_status="invalid"`、`results=null`；
  2. 断言 `#execution-hint` 包含“格式无效或内容相互矛盾”；
  3. 断言结果表为空、空状态标题为“结构化结果不可用”；
  4. 断言 toast 以“测试未通过”开头且包含该 hint；
  5. 运行 `python -m pytest tests/test_frontend_dom.py`。
- **提交物**：diff + 运行输出。
- **验收标准**：至少新增 4 个 `check()`；测试在本机浏览器下通过；没有引入新的外部依赖；如果本机没有 Chrome/Edge，说明 skip 原因而不是伪造通过。

---

## 阶段 C：工程判断

### C1. 插件和 web 各自实现同一份结果契约，怎么防漂移

- **考察知识点**：契约设计、模块解耦、回归测试、变更影响分析。
- **难度**：★★★
- **代码位置**：`app/result_plugin.py:54-77`、`app/web.py:44-119`、`tests/test_result_plugin.py`、`tests/test_web.py:737-787`。
- **背景**：`ResultCollector` 决定写什么字段，`_results_validation_error` 决定接受什么字段。两边没有共享常量，也没有交叉测试。当前手工验证一致，但未来改一边就会全站误红/误绿。
- **任务**：给出至少 3 种方案并比较：
  1. 抽共享的 schema 模块（常量 + 校验函数）；
  2. 只加一条交叉契约测试；
  3. 用 JSON Schema / pydantic（评估新增依赖是否值得）；
  4. 让 web 直接 import 插件里的常量。
  从“改动成本、运行成本、依赖、失败可读性、向后兼容”五个维度打分，给出推荐。
- **提交物**：方案对比表 + 推荐 + 一个最小可行改动（可以只写测试）。
- **验收标准**：不为了“优雅”引入不必要的依赖；能说清“共享常量”与“共享校验函数”的差别；推荐方案必须能发现字段改名。

### C2. 把 ERROR 和 FAILED 分开，改动面有多大

- **考察知识点**：状态语义、向后兼容、测试影响分析、UI 契约。
- **难度**：★★★
- **代码位置**：`app/result_plugin.py:34-52`、`app/web.py:44-45/97-118`、`web/app.js:243-258`、`tests/test_result_plugin.py:59-141`、`tests/test_web.py:737-787`、`tests/frontend/dom_check.js`。
- **背景**：当前 setup/teardown 错误被折叠成 failed，UI 无法区分“断言失败”和“夹具坏了”。
- **任务**：
  1. 列出把 outcome 扩展为 `passed/failed/error/skipped` 需要改的所有文件与函数；
  2. 列出会因此失败的现有测试；
  3. 设计向后兼容策略（例如新增 `errors` 计数，不改 outcome 枚举）；
  4. 画出新的 `total = passed + failed + error + skipped` 不变量；
  5. 给出迁移顺序（先数据、先 UI、还是先校验）。
- **提交物**：影响清单 + 兼容策略 + 迁移顺序 + 风险。
- **验收标准**：不遗漏 `_results_validation_error`、DOM fixture、手工 payload 测试；能指出哪条现有测试的“unknown-outcome: error”会变成合法值；不破坏旧结果文件的可读性（或明确说明不兼容）。

### C3. 审查 `_collect_stdout` 里的 `except Exception`

- **考察知识点**：异常处理边界、线程安全、日志、可观测性。
- **难度**：★★☆
- **代码位置**：`app/web.py:319-332`。
- **背景**：注释写着“must never crash the worker”，代码捕获 `Exception` 并标记 partial。
- **任务**：
  1. 判断这个宽泛捕获是否合理，给出理由；
  2. 列出它可能掩盖的真实故障；
  3. 提出改进：是否需要记录异常类型、堆栈、当前已读取行数；
  4. 说明为什么不应该捕获 `BaseException`；
  5. 设计一个测试证明“捕获后仍会 terminate 子进程”。
- **提交物**：审查意见（问题/风险/建议/测试）。
- **验收标准**：不把“宽泛捕获”一概判为坏；能区分工作线程边界和业务逻辑边界；建议具体到代码行。

### C4. 页面刷新后为什么不再更新

- **考察知识点**：前端状态机、轮询、初始化路径、缺陷复现。
- **难度**：★★☆
- **代码位置**：`web/app.js:363-378`（`loadBootstrap`）、`web/app.js:380-395`（`pollRun`）、`web/app.js:397-433`（`startRun`）。
- **背景**：运行中刷新页面，服务端仍在跑，但页面停在刷新那一刻的状态。
- **任务**：
  1. 指出具体缺失的调用；
  2. 给出最小修复；
  3. 说明为什么不能简单地在 `renderRun` 里无条件启动轮询（会有什么重复定时器风险）；
  4. 设计一个 DOM 测试：fetch 第一次返回 `running`，第二次返回 `passed`，断言最终状态和 toast；
  5. 评估修复对 `startRun` 路径的影响。
- **提交物**：缺陷分析 + diff + 测试设计。
- **验收标准**：修复后刷新能恢复；不产生双重轮询；测试不依赖真实后端；能解释 `clearTimeout(state.pollTimer)` 的作用。

### C5. 本地控制台的安全审查

- **考察知识点**：Host/Origin 校验、CSRF、DNS rebinding、CSP、路径穿越。
- **难度**：★★★
- **代码位置**：`app/web.py:30-41`、`540-583`、`585-640`；`tests/test_web.py:277-312`、`430-478`。
- **背景**：控制台只监听本机，但仍可能被恶意网页通过浏览器发起请求。
- **任务**：
  1. 列出当前已防住的攻击（至少 4 种）及对应测试；
  2. 列出残余风险（至少 3 种），例如 IPv6 `[::1]` 被拒、Host 无端口、Origin 缺失、GET 请求无 Origin、报告 CSP 允许 inline script；
  3. 对每个残余风险给出“真实可利用性”判断，不要为了凑数夸大；
  4. 设计 3 个安全回归测试。
- **提交物**：防护清单 + 残余风险表 + 测试设计。
- **验收标准**：区分“已防住”和“没有防但风险低”；能解释为什么 `X-Frame-Options: DENY` 和 CSP 同时存在；不提出需要外网服务的方案。

### C6. 这条断言是在保护行为，还是固化 bug

- **考察知识点**：断言设计、回归测试、显示与行为分离、重构安全。
- **难度**：★★☆
- **代码位置**：`app/web.py:455`、`tests/test_web.py:593-621`。
- **背景**：实际执行的命令是 `python -m pytest`，但日志显示 `$ python pytest --verbose`；测试断言了这个错误显示。
- **任务**：
  1. 判断这是生产 bug 还是测试 bug，还是两者都有；
  2. 说明修复显示后，哪条断言会失败；
  3. 设计一个既能保护“日志包含可读命令”、又不会固化实现细节的断言；
  4. 考虑 Windows 路径/引号，给出跨平台的命令显示方案（例如 `shlex.join` 的局限）。
- **提交物**：判断 + 失败断言定位 + 新断言 + 跨平台考虑。
- **验收标准**：不把“测试通过”当成“行为正确”；能区分“契约断言”和“快照断言”；修复方案不引入 shell 执行。

---

## 阶段 D：独立设计

### D1. 设计一个新的提示词场景与规则

- **考察知识点**：测试数据设计、规则选择、真实模型不确定性、边界值。
- **难度**：★★☆
- **代码位置**：`data/test_cases.json`、`app/validation.py`、`tests/test_config.py`、`tests/test_validation.py`、`tests/test_api.py`。
- **背景**：现有 3 个 case 覆盖数字、中文关键词、JSON。缺少“格式类”场景。
- **任务**：设计一个新 case（例如要求模型输出 ISO 日期 `YYYY-MM-DD`）：
  1. 写出 JSON 条目；
  2. 选择规则类型并说明理由；
  3. 列出至少 5 个等价类/边界（合法日期、非法月份、带时间、中文日期、空白）；
  4. 写出规则层单元测试；
  5. 写出真实 API 测试的预期与不稳定性说明；
  6. 说明这个 case 会不会让离线套件变慢/变脆。
- **提交物**：JSON + 规则说明 + 单测 + 真实测试设计 + 风险评估。
- **验收标准**：规则是确定性的；不依赖自由文本逐字匹配；能说明正则本身的边界（例如 `\d{4}-\d{2}-\d{2}` 不校验真实日期）；不修改现有 case。

### D2. 设计一个端到端运行测试模块

- **考察知识点**：E2E 测试、真实子进程、端口、超时、清理、CI 策略。
- **难度**：★★★
- **代码位置**：`app/web.py`、`tests/test_web.py`、`tests/test_frontend_dom.py`、`.github/workflows/tests.yml`。
- **背景**：当前没有“启动 web → POST /api/run → 轮询 → 读取结果”的自动化 E2E。
- **任务**：设计 `tests/test_web_e2e.py`：
  1. 如何启动 `ConsoleServer`（端口 0）；
  2. 如何避免真的调用 Ollama（选择 `offline` suite）；
  3. 如何等待终态（轮询 `/api/status`，总超时上限）；
  4. 如何断言 `status`、`result_status`、`results.summary`；
  5. 如何处理失败清理（shutdown、server_close、线程 join、子进程）；
  6. 是否标记为 `slow`/`e2e`，CI 是否运行；
  7. 如何避免与 `reports/web-results.json` 的并发冲突（并行测试/本地运行）。
- **提交物**：测试设计文档 + 关键代码骨架（可以不全部实现）。
- **验收标准**：不会永久卡住；失败时能看到 pytest 输出；不依赖真实模型；端口不会冲突；CI 策略明确（运行或跳过都要有理由）。

### D3. 设计 HTML 报告生成失败的处理方案

- **考察知识点**：失败模式分析、错误传播、用户提示、测试设计。
- **难度**：★★★
- **代码位置**：`app/web.py:26`、`597-604`、`612-615`；`build_pytest_command` 的 `--html` 参数；`tests/test_web.py:289-312`。
- **背景**：当前只处理“报告文件不存在 → 404”。如果 pytest-html 因权限/磁盘/插件缺失没有生成报告，用户只能看到 404，无法区分“还没跑”和“生成失败”。
- **任务**：
  1. 列出报告生成失败的至少 4 种原因；
  2. 设计数据模型：如何在 run 快照里表达 `report_status`（例如 `missing/ready/failed`）；
  3. 设计前端提示与重试入口；
  4. 设计后端检测方式（运行前删除旧报告？检查 mtime？检查 pytest 输出？）；
  5. 写出至少 3 个测试（含一个真实子进程或 monkeypatch）。
- **提交物**：失败模式表 + 状态设计 + 测试清单。
- **验收标准**：能区分“未生成”和“生成失败”；不通过猜测文件 mtime 来伪造成功；方案不会把旧报告误当新报告；测试可离线运行。

### D4. 设计结果契约 v2 的迁移方案

- **考察知识点**：契约版本化、向后兼容、迁移、测试矩阵。
- **难度**：★★★
- **代码位置**：`app/result_plugin.py`、`app/web.py:44-119`、`web/app.js:243-299`、`tests/test_result_plugin.py`、`tests/test_web.py`、`tests/frontend/dom_check.js`。
- **背景**：结合 C1 和 C2，你决定给结果增加 `schema_version`、`errors`、`collection_errors`。
- **任务**：
  1. 写出 v2 完整 schema；
  2. 设计 v1 读取兼容策略（web 同时接受 v1/v2，还是拒绝 v1？）；
  3. 列出所有需要修改的文件和测试；
  4. 设计迁移顺序和回滚方案；
  5. 给出一个“旧结果文件 + 新 web”的行为表；
  6. 说明如何防止 v1/v2 混用导致误判。
- **提交物**：schema + 兼容矩阵 + 改动清单 + 迁移计划。
- **验收标准**：不破坏当前 164 项测试（或明确列出需要同步修改的测试）；能说清“拒绝旧版本”与“兼容旧版本”的取舍；不把版本号当成装饰。

### D5. 写一份 PR 审查意见

- **考察知识点**：PR 审查、风险分级、可执行反馈、批准/拒绝判断。
- **难度**：★★★
- **代码位置**：阅读 `PR_REVIEW_CASEBOOK.md` 的案例 4（模拟 Diff：删除 `summary.failed == 0` 条件）。
- **背景**：一个 PR 为了让“退出码 0 但结果里有 failed”的旧结果也能显示通过，删除了一个判定条件，并修改了对应测试。CI 全绿。
- **任务**：以审查者身份写一份评论，必须包含：
  1. 一句话结论（Approve / Request changes）；
  2. 至少 3 个具体问题，标注严重级别（blocker/major/minor）；
  3. 每个问题对应的代码行或测试；
  4. 一个最小复现场景；
  5. 一个可执行的修复建议；
  6. 你认为作者可能忽略的测试。
- **提交物**：Markdown 格式的 PR review。
- **验收标准**：不空泛说“建议加强测试”；能指出“假阳性通过”的具体路径；能区分“改测试以适配错误行为”和“改代码以修复错误行为”；结论与理由一致。

---

## 完成标准

做完四个阶段后，你应该能够：

- 不打开代码，画出网页一次运行的完整链路；
- 看到 `status=failed`，能按 `execution_status → result_status → output_status → returncode` 的顺序定位；
- 给任意一个新规则写出单元测试、真实测试设计和边界表；
- 审查一个 PR 时，能判断它是在修复行为，还是在修改断言掩盖问题；
- 解释为什么 Mock 测试全绿不等于真实模型可用。

如果其中任何一条做不到，回到对应阶段的题目重做，而不是继续加新功能。
