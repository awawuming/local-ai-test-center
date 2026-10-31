# PR 审查案例集

> ⚠️ 版本提示（2026-10-30）：案例基于优化前的 `b24f358`。Top 3 优化已落地，案例 2、3、5 的部分问题已被修复；差异见 [OPTIMIZATION_CHANGELOG.md](OPTIMIZATION_CHANGELOG.md)。

> 目的：用这个仓库里真实发生过的提交，加上少量**明确标注为模拟**的 Diff，练习“先找故障场景，再决定批准或拒绝”。
>
> 约定：
> - **【真实提交】**：Diff 来自 `git show`，可以复现。
> - **【模拟 Diff】**：为了训练审查判断而构造，不对应任何真实提交；文中会再次标注。
> - 每个案例都包含：背景、Diff、CI、风险、审查问题、结论。结论不是“代码风格打分”，而是“这个改动能不能合并”。

当前仓库基线：`b24f358`（分支 `fix/false-positive-run-status`）。审查历史提交时，以该提交的父提交为基线。

---

## 案例 1【真实提交】为结构化用例请求 JSON 模式

**提交**：`1a05251 fix: request JSON mode for structured API cases`  
**变更规模**：3 个文件，+17 / -2  
**相关文件**：`app/client.py`、`tests/conftest.py`、`tests/test_client.py`

### 背景

`json_format` 用例要求模型输出一个 JSON 对象，规则是 `json_object`。此前提示词虽然要求“只输出 JSON”，但模型仍可能输出 Markdown 代码围栏（```json ... ```），导致 `json.loads` 失败，质量检查误报。Ollama 的 `/api/chat` 支持 `format: "json"`，可以在解码层约束输出。

### Diff（节选，真实）

```diff
-    def send_prompt(self, prompt: str) -> requests.Response:
+    def send_prompt(
+        self, prompt: str, *, response_format: str | None = None
+    ) -> requests.Response:
         """Send one non-streaming chat request and return its raw response."""
 
         if not isinstance(prompt, str) or not prompt.strip():
@@
         payload = {
             "model": self.settings.model,
             "messages": [{"role": "user", "content": prompt}],
             "stream": False,
         }
+        if response_format is not None:
+            payload["format"] = response_format
```

```diff
     if api_case.case_id not in api_response_cache:
+        response_format = (
+            "json"
+            if any(rule["type"] == "json_object" for rule in api_case.rules)
+            else None
+        )
         with OllamaClient(settings) as client:
-            api_response_cache[api_case.case_id] = client.send_prompt(api_case.prompt)
+            api_response_cache[api_case.case_id] = client.send_prompt(
+                api_case.prompt, response_format=response_format
+            )
```

```diff
+    client.send_prompt("只输出 JSON", response_format="json")
+    call = session.request.call_args
+    assert call.kwargs["json"]["format"] == "json"
```

### CI

工作流 `.github/workflows/tests.yml` 在 Python 3.10–3.14 上运行 `python -m pytest`，**不启用真实 API**。新增断言用的是 `Mock(spec=requests.Session)`，所以 CI 会验证“payload 里有 format”，但不会验证 Ollama 是否真的按 JSON 解码。

我没有在这个历史提交上单独重跑 CI；当前 HEAD 的 164 项离线套件是通过的，但不能把当前结果冒充成该提交的 CI 结果。

### 风险与审查意见

1. **正确的方向**：把“格式约束”下沉到模型请求，比在断言里剥 Markdown 围栏更可靠。后者会掩盖模型不遵守指令的问题。
2. **测试只覆盖了“传了 json”**：没有覆盖 `response_format=None` 时 payload 不含 `format`。现有第一个测试断言了完整 payload，间接覆盖；但如果未来重构，建议显式参数化。
3. **`response_format` 是裸字符串**：类型是 `str | None`，调用方可以传 `"yaml"`，Ollama 会返回 400。当前唯一调用方是 `tests/conftest.py`，风险低；更好的类型是 `Literal["json"] | None` 或运行时校验。
4. **conftest 的 `any(rule["type"]...)` 依赖规则形状**：`load_test_cases` 已经校验规则是 dict 且含 `type`，所以当前安全；但如果有人绕过 loader 直接构造 `PromptCase`，这里会 `KeyError`。
5. **真实 API 未被 CI 覆盖**：这个修复的核心行为只有真实模型才能证明。PR 描述应附一次手工验证记录（模型名、用例、结果），而不是只说“should work”。

### 审查问题

- 如果模型仍然输出 Markdown 围栏，`format: "json"` 能保证什么、不能保证什么？
- 为什么不在 `extract_answer` 里剥围栏，而是改请求参数？
- 新增测试是否证明了“没有 format 时不会误加字段”？
- 这个改动对非 `json_object` 用例有没有副作用？

### 结论

**Approve（附非阻塞建议）**。修复方向正确，风险可控。建议后续把 `response_format` 收窄为 `Literal["json"]`，并补一条 `None` 分支的显式测试；真实 API 行为需要手工验证记录，不能由 CI 代替。

---

## 案例 2【真实提交】Web 请求校验与结果解析加固

**提交**：`2e099aa fix(web): harden request validation and result parsing`  
**变更规模**：4 个文件，+702 / -24（其中 `tests/test_web.py` +583）  
**相关文件**：`app/web.py`、`tests/test_web.py`、`README.md`、`README.en.md`

### 背景

此前的 Web 控制台存在几类问题：

- `suite` 直接做 `in SUITES`，传入 list/dict 会抛 `TypeError`，返回 500 而不是 400；
- 没有 Host/Origin 校验，任意网页都能向本地控制台发 POST；
- 未读取的请求体在 Windows 上可能导致连接重置；
- 结果文件只做了 `isinstance(dict)` 和 duration 检查，UI 可能拿到无法渲染的结构；
- 报告页缺少 CSP / 防嵌入头。

### Diff（节选，真实）

```diff
+LOCAL_HOSTS = {"127.0.0.1", "localhost"}
+REPORT_CSP = (
+    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
+    "img-src data:; font-src data:; connect-src 'none'; form-action 'none'; "
+    "base-uri 'none'"
+)
```

```diff
-    if suite not in SUITES:
+    if not isinstance(suite, str) or suite not in SUITES:
         raise ValueError(f"未知测试范围：{suite}")
```

```diff
+    def _request_is_local(self) -> bool:
+        try:
+            parsed = urlsplit(f"//{self.headers.get('Host', '')}")
+            port = parsed.port
+        except ValueError:
+            return False
+        if parsed.hostname not in LOCAL_HOSTS:
+            return False
+        return port in (None, self.server.server_address[1])
+
+    def _origin_is_allowed(self) -> bool:
+        origin = self.headers.get("Origin")
+        if origin is None:
+            return True
+        try:
+            parsed = urlsplit(origin)
+        except ValueError:
+            return False
+        host = self.headers.get("Host", "")
+        return parsed.scheme == "http" and parsed.netloc.lower() == host.lower()
```

```diff
+def _results_are_renderable(payload: object) -> bool:
+    """Reject result shapes the web UI cannot render without raising."""
+
+    if not isinstance(payload, dict):
+        return False
+    if not isinstance(payload.get("summary"), dict):
+        return False
+    tests = payload.get("tests")
+    if not isinstance(tests, list):
+        return False
+    for test in tests:
+        if not isinstance(test, dict):
+            return False
+        duration = test.get("duration")
+        if isinstance(duration, bool) or not isinstance(duration, (int, float)):
+            return False
+    return True
```

### CI

该提交新增了大量离线测试：非字符串 suite、非对象 JSON、Host/Origin、请求体、结果畸形、CSP 头等。按工作流应在 5 个 Python 版本上通过；我没有在历史提交上重跑，不能声称实际 CI 记录。

### 风险与审查意见

**Blocker 1：结果无效时仍然标记 passed。**

该提交的 `_execute` 仍是：

```python
self._state["status"] = "passed" if returncode == 0 else "failed"
```

`_load_results` 发现结果不可渲染时只是把 `results` 设为 `None` 并写日志，退出码仍然是 0，于是状态是 passed。用户会看到绿色“运行成功”，但结果表为空。测试 `test_execute_rejects_results_the_ui_cannot_render` 甚至断言了 `state["status"] == "passed"`，等于把假阳性固化成了契约。

**Blocker 2：`_results_are_renderable` 校验太浅。**

以下 payload 会通过：

```python
{"run_id": "run-1", "summary": {}, "tests": []}
```

`summary` 是 dict，`tests` 是 list，没有逐项 duration 需要检查。随后前端 `renderStats(run.results.summary, ...)` 会读到 `undefined`，显示 `NaN`/空值。更严重的是：

```python
{"run_id": "run-1", "summary": {"total": 999}, "tests": []}
```

也能通过。提交信息说“verify result payloads”，但实际只验证了“能不能不抛异常地渲染”，没有验证计数一致性。

**Major 3：Origin 缺失时放行。**

非浏览器客户端可以不带 Origin 发 POST。对本地工具这是合理取舍，但应该在文档和测试里明确写出来，而不是隐式允许。至少要有一条测试记录这个决定。

**Minor 4：IPv6 与 Host 端口。**

`LOCAL_HOSTS` 不含 `::1`，`http://[::1]:8765` 会被拒绝；Host 不带端口会被接受。前者是可用性问题，后者风险低，但都值得测试固定行为。

**Minor 5：`_discard_body` 只在 1–16384 字节内读取。**

超大请求体不读取，可能仍导致连接重置。由于请求已经要返回 400，影响有限；可以显式关闭连接（`self.close_connection = True`）而不是留下未读数据。

### 审查问题

- 结果文件不可用时，为什么退出码 0 还能判定 passed？
- `summary: {}` 通过校验后，前端具体会渲染出什么？
- 没有 Origin 的 POST 是“允许的本机客户端”还是“漏掉的 CSRF 面”？文档在哪里说明？
- Host/Origin 校验的测试是否覆盖了错误端口、https Origin、IPv6？
- CSP 允许 `script-src 'unsafe-inline'` 的原因是什么？pytest-html 的报告内容是否可能被测试名/消息注入？

### 结论

**Request changes**。安全加固和输入校验本身是高质量改动，但“结果不可用仍判 passed”是用户可见的假阳性，`_results_are_renderable` 也没有兑现提交信息里的“验证结果”。这两个问题在后续 `b24f358` 中被修复（六条件判定 + 完整 schema 校验），说明它们不是理论风险。

---

## 案例 3【真实提交】运行生命周期与状态可观测性加固

**提交**：`b24f358 fix(web): harden run lifecycle and status observability`（当前 HEAD）  
**变更规模**：7 个文件，+1536 / -189  
**相关文件**：`app/web.py`、`web/app.js`、`web/index.html`、`web/styles.css`、`tests/test_web.py`、`tests/test_frontend_dom.py`、`tests/frontend/dom_check.js`

### 背景

这是对案例 2 的补课：把“进程是否结束、结果是否有效、输出是否完整”拆成独立状态，并让 UI 能区分启动失败、回收失败、结果缺失/损坏/过期、日志采集不完整。核心是通过条件从“退出码 0”升级为六个证据同时成立。

### Diff（节选，真实）

```diff
+_RESULT_OUTCOMES = frozenset({"passed", "failed", "skipped"})
+_SUMMARY_COUNTS = ("total", "passed", "failed", "skipped")
+_REAP_TIMEOUT = 10.0
```

```diff
+def _results_validation_error(payload: object) -> str | None:
+    ...
+    if summary["total"] != summary["passed"] + summary["failed"] + summary["skipped"]:
+        return "summary.total 与通过、失败、跳过计数之和不一致"
+    if len(tests) != summary["total"]:
+        return "tests 数量与 summary.total 不一致"
+    ...
+    for field in _SUMMARY_COUNTS[1:]:
+        if counts[field] != summary[field]:
+            return f"summary.{field} 与 tests 逐项统计不一致"
+    return None
```

```diff
+    def _collect_stdout(self, process: subprocess.Popen) -> str:
+        try:
+            for line in process.stdout:
+                self._append_output(line)
+        except Exception as exc:  # noqa: BLE001 - must never crash the worker
+            self._append_output(f"\n读取测试输出时发生异常：{exc}\n")
+            return "partial"
+        return "complete"
```

```diff
+            passed = (
+                execution_status == "completed"
+                and returncode == 0
+                and result_status == "valid"
+                and results is not None
+                and results["summary"]["failed"] == 0
+                and results["exit_status"] == returncode
+            )
```

```diff
-                self._send_bytes(200, body, "text/html; charset=utf-8")
+                self._send_bytes(
+                    200,
+                    body,
+                    "text/html; charset=utf-8",
+                    {"Content-Security-Policy": REPORT_CSP},
+                )
```

### CI

当前 HEAD 实际运行结果：

```text
python -m pytest -q
164 collected, 155 passed, 9 skipped
```

9 个 skipped 是未启用 `--run-api` 的真实 API 测试。`test_frontend_dom.py` 依赖本机 Chrome/Edge；本机通过，但 GitHub Actions 的 ubuntu runner 不一定有浏览器，可能 skip。这意味着生命周期前端的回归在 CI 上**可能没有被执行**。

### 风险与审查意见

1. **六条件判定是正确的方向**。它把“进程退出码”和“业务结果”分开，避免了案例 2 的假阳性。测试也覆盖了 failed summary、exit_status 不一致、结果缺失/损坏/过期、启动失败、回收失败。
2. **显示命令仍然错误**：

   ```python
   self._append_output(f"$ python {' '.join(command[2:])}\n\n")
   ```

   `command` 是 `[sys.executable, "-m", "pytest", ...]`，`command[2:]` 显示成 `pytest ...`，于是日志是 `$ python pytest ...`，实际执行的是 `python -m pytest ...`。更糟的是测试断言了错误字符串：

   ```python
   assert "$ python pytest --verbose" in state["output"]
   ```

   这条断言把 bug 固化成契约。它不是本次提交引入的逻辑错误（旧代码也有），但本次重写了该段并在测试中确认了它，应该在合并前修掉。
3. **`RunManager.start` 的 `thread.start()` 没有异常处理**。如果线程启动失败（资源耗尽等），状态会停在 running，直到进程重启。建议：

   ```python
   try:
       thread.start()
   except RuntimeError:
       with self._lock:
           self._state["status"] = "failed"
           self._state["execution_status"] = "start_failed"
       raise
   ```

   或至少记录并复位状态。
4. **README 计数再次过期**。本次把收集数从 126 提升到 164，但 README 仍写“126 collected / 117 passed”。文档漂移不是功能 blocker，但会误导下一位读者。
5. **`_collect_stdout` 的宽泛捕获是合理的**，理由见 `LEARNING_EXERCISES_ANSWERS.md` C3；但只记录 `str(exc)`，没有异常类型和堆栈，排障信息不足。
6. **`_reap_process` 的 `wait()` 抛 `OSError` 时直接返回 None，没有再尝试 terminate/kill**。这可能导致子进程残留；虽然罕见，但与“有界回收”的目标不完全一致。
7. **前端 DOM harness 是真实浏览器渲染**，不是 mock DOM；这比纯字符串断言强很多。但 CI 可能跳过，需要在 workflow 里安装浏览器或至少在 README 标明该测试的 CI 状态。

### 审查问题

- 六条件中删掉任意一条，分别会漏掉什么故障？请用现有测试证明。
- 日志显示的命令与实际执行的命令不一致，是否会影响故障排查或审计？
- `thread.start()` 失败时，`/api/status` 会返回什么？前端会怎样？
- `wait()` 抛 `OSError` 后直接放弃，子进程可能还在运行；这算“回收失败”还是“未知”？
- DOM 测试在 CI 上实际执行了吗？如果没有，哪些回归只在开发者本机生效？

### 结论

**Approve with follow-ups**。核心修复质量高，测试覆盖明显增强；但显示命令及其断言应在合并前修正（否则日志长期误导），`thread.start()` 失败路径应补状态复位，README 计数应同步。DOM 测试的 CI 覆盖需要明确，否则“155 passed”里可能不含前端回归。

---

## 案例 4【模拟 Diff】删除 `summary.failed == 0` 条件

> **本案例的 Diff 是模拟的，不对应任何真实提交。** 目的是练习识别“让测试变绿但破坏契约”的改动。

### 背景

作者认为：“pytest 退出码为 0 就代表没有失败；`summary.failed` 是重复判断，而且有时结果文件是旧的，应该以退出码为准。”于是删除六条件中的一条，并同步修改测试。

### Diff（模拟）

```diff
--- a/app/web.py
+++ b/app/web.py
@@
             passed = (
                 execution_status == "completed"
                 and returncode == 0
                 and result_status == "valid"
                 and results is not None
-                and results["summary"]["failed"] == 0
                 and results["exit_status"] == returncode
             )
```

```diff
--- a/tests/test_web.py
+++ b/tests/test_web.py
@@
 def test_execute_rejects_failed_summary_even_with_zero_exit(monkeypatch, tmp_path):
@@
-    assert state["status"] == "failed"
+    assert state["status"] == "passed"
```

### CI

如果只改生产代码、不改测试，`test_execute_rejects_failed_summary_even_with_zero_exit` 会失败，CI 变红。  
如果按 Diff 同步改测试，CI 会变绿——但绿色只证明“代码和测试一致”，不证明“行为正确”。

### 风险

- 结果文件由旧版本、人工写入或收集器 bug 产生时，可能出现 `exit_status == 0` 但 `summary.failed > 0`；
- 进程退出码可以被包装脚本、信号处理、`os._exit(0)` 伪造；
- 用户看到绿色状态，但结果表里有失败用例，直接破坏“状态可信”这一产品前提；
- 删除的是唯一的反向防线，测试从“保护契约”退化为“复述实现”。

### 审查问题

- 这个条件保护的故障场景是什么？请构造一个最小 payload。
- 为什么退出码不能单独作为业务成功的证据？
- 修改测试期望值的理由是什么？有没有新增测试证明“failed 明细存在时绝不 passed”？
- 如果确实需要兼容特殊情况，是否应该加显式开关并默认关闭，而不是删除条件？

### 结论

**Reject**。这是 blocker 级别的假阳性风险，且通过修改测试来掩盖。必须恢复条件、恢复原测试，并补一条端到端回归（真实 pytest 子进程包含失败用例 → web 状态不是 passed）。

---

## 案例 5【模拟 Diff】只改消费者，不支持 ERROR 语义

> **本案例的 Diff 是模拟的，不对应任何真实提交。**

### 背景

作者提出：“setup/teardown 错误不应该叫 failed，应该叫 error。” PR 修改了 web 的结果 schema 和前端 badge，但没有改 `ResultCollector` 的产出逻辑。

### Diff（模拟）

```diff
--- a/app/web.py
+++ b/app/web.py
@@
-_RESULT_OUTCOMES = frozenset({"passed", "failed", "skipped"})
-_SUMMARY_COUNTS = ("total", "passed", "failed", "skipped")
+_RESULT_OUTCOMES = frozenset({"passed", "failed", "skipped", "error"})
+_SUMMARY_COUNTS = ("total", "passed", "failed", "skipped", "errors")
@@
-    if summary["total"] != summary["passed"] + summary["failed"] + summary["skipped"]:
+    if summary["total"] != (
+        summary["passed"] + summary["failed"] + summary["skipped"] + summary["errors"]
+    ):
         return "summary.total 与通过、失败、跳过计数之和不一致"
@@
-    counts = {"passed": 0, "failed": 0, "skipped": 0}
+    counts = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}
@@
-    for field in _SUMMARY_COUNTS[1:]:
-        if counts[field] != summary[field]:
+    for field in _SUMMARY_COUNTS[1:]:
+        key = "errors" if field == "errors" else field
+        expected = counts.get("error", 0) if field == "errors" else counts[field]
+        if expected != summary[field]:
             return f"summary.{field} 与 tests 逐项统计不一致"
```

```diff
--- a/web/app.js
+++ b/web/app.js
@@
   if (outcome === "failed") return "badge badge-failed";
+  if (outcome === "error") return "badge badge-error";
   if (outcome === "skipped") return "badge badge-skipped";
```

`app/result_plugin.py` **没有改动**：`pytest_runtest_makereport` 仍然把 setup/teardown 失败记为 `failed`。

### CI

作者为了让 CI 变绿，把 `tests/test_web.py` 里 `INVALID_RESULT_CASES` 的 `unknown-outcome` 从 `"error"` 改成 `"xfailed"`，并在 `valid_payload` 里补了 `errors: 0`。

改完后离线测试可以通过，但这是一个**假功能**：

- `ResultCollector` 永远不会写 `outcome: "error"`；
- 旧的结果文件（没有 `errors` 字段）会被新校验判为 invalid，页面显示“结果格式无效”；
- 前端 badge 代码永远不会被触发，DOM harness 也没有对应 fixture；
- 统计卡/筛选下拉没有 `errors`，用户看不到错误数。

### 风险

1. **功能未实现但测试全绿**：测试验证的是“schema 接受 error”，不是“收集器产生 error”。
2. **向后不兼容**：`_SUMMARY_COUNTS` 新增 `errors` 后，所有旧 payload 缺少该字段，直接 invalid。没有迁移期。
3. **计数语义含糊**：`errors` 是否包含在 `total` 里？`failed` 是否仍包含 error？`sessionfinish` 的 summary 怎么算？PR 没有写清楚，代码里也看不出。
4. **测试被改来适配实现**：`unknown-outcome` 换值后，原本“未知 outcome 应拒绝”的覆盖被削弱（虽然 `xfailed` 仍是未知值，但测试意图变了）。

### 审查问题

- 生产者在哪里产生 `error`？如果只有消费者认识 error，这个 PR 的用户价值是什么？
- 旧结果文件升级后会发生什么？有没有兼容矩阵？
- `total`、`failed`、`errors` 三者关系是什么？请写出不变量。
- UI 的统计卡、筛选、badge、DOM fixture 是否都覆盖了？
- 为什么修改 `unknown-outcome` 的测试值？是为了让测试继续保护“未知值被拒”，还是为了让 CI 变绿？

### 结论

**Request changes**。要么完整实现（生产者 + 消费者 + UI + 测试 + 迁移），要么这个 PR 不应该合并。只改消费者会造成“旧文件全 invalid、新功能永不触发”的双输局面。

---

## 案例 6【模拟 Diff】给真实 API fixture 加自动重试

> **本案例的 Diff 是模拟的，不对应任何真实提交。**

### 背景

真实 API 测试偶发失败：模型超时、连接被代理拦截、输出不稳定。作者提出“加重试 3 次，失败就跳过”，认为这样能减少 CI/本地噪音。

### Diff（模拟）

```diff
--- a/tests/conftest.py
+++ b/tests/conftest.py
@@
     if api_case.case_id not in api_response_cache:
         response_format = ...
-        with OllamaClient(settings) as client:
-            api_response_cache[api_case.case_id] = client.send_prompt(
-                api_case.prompt, response_format=response_format
-            )
+        for attempt in range(3):
+            try:
+                with OllamaClient(settings) as client:
+                    api_response_cache[api_case.case_id] = client.send_prompt(
+                        api_case.prompt, response_format=response_format
+                    )
+                break
+            except Exception:
+                if attempt == 2:
+                    pytest.skip(f"{api_case.case_id} 连续 3 次调用失败")
     return api_response_cache[api_case.case_id]
```

### CI

CI 默认不启用 `--run-api`，所以这个改动在 CI 上不会被执行；它只影响本地/手工真实 API 运行。也就是说，CI 绿色不能证明重试逻辑正确。若未来在 CI 启用 API，3 次重试会把一次失败的成本放大 3 倍，并可能拖长 job。

### 风险

1. **吞掉所有异常**：`except Exception` 把 `OllamaConnectionError`（服务没启动）、`OllamaTimeoutError`（模型太慢）、`OllamaHTTPError`（模型不存在）、断言/编程错误全部归为“跳过”。真正的基础设施问题被伪装成“跳过”。
2. **违反“不伪造真实结果”**：连续失败后 skip，看起来是“环境不支持”，实际可能是代码坏了。
3. **缓存键没有 attempt 信息**：如果第 2 次成功，缓存的是第 2 次响应，但测试无法知道前一次失败过；诊断信息丢失。
4. **费用/时间**：真实模型调用昂贵，3 次重试在最坏情况下把一次 60 秒的调用变成 180 秒。
5. **skip 的语义被污染**：skip 应该是“未启用/环境不满足”，不应该是“重试耗尽”。

### 审查问题

- 连接失败和输出质量失败应该用同一种策略吗？
- 如果 Ollama 没启动，重试 3 次和重试 1 次的区别是什么？
- skip 之后，用户如何知道真实 API 从未被验证？
- 是否应该只对“瞬时”错误（超时/连接重置）重试，并且保留最后一次异常的 `__cause__`？
- 重试次数和退避策略的证据在哪里？

### 结论

**Reject**。这不是“减少 flaky”，而是“把失败藏起来”。正确做法是：

- 默认不重试；真实 API 失败就失败，并打印模型、用例、异常链；
- 如果确实需要重试，只对明确的瞬时错误重试，次数可配置，且最终失败仍然是 fail（不是 skip）；
- CI 继续只跑离线；真实 API 验证作为手工/定时任务，并记录证据。

---

## 案例 7【模拟 Diff】刷新页面后恢复运行状态轮询

> **本案例的 Diff 是模拟的，但针对的是当前代码里真实存在的缺陷。**

### 背景

当前 `web/app.js:363-378` 的 `loadBootstrap()` 在初始化时调用 `renderRun(data.run)`，但没有在 `data.run.status === "running"` 时启动 `pollRun()`。后果：

- 用户启动一次运行；
- 刷新页面；
- `renderRun` 把界面恢复成“运行中”并禁用控件；
- 但没有任何定时器继续请求 `/api/status`；
- 运行结束后页面永远停在“运行中”，直到用户再次刷新或点击其他按钮。

### Diff（模拟）

```diff
--- a/web/app.js
+++ b/web/app.js
@@
     state.bootstrap = data;
     renderModels();
     renderCases();
     renderRun(data.run);
+    if (data.run.status === "running") {
+      await pollRun();
+    }
   } catch (error) {
     showToast(`控制台初始化失败：${error.message}`);
     $("sidebar-status").textContent = "配置读取失败";
```

```diff
--- a/tests/frontend/dom_check.js
+++ b/tests/frontend/dom_check.js
@@
     expectWarning("unknown-output", fixtures.unknownOutput, "", false);
 
+    // Bootstrap with a running snapshot must resume polling.
+    stubFetchSequence([
+      { config: { model: "m", timeout_seconds: 180, base_url: "http://127.0.0.1:11434" },
+        cases: [], ollama: { online: false, models: [], error: "" },
+        run: baseRun({ run_id: "run-refresh", status: "running", results: null }) },
+      baseRun({ run_id: "run-refresh", status: "passed" }),
+    ]);
+    state.running = false;
+    await loadBootstrap();
+    check(
+      "refresh resumes polling",
+      document.getElementById("run-status").textContent.indexOf("运行成功") >= 0,
+      document.getElementById("run-status").textContent
+    );
+
     // Exercise the real pollRun -> renderRun -> completionMessage wiring.
```

### CI

`tests/test_frontend_dom.py` 只有在本机找到 Chrome/Edge 时才执行；GitHub Actions 的 ubuntu runner 默认不保证有浏览器，因此这条回归**可能被 skip**。如果 CI 日志里显示 `1 skipped` 而不是 `1 passed`，这个修复就没有被 CI 保护。

### 风险与审查意见

1. **修复方向正确**：轮询的启动点应该集中在 `startRun` 和 `loadBootstrap`，不要在 `renderRun` 里无条件启动，否则 `pollRun → renderRun → pollRun` 可能产生重复定时器。
2. **`await pollRun()` 是安全的**：`pollRun` 内部已经用 try/catch 包住请求和渲染，异常不会冒泡到 `loadBootstrap`；它只做一轮请求就返回，并自行安排下一次定时器。
3. **重复启动风险**：`startRun` 成功后也会调用 `pollRun()`。正常流程中 `loadBootstrap` 只在页面加载/刷新/点击刷新时执行，不会和 `startRun` 同时发生；但点击“刷新”按钮时如果恰好在运行，`loadBootstrap` 会调用一次 `pollRun`，`pollRun` 开头 `clearTimeout(state.pollTimer)`，不会叠加。仍建议在 DOM 测试里断言只有一个 pending timer（可以通过记录 `setTimeout` 调用次数间接验证）。
4. **终态 toast 的语义**：刷新时 `state.running` 初始为 false，`pollRun` 记录 `wasRunning = false`；如果第一次轮询就拿到终态，不会弹 toast，这是合理的（刷新页面不应该把旧结果当新闻弹出）。
5. **测试设计**：`stubFetchSequence` 需要按顺序返回 bootstrap 和 status；否则 `loadBootstrap` 的 `request("/api/bootstrap")` 会拿到 status 形状。测试还应断言 `/api/status` 至少被请求一次，而不仅是最终文案。
6. **网络失败路径**：如果刷新后的第一次 `/api/status` 失败，`pollRun` 会 toast 并 1.8 秒后重试；这比“永远不更新”好，但用户可能被 toast 打扰。可接受。

### 审查问题

- 为什么在 `loadBootstrap` 而不是 `renderRun` 里恢复轮询？
- 刷新时如果第一次 status 已经是终态，应该弹 toast 吗？产品预期是什么？
- 重复调用 `loadBootstrap` 会不会产生多个定时器？`clearTimeout` 是否足够？
- 这条回归在 CI 上真的执行了吗？如果 skip，如何保证不退化？
- 如果 `/api/bootstrap` 成功但 `/api/status` 失败，页面处于什么状态？控件是否可恢复？

### 结论

**Approve with conditions**。修复必要且实现简单；合并前必须补 DOM 回归，并确认该测试在 CI 中实际执行（安装浏览器或调整测试标记），否则这个 bug 很容易再次出现。可选改进：在 `startRun` 收到 409“已有测试正在运行”时调用 `pollRun()` 接管现有运行，而不是只弹 toast。
