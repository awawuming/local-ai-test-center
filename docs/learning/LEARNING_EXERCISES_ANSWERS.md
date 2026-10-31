# 《local-ai-test-center 独立开发能力巩固训练》参考答案

> ⚠️ 版本提示（2026-10-30）：答案基于优化前的 `b24f358`。Top 3 优化已落地，B6、C2 等涉及 collection error / ERROR 的答案描述的是优化前行为；差异见 [OPTIMIZATION_CHANGELOG.md](OPTIMIZATION_CHANGELOG.md)。

> 这份文件只给参考答案和**思考过程**，不是唯一解。工程题允许多种合理方案；验收标准看的是“能否用项目中的真实代码证明你的结论”，不是“和答案一字不差”。
> 所有代码片段都以当前仓库 `b24f358` 为准。标记为“参考实现”的代码没有直接写入生产代码；如果你要落地，先写测试，再改实现。

---

## 阶段 A：代码理解

### A1. 真实 API 一次请求的完整调用链

**思路**：先找“谁把 JSON 数据变成 fixture 参数”，再找“谁真正发请求”，最后找“三个测试各自消费什么”。不要把 `check_response` 和 `validate_answer` 当成同一层。

```mermaid
flowchart TD
  A["data/test_cases.json<br/>addition / capital / json_format"] --> B["app/cases.py:load_test_cases<br/>产出 PromptCase"]
  B --> C["tests/conftest.py:api_case<br/>params=load_test_cases(...)<br/>ids=case.case_id"]
  C --> D["tests/conftest.py:api_response<br/>按 case_id 查 api_response_cache"]
  D -->|"缓存未命中"| E["判断 rules 是否含 json_object"]
  E -->|"含"| F["response_format='json'"]
  E -->|"不含"| G["response_format=None"]
  F --> H["OllamaClient.send_prompt<br/>构造 payload + POST /api/chat"]
  G --> H
  H --> I["requests.Session.request<br/>timeout=settings.timeout_seconds"]
  I --> J["Ollama /api/chat"]
  J --> K["原始 requests.Response"]
  K --> D2["写入 api_response_cache[case_id]"]
  D2 --> L["三个测试复用同一个 Response"]
  L --> M["test_status_code<br/>断言 HTTP 200"]
  L --> N["test_response_contract<br/>check_response + extract_answer"]
  L --> O["test_answer_quality<br/>validate_answer(answer, rules)"]
```

逐点回答：

1. **参数化位置**：`tests/conftest.py:73-78`，`params=load_test_cases(load_config().test_cases_path)`，`ids=lambda case: case.case_id`。参数化在**收集阶段**执行，所以配置文件/用例文件错误会导致收集失败。
2. **缓存 key**：`api_case.case_id`（`tests/conftest.py:90`）。`api_response_cache` 是 module 作用域，`api_response` 是 function 作用域。
3. **`response_format` 条件**：该 case 的任意一条规则 `type == "json_object"` 时为 `"json"`，否则 `None`（`tests/conftest.py:91-95`）。
4. **三层断言**：
   - `test_status_code`：HTTP 层，`api_response.status_code == 200`；
   - `test_response_contract`：响应结构层，`check_response` 验证 200 + JSON 对象，`extract_answer` 验证 `message.content` 非空字符串；
   - `test_answer_quality`：业务规则层，`validate_answer` 返回空列表才算通过。
5. **服务未启动**：异常发生在 `api_response` fixture 的 **setup 阶段**（`client.send_prompt` 内），不是测试函数的 call 阶段。pytest 会把这 3 个测试记为 setup error；`ResultCollector` 把它们归入 `failed`。

**常见误区**：

- 以为 3 个测试会发 3 次请求。实际只发 1 次，因为 `api_response` fixture 的返回值被缓存。
- 以为 `test_status_code` 失败后另外两个不会跑。实际另外两个仍会执行（除非 fixture 本身失败）。
- 以为 `validate_answer` 会自己发请求。它是纯函数，只接收字符串和规则。

---

### A2. 网页一次运行的完整链路

**思路**：按“浏览器 → web 进程 → pytest 子进程 → 文件 → web → 浏览器”的顺序记录，每一步都问“输入是什么、输出是什么、失败会怎样”。

| # | 步骤 | 进程 | 输入 | 输出 | 失败时用户看到 |
|---:|---|---|---|---|---|
| 1 | 点击“开始测试”，`startRun` 阻止表单默认提交 | 浏览器 | 表单/suite/model/timeout/case_ids | 清空旧视图，`state.running=true` | 若真实 API 未选用例：toast“至少需要选择一组提示词” |
| 2 | POST `/api/run` | 浏览器 → web | JSON 请求体 | HTTP 202 或错误 | 400/403/409/500 的 `error` 字段 |
| 3 | `do_POST` 校验 Host/Origin/路径 | web | Host、Origin、path | 通过或 403/404 | “仅允许本地访问”/“跨站请求被拒绝” |
| 4 | `_read_json_body` | web | Content-Length、Content-Type、body | dict | 400“请求体为空或过大”/“必须是 application/json”/“不是有效 JSON” |
| 5 | `build_pytest_command` | web | options | 参数数组 | 400“未知测试范围”/“请选择有效的模型名称”等 |
| 6 | `RunManager.start` | web | command、suite | 新 `run_id`，状态 running，启动线程 | 409“已有测试正在运行” |
| 7 | `_execute` 启动子进程 | web | command | `Popen` 对象 | 启动失败：日志“无法启动 pytest”，最终 status failed |
| 8 | 环境变量注入 | web → 子进程 | `LATC_RUN_ID`、`PYTHONUTF8=1` | 子进程环境 | 无直接 UI；影响结果文件 run_id |
| 9 | pytest 执行用例，`ResultCollector` 收集 | 子进程 | 测试报告 | `reports/web-results.json` | 结果缺失/损坏/过期时 web 分类处理 |
| 10 | `_load_results` 读取并校验 | web | 文件内容、本次 run_id | `valid/missing/unreadable/invalid/stale` + payload | 日志追加分类原因 |
| 11 | `finally` 写终态 | web | 前面所有局部变量 | status passed/failed + 各状态字段 | 前端不再显示 running |
| 12 | 浏览器轮询 `/api/status` | 浏览器 → web | 无 | 快照 JSON | 网络失败：toast + 1.8s 重试 |
| 13 | `renderRun` 渲染 | 浏览器 | 快照 | 状态 pill、hint、日志、统计、表格 | 根据 `result_status`/`execution_status` 显示不同提示 |
| 14 | 点击“查看完整报告” | 浏览器 → web | GET `/report` | HTML + CSP | 404“报告尚未生成” |

`run_id` 的完整路径：

```text
RunManager.start 生成 uuid4().hex
  → _execute 写入 environment["LATC_RUN_ID"]
  → 子进程 app.result_plugin 在 sessionfinish 读取 os.environ["LATC_RUN_ID"]
  → 写入 web-results.json 的 run_id
  → _load_results 比较 candidate["run_id"] != run_id
  → 不等则 stale，丢弃
```

**关键结论**：web 与 pytest 之间**没有直接函数调用**，只有三种耦合：

1. 命令行参数（`--results-json`、`--run-api`、`--model` 等）；
2. 环境变量（`LATC_RUN_ID`、`PYTHONUTF8`）；
3. 文件（`reports/web-results.json`、`reports/web-report.html`）。

这种设计让 pytest 可以独立运行，代价是契约漂移风险（见 C1）。

---

### A3. 为什么这轮“看起来正常”却被判为 failed

**思路**：把 `app/web.py:481-488` 的六个条件抄下来，逐条对照。不要只看 `returncode`。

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

| 场景 | execution_status | result_status | returncode | results | 不满足的条件 | 现有测试 |
|---|---|---|---|---|---|---|
| 结果里 `summary.failed = 1`，进程退出码 0 | `completed` | `valid` | `0` | 非空 | `summary.failed == 0` | `test_execute_rejects_failed_summary_even_with_zero_exit` |
| 结果里 `exit_status = 1`，实际退出码 0 | `completed` | `valid` | `0` | 非空 | `results["exit_status"] == returncode` | `test_execute_rejects_exit_status_mismatch` |
| 结果文件不存在 | `completed` | `missing` | `0` | `None` | `result_status == "valid"` 且 `results is not None` | `test_execute_reports_missing_results_file` |

补充说明：

- 场景 1 中，`returncode == 0` 说明 pytest 进程“正常结束”，但结构化结果明确记录了 failed。web 不信退出码，信结果明细。
- 场景 2 中，结果文件自称 exit_status=1，但真实进程退出码是 0，说明结果可能来自别的运行或被篡改。web 选择不通过。
- 场景 3 中，进程可能真的跑完了，但没有结果文件就无法确认逐项结果，web 不判定通过。

**常见误区**：把 `status` 当成 `returncode == 0` 的同义词。实际上 `status` 是“六个证据同时成立”的结论。

---

### A4. 异常从 socket 到界面走了哪条路

**思路**：从最底层异常开始，逐层问“谁捕获、变成什么、谁再处理”。

```text
1. requests.Session.request 抛 requests.exceptions.ConnectionError
2. app/client.py:82-86 捕获 ConnectionError
   → logger.error("无法连接 Ollama：url=%s", url)
   → raise OllamaConnectionError("无法连接本地 Ollama 服务：<base_url>") from exc
   → 原始异常保存在 __cause__
3. tests/conftest.py:96-99 的 api_response fixture 在 setup 阶段调用 send_prompt
   → OllamaConnectionError 从 fixture 逃出
4. pytest 把该测试记为 setup error（report.when="setup", report.failed=True）
5. app/result_plugin.py:48-52
   → entry["outcome"] = "failed"
   → entry["message"] = str(report.longrepr)[:6000]
6. pytest_sessionfinish 写 web-results.json
   → exit_status = 1（pytest.ExitCode.TESTS_FAILED）
   → summary.failed = 该 case 的 3 个测试
7. app/web.py:_execute
   → execution_status = "completed"（进程正常结束）
   → returncode = 1
   → result_status = "valid"（文件存在、run_id 匹配、schema 合法）
   → results 非空
8. app/web.py:481-488
   → returncode == 0 不成立 → status = "failed"
9. web/app.js:executionHint
   → status failed
   → execution_status 不是 start_failed
   → returncode 不是 null
   → result_status 是 valid，resultHint 为空
   → 返回“运行完成，但存在失败用例，请查看结果明细与终端日志。”
10. completionMessage → toast “测试未通过：运行完成，但存在失败用例……”
```

关键点：

- **不是断言失败**，而是 setup error；但项目结果模型没有 error，所以显示为 failed。
- `result_status` 仍然是 `valid`，因为结果文件成功写出了 3 条 failed 记录。不要把“测试失败”和“结果文件无效”混为一谈。
- `__cause__` 在 `app/client.py:86` 用 `from exc` 保留；测试 `test_errors.py:48` 断言了它。

---

### A5. 复现 `trust_env=False` 的必要性

**思路**：先做对照实验，再解释 requests 的代理合并机制，最后判断现有测试是否足够。

实验（本次分析实际运行过）：

```python
import requests

# 默认 session：trust_env=True
try:
    r = requests.get("http://127.0.0.1:11434/api/tags", timeout=3)
    print(r.status_code)
except Exception as exc:
    print(type(exc).__name__, exc)
# 输出：ProxyError ... 192.168.1.5:8502 ...

# 关闭环境信任
s = requests.Session()
s.trust_env = False
r = s.get("http://127.0.0.1:11434/api/tags", timeout=3)
print(r.status_code)
# 输出：200
```

机制：

- `Session.request()` 在发送前会调用 `merge_environment_settings()`；
- 当 `trust_env=True` 时，它会读取 `HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`、`NO_PROXY`（及小写变体）等环境变量；
- 如果 `127.0.0.1` 不在 `NO_PROXY` 中，请求就会被发到代理；
- `trust_env=False` 会跳过这次合并，`proxies` 保持空，请求直连。

现有测试为什么不足：

```python
def test_client_disables_environment_proxy(settings):
    client, session, _ = make_client(settings)
    assert session.trust_env is False
```

它只证明“属性被设置”，不证明“代理真的被绕过”。一个人可以把 `trust_env` 设成 False 但随后又手动给 session 设置 `proxies`，这个测试仍然通过。

更强的测试设计（集成，不实现也可以）：

```python
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from dataclasses import replace

class StubOllama(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"models": [{"name": "stub:latest"}]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass

def test_client_bypasses_proxy_env(settings, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), StubOllama)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
        monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        local = replace(settings, base_url=f"http://127.0.0.1:{server.server_address[1]}")
        with OllamaClient(local) as client:
            assert client.list_models() == ["stub:latest"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
```

注意：这个测试依赖本机允许绑定端口，CI 上也应可用；如果环境禁止监听端口，应显式 skip，而不是伪造通过。

---

### A6. 一个测试失败后又被 skip，结果应该是什么

**思路**：先理解 pytest 的三次 report，再理解插件的合并规则。

1. **优先级**：

```python
_OUTCOME_PRIORITY = {"passed": 0, "skipped": 1, "failed": 2}
```

更新条件是 `>=`。call 阶段 failed（2）之后，teardown 阶段 skipped（1）不满足 `1 >= 2`，所以 outcome 仍然是 failed。反过来，call passed（0）之后 teardown skipped（1）会升级为 skipped；setup skipped（1）之后 call 不会执行。

2. **为什么以 `nodeid` 为 key**：pytest 对一个测试会发 setup/call/teardown 三次 report，但结果表只想显示一行。用 `nodeid` 合并，duration 累加，outcome 取最高优先级。

3. **条件放行**：
   - `report.when == "call"`：无论 passed/failed/skipped，call 阶段都更新；
   - `report.failed`：setup/teardown 失败也更新；
   - `report.skipped`：setup/teardown skip 也更新。
   
   三者都不满足时（例如 setup passed、teardown passed），保持默认 `passed`，不覆盖。

4. **会丢失信息的情况**：
   - setup error 和 call assertion failure 都变成 `failed`，UI 无法区分；
   - call failed 之后 teardown 又 failed，两次都是最高优先级，`>=` 会让**后到的 teardown message 覆盖先到的 call message**（`app/result_plugin.py:51-52`）。如果断言失败原因在 call，而 teardown 又报了一个无关错误，用户可能只看到 teardown 的信息。
   - 一个测试的多个阶段都失败时，只有一条 message，无法看到完整时间线。

**结论**：当前的归一化适合“一张表一行”的产品需求，但不适合“测试工程诊断”。如果要提升可诊断性，应增加 `phase`/`errors` 字段（见 C2）。

---

## 阶段 B：测试理解

### B1. 给 `list_models` 补一个非法记录测试

**思路**：`list_models` 有两个校验点：`models` 必须是 list；每项必须是含字符串 `name` 的 dict。用参数化覆盖等价类。

参考实现（加到 `tests/test_client.py`）：

```python
from app.errors import OllamaResponseError

@pytest.mark.parametrize(
    ("result", "message"),
    [
        ({"models": {}}, "缺少 models 数组"),
        ({"models": ["not-a-dict"]}, "无效模型记录"),
        ({"models": [{}]}, "无效模型记录"),
        ({"models": [{"name": 123}]}, "无效模型记录"),
    ],
)
def test_list_models_rejects_invalid_records(settings, result, message):
    client, _, _ = make_client(settings, result=result)
    with pytest.raises(OllamaResponseError, match=message):
        client.list_models()
```

思考过程：

- `make_client` 里 `response.json.return_value = result or {...}`，上面四个 `result` 都是真值，不会被默认值覆盖。
- 第一个用例走 `if not isinstance(models, list)`；后三个走循环内的 `not isinstance(item, dict) or not isinstance(item.get("name"), str)`。
- 断言具体消息，而不是只断言 `OllamaResponseError`，这样消息被改坏时测试会失败。
- 没有测试 `{"models": []}`，因为空列表是合法结果（表示没有模型），`list_models` 返回 `[]`。这是等价类边界，值得单独加一个“空列表应通过”的测试。

---

### B2. 空白字符的等价类

**思路**：Python 的 `str.strip()` 按 `str.isspace()` 判断空白。先预测，再实测。

预测与实测：

| 输入 | `repr` | `strip()` 后 | `isspace()` | 预测 | 实际 |
|---|---|---|---|---|---|
| 空串 | `''` | `''` | False | 拒绝 | 拒绝 |
| 半角空格 | `'   '` | `''` | True | 拒绝 | 拒绝 |
| 制表/换行 | `'\t\n'` | `''` | True | 拒绝 | 拒绝 |
| 全角空格 | `'　'` | `''` | True | 拒绝 | 拒绝 |
| 不换行空格 | `' '` | `''` | True | 拒绝 | 拒绝 |
| 零宽空格 | `'​'` | `'​'` | **False** | 接受 | 接受 |

参考测试：

```python
@pytest.mark.parametrize("prompt", ["", "   ", "\t\n", "　", " "])
def test_blank_prompts_are_rejected(settings, prompt):
    client, session, _ = make_client(settings)
    with pytest.raises(ValueError, match="提示词必须是非空字符串"):
        client.send_prompt(prompt)
    session.request.assert_not_called()

def test_zero_width_space_is_currently_accepted(settings):
    client, session, _ = make_client(settings)
    client.send_prompt("​")
    session.request.assert_called_once()
```

结论：

- 零宽空格不是 `isspace()`，所以当前实现会把它当成有效提示词发给模型。这可能是非预期行为。
- 如果产品上希望拒绝零宽字符，应该显式定义“有效字符”集合，而不是依赖 `strip()`：
  ```python
  cleaned = prompt.strip(" \t\r\n　 ​‌‍")
  if not cleaned:
      raise ValueError(...)
  ```
- 但这会改变行为，必须先写一个失败测试，再决定是否修改；不要为了“更严格”悄悄改变 API。

---

### B3. 写一个“异常 + 副作用”双断言测试

**思路**：异常测试至少证明三件事：类型对、消息对、副作用对。再额外证明异常链完整。

参考实现：

```python
def test_timeout_preserves_cause_arguments_and_single_call(settings):
    original = requests.exceptions.Timeout("slow")
    session = Mock(spec=requests.Session)
    session.request.side_effect = original
    client = OllamaClient(settings, session=session)

    with pytest.raises(OllamaTimeoutError, match="调用本地模型超时") as caught:
        client.send_prompt("测试提示词")

    assert caught.value.__cause__ is original
    assert session.request.call_count == 1
    kwargs = session.request.call_args.kwargs
    assert kwargs["timeout"] == settings.timeout_seconds
    assert kwargs["json"]["model"] == settings.model
    assert kwargs["json"]["stream"] is False
```

思考过程：

- `session.request.call_count == 1`：证明失败前只尝试了一次，没有隐式重试。
- `call_args.kwargs`：证明超时和请求体确实来自配置，而不是硬编码。
- `__cause__ is original`：证明 `raise ... from exc` 没有丢链。
- `match` 只匹配稳定片段“调用本地模型超时”，不匹配具体秒数，避免配置变化导致测试脆弱；如果你要验证秒数，单独断言 `str(caught.value)` 包含 `settings.timeout_seconds`。

---

### B4. 把 `api_response_cache` 改成 function 作用域会怎样

**思路**：fixture 作用域决定“每个测试函数是否重新创建实例”。

计算：

- 当前：3 个 case × 3 个测试 = 9 个测试；每个 case 的 `api_response` 第一次调用发请求，后两次命中 module cache → **3 次请求**。
- 改成 function：每个测试都拿到新的空字典 → 每个测试都发一次 → **9 次请求**。
- 如果只选 `--case-id addition`：当前 1 次，改成 function 后 3 次。

取舍：

- function 作用域隔离更好：一个测试对响应的修改不会影响另一个测试。
- 但真实模型请求昂贵且不稳定；同一 case 的 3 个测试本来就该看同一个响应（它们是在验证同一响应的不同层面），所以共享是合理的。
- 当前测试没有修改 Response 对象，所以隔离风险低。

更好的方案（保留缓存 + 显式清理）：

```python
@pytest.fixture(scope="module", autouse=True)
def _clear_api_cache(api_response_cache):
    api_response_cache.clear()
    yield
    api_response_cache.clear()
```

或者把 key 改成 `(case_id, settings.model, settings.timeout_seconds)`：

```python
key = (api_case.case_id, settings.model, settings.timeout_seconds)
```

这样未来即使同一模块内切换模型/超时，也不会拿到旧响应。当前 `settings` 是 session 作用域，模型不会变，所以现有 key 够用；但加 key 维度是低成本的防御。

---

### B5. 覆盖“stdout 读取失败 + terminate 失败 + 进程恰好已退出”

**思路**：现有 `FakeProcess` 的 `poll()` 行为是静态的（`running` 决定返回值），无法表达“第一次 poll 还活着，第二次 poll 已退出”。需要一个小扩展。

参考实现：

```python
class ExitAfterFirstPoll(FakeProcess):
    def __init__(self, returncode=0):
        super().__init__(
            returncode=returncode,
            running=True,
            terminate_error=OSError("process already gone"),
        )
        self.poll_count = 0

    def poll(self):
        self.poll_count += 1
        return None if self.poll_count == 1 else self.returncode


def test_execute_recovers_when_not_drained_process_exits_after_terminate_failure(
    monkeypatch, tmp_path
):
    process = ExitAfterFirstPoll(returncode=0)
    process.stdout = RaisingStdout(["line one\n"], OSError("pipe broken"))

    state = execute_with_process(
        monkeypatch, tmp_path, process, payload=valid_payload("run-1")
    )

    assert process.terminated is True
    assert process.killed is False
    assert state["returncode"] == 0
    assert state["execution_status"] == "completed"
    assert state["result_status"] == "valid"
    assert state["status"] == "passed"
    assert process.wait_calls == []
```

执行路径：

```text
_collect_stdout 读取失败 → output_status = "partial"
_reap_process(stdout_drained=False)
  → poll() 第 1 次返回 None（还活着）
  → _terminate_and_reap
      → terminate() 抛 OSError
      → _recheck_after_failed_terminate
          → poll() 第 2 次返回 0（已退出）
          → return 0
  → returncode = 0
execution_status = "completed"
load results → valid
finally → passed 六个条件成立 → status passed
```

为什么不需要 `wait()`：`_recheck_after_failed_terminate` 直接返回 `poll()` 的结果；`poll()` 已经确认进程退出，额外 `wait()` 只会增加一次可能失败的系统调用。

---

### B6. 用 `pytester` 证明 collection error 的结果形状

**思路**：先用临时文件复现，再把观察固化成测试。注意 `LATC_RUN_ID` 要设置，否则 `run_id` 为空，web 校验会判 invalid。

参考实现（可加到 `tests/test_result_plugin.py`）：

```python
def test_collection_error_produces_empty_valid_shape(pytester, monkeypatch):
    monkeypatch.setenv("LATC_RUN_ID", "collect-error-run")
    broken = pytester.path / "test_broken.py"
    broken.write_text("def test_broken(:\n    pass\n", encoding="utf-8")
    output = pytester.path / "results.json"

    result = pytester.runpytest(
        "-o", "addopts=",
        "-p", "app.result_plugin",
        f"--results-json={output}",
        str(broken),
    )

    assert result.ret == pytest.ExitCode.INTERRUPTED  # 2
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["exit_status"] == 2
    assert payload["summary"]["total"] == 0
    assert payload["summary"]["failed"] == 0
    assert payload["tests"] == []

    from app.web import _results_validation_error
    assert _results_validation_error(payload) is None
```

思考过程：

- **为什么退出码是 2**：语法错误发生在 collection 阶段，pytest 用 `ExitCode.INTERRUPTED` 表示“收集/执行被中断”。
- **为什么 summary.failed 是 0**：没有任何测试进入 setup/call，`ResultCollector.tests` 为空。
- **为什么 web 校验仍然返回 None**：schema 只看结构一致性，`total=0`、`tests=[]`、各项计数为 0，完全自洽。
- **对 UI 的影响**：`result_status="valid"`，`results` 非空（空数组），`status="failed"`（returncode 2 ≠ 0）。`executionHint` 走到最后的兜底句“运行完成，但存在失败用例”，但 `summary.failed == 0`，这句话是误导。这正是 C2/D3 要解决的问题。

这条测试的价值：它证明了“schema 合法”不等于“运行成功”，也暴露了当前提示逻辑的盲区。

---

### B7. 给 DOM harness 增加一个“无效结果”场景

**思路**：`dom_check.js` 的 fixture 都基于 `baseRun`，新增一个 `result_status="invalid"`、`results=null` 的场景即可。断言要覆盖 hint、空状态、toast 三处。

参考 diff（`tests/frontend/dom_check.js`）：

```javascript
    invalid: baseRun({
      run_id: "run-10",
      status: "failed",
      result_status: "invalid",
      returncode: 1,
      results: null,
    }),
```

在 try 块中加入：

```javascript
    expectWarning("invalid", fixtures.invalid, "", false);
    check(
      "invalid hint",
      hintText().indexOf("格式无效或内容相互矛盾") >= 0,
      hintText()
    );
    check(
      "invalid results cleared",
      rows() === 0 && emptyTitle().indexOf("不可用") >= 0,
      emptyTitle()
    );

    toast = toastState(fixtures.invalid);
    check(
      "toast invalid",
      toast.text.indexOf("测试未通过") >= 0 &&
        toast.text.indexOf("格式无效") >= 0,
      toast.text
    );
```

思考过程：

- `baseRun` 默认 `execution_status="completed"`、`output_status="complete"`，所以 `executionHint` 会跳过 start_failed/reap_failed，落到 `resultHint`；`resultStatusHints.invalid` 正是“结构化结果格式无效或内容相互矛盾，无法展示逐项结果。”
- `renderRun` 的 `else if (run.status === "failed")` 分支会 `clearResultsView("结构化结果不可用", resultHint)`，所以空状态标题包含“不可用”。
- `completionMessage` 对 failed 使用同一个 `executionHint`，toast 以“测试未通过：”开头。
- `expectWarning(..., "", false)` 验证 `output_status="complete"` 时不会有日志警告，顺便证明 `logWarning` 不会误报。

运行：

```text
python -m pytest tests/test_frontend_dom.py -q
```

如果本机没有 Chrome/Edge，测试会 skip；这时不要改断言，先装浏览器或明确记录环境限制。

---

## 阶段 C：工程判断

### C1. 插件和 web 各自实现同一份结果契约，怎么防漂移

**思路**：先判断“漂移会造成什么后果”，再比较方案的代价。当前最危险的是：插件新增字段/改枚举，web 校验拒绝所有结果，用户看到全站 failed。

方案对比：

| 方案 | 改动成本 | 运行成本 | 新增依赖 | 失败可读性 | 向后兼容 | 结论 |
|---|---|---|---|---|---|---|
| 1. 抽共享 schema 模块（常量 + 校验函数） | 中 | 无 | 无 | 高（统一错误消息） | 高 | 长期最佳 |
| 2. 只加交叉契约测试 | 低 | 低 | 无 | 中（测试失败定位到契约） | 高 | **先做这个** |
| 3. JSON Schema / pydantic | 高 | 中 | 是 | 高 | 取决于版本策略 | 当前规模不值得 |
| 4. web import 插件常量 | 低 | 无 | 无（但 import pytest） | 中 | 高 | 不推荐，web 会被迫依赖 pytest |

推荐：**方案 2 立即做，方案 1 在 schema 增长时再做**。

交叉契约测试（最小可行）：

```python
# tests/test_result_plugin.py
import app.web as web

def test_real_collector_output_passes_web_validator(pytester, monkeypatch):
    monkeypatch.setenv("LATC_RUN_ID", "contract-run")
    _, payload = run_with_results(
        pytester,
        """
        import pytest
        def test_ok(): pass
        def test_bad(): assert False
        def test_skip(): pytest.skip("nope")
        """,
    )
    assert web._results_validation_error(payload) is None
```

思考过程：

- 必须设置 `LATC_RUN_ID`，否则 `payload["run_id"]` 是空串，web 的 `run_id` 非空校验会失败，测试会误报。
- 用一个包含 passed/failed/skipped 的 session，覆盖三种 outcome。
- 这条测试在“插件改字段”或“web 改校验”任一边都会失败，能发现漂移。
- 它仍然不能防止“双方同时改错但彼此一致”的情况；方案 1 的共享校验函数可以进一步覆盖，但当前规模下交叉测试的性价比最高。

方案 4 为什么不好：`app/result_plugin.py` 顶部 `import pytest`，如果 `web.py` 反过来 import 它，web 启动就隐式依赖 pytest 可导入。虽然本项目本来就依赖 pytest，但方向不对：插件是生产者，web 是消费者，消费者不应依赖生产者的实现模块。

---

### C2. 把 ERROR 和 FAILED 分开，改动面有多大

**思路**：先选兼容策略，再列影响面。直接改 outcome 枚举是破坏性变更；先加 `errors` 计数是渐进式。

**推荐先做方案 A（新增计数，不改枚举）**：

```json
{
  "summary": {
    "total": 10,
    "passed": 8,
    "failed": 1,
    "skipped": 1,
    "errors": 1,
    "collection_errors": 0,
    "duration": 1.2
  }
}
```

- `errors`：`report.when in {"setup","teardown"} and report.failed` 的次数；
- `collection_errors`：`pytest_collectreport` 中 `report.failed` 的次数；
- `failed` 仍包含 error（兼容现有语义），但 UI 可以优先展示 errors；
- `total = passed + failed + skipped` 不变（error 已包含在 failed 中），避免破坏现有不变量。

**方案 B（outcome 扩展为 passed/failed/error/skipped）的影响清单**：

| 文件/函数 | 必改内容 |
|---|---|
| `app/result_plugin.py:_OUTCOME_PRIORITY` | 增加 `error` 的优先级（建议 error > failed？需要定义；通常 error 是基础设施问题，优先级可高于 failed） |
| `app/result_plugin.py:pytest_runtest_makereport` | 根据 `when` 和 `outcome` 映射 error |
| `app/result_plugin.py:pytest_sessionfinish` | summary 增加 `errors`，修改 total 不变量 |
| `app/web.py:_RESULT_OUTCOMES` | 增加 `error` |
| `app/web.py:_SUMMARY_COUNTS` | 增加 `errors` |
| `app/web.py:_results_validation_error` | `total == passed + failed + error + skipped`；逐项计数校验 |
| `web/app.js:outcomeBadge` | 增加 error badge |
| `web/app.js:renderResults` | 筛选下拉增加“仅错误” |
| `web/index.html` | 筛选 option、统计卡 |
| `tests/test_result_plugin.py` | `assert_counts` 增加 errors；setup/teardown 测试的期望 outcome 改变 |
| `tests/test_web.py` | `make_result_test`/`valid_payload`/`INVALID_RESULT_CASES` 的计数与枚举；`unknown-outcome` 不能用 `"error"` 了 |
| `tests/frontend/dom_check.js` | fixture 与 badge 断言 |
| `tests/test_web.py:test_frontend_declares_status_handling` | 如前端字符串变化需同步 |

会失败的现有测试（至少）：

- `test_setup_failure_is_not_counted_as_passed`：期望 `failed=1`，改后可能是 `error=1`；
- `test_teardown_failure_makes_passed_call_fail`：同上；
- `test_execute_rejects_invalid_structured_results[unknown-outcome]`：`"error"` 变成合法值，这条参数化会失败；
- `test_result_plugin.py` 的 `assert_counts` 系列；
- `test_web.py` 的 `valid_payload` 和 14 个 invalid 变异。

迁移顺序（避免中间态误判）：

1. 先让 web 校验**同时接受** v1（无 error）和 v2（有 error）；
2. 再让 `ResultCollector` 输出 error + errors；
3. 再改 UI；
4. 最后根据使用情况决定是否移除 v1 兼容。

风险：

- 如果先改生产者、后改消费者，中间所有 web 运行都会 `invalid`。
- 如果 `total` 不变量改了，所有手工构造 payload 的测试都要同步，否则会出现大量“看似无关”的失败。
- error 与 failed 的优先级必须写清楚，否则“call failed + teardown failed”会得到不一致的结果。

---

### C3. 审查 `_collect_stdout` 里的 `except Exception`

**思路**：判断宽泛捕获是否合理，关键看“这段代码在什么边界上”。这里是工作线程的管道读取，不是业务逻辑。

审查意见：

- **结论**：当前捕获是合理的，但可观测性不足。
- **理由**：
  - 这段代码运行在 `RunManager._execute` 的 worker 线程；
  - 异常逃出去会杀死线程，`finally` 虽然仍会写状态，但子进程可能未被回收；
  - 捕获后返回 `"partial"`，让 `_reap_process` 走“未完全 drain”的保守路径（必要时 terminate），这是正确的降级。
- **风险**：
  - 只把 `str(exc)` 写进日志，丢失异常类型和堆栈；
  - 不记录“已经读了多少行/多少字符”，排障时不知道缺失范围；
  - 如果异常是 `MemoryError`（属于 `Exception`），继续拼接字符串可能再次失败；
  - 不会区分“管道关闭”（正常）和“解码错误/OSError”（异常）。
- **改进建议**：
  ```python
  except Exception as exc:  # noqa: BLE001 - worker must survive
      logger.exception("读取 pytest 输出失败")
      self._append_output(
          f"\n读取测试输出时发生异常（{type(exc).__name__}）：{exc}\n"
      )
      return "partial"
  ```
  另外可以在 `_append_output` 里记录累计字符数，超过 250000 时追加“日志已截断”提示。
- **为什么不能捕获 `BaseException`**：`KeyboardInterrupt`、`SystemExit`、`GeneratorExit` 代表进程/线程需要退出；吞掉它们会让 Ctrl+C 失效或让线程无法正常结束。`Exception` 是正确边界。
- **对应测试**：`test_execute_terminates_still_running_process_after_stdout_failure` 已经证明捕获后仍会 terminate；可以再加一条断言，验证日志里包含异常类型。

---

### C4. 页面刷新后为什么不再更新

**思路**：找到“谁会启动轮询”，再看初始化路径有没有调用它。

缺陷定位：

- `startRun()` 在 POST 成功后调用 `pollRun()`（`web/app.js:427`）；
- `pollRun()` 只在 `run.status === "running"` 时用 `setTimeout` 继续（`web/app.js:386-388`）；
- `loadBootstrap()` 只调用 `renderRun(data.run)`（`web/app.js:370`），**没有**在 running 时调用 `pollRun()`。

所以刷新页面后：

```text
loadBootstrap → renderRun(running) → state.running=true → 控件禁用
但没有任何 setTimeout(pollRun) → 页面不再请求 /api/status
```

最小修复：

```javascript
async function loadBootstrap() {
  ...
  try {
    const data = await request("/api/bootstrap");
    state.bootstrap = data;
    renderModels();
    renderCases();
    renderRun(data.run);
    if (data.run.status === "running") {
      await pollRun();
    }
  } ...
}
```

或者不改 `loadBootstrap`，在 `renderRun` 里加“仅在初始化时”启动轮询的标志；但不推荐在 `renderRun` 里无条件启动，因为 `renderRun` 会被 `pollRun` 自己调用，容易产生重复定时器。

为什么不能简单地在 `renderRun` 里启动：

```javascript
// 反例
if (state.running && !state.pollTimer) pollRun();
```

`pollRun()` 开头会 `clearTimeout(state.pollTimer)`，但 `renderRun` 在 `pollRun` 的 fetch 回调里执行；此时 `state.pollTimer` 可能还指向旧的 timer id，`renderRun` 又设一个新的，`pollRun` 返回前再设一个，最终可能有两个 timer 同时存在（下一次 `clearTimeout` 只能清掉一个）。因此，轮询的启动点应集中在 `startRun` 和 `loadBootstrap`。

DOM 测试设计：

先给 harness 补一个按顺序返回响应的 helper（`dom_check.js` 目前只有单次 `stubFetch`）：

```javascript
function stubFetchSequence(payloads) {
  let index = 0;
  window.fetch = function () {
    const payload = payloads[Math.min(index, payloads.length - 1)];
    index += 1;
    return Promise.resolve({
      ok: true,
      headers: { get: function () { return "application/json"; } },
      json: function () { return Promise.resolve(payload); },
    });
  };
}
```

然后让 fetch 按顺序返回 bootstrap(running) → status(passed)：

```javascript
const bootstrap = {
  config: { model: "m", timeout_seconds: 180, base_url: "http://127.0.0.1:11434" },
  cases: [],
  ollama: { online: false, models: [], error: "" },
  run: baseRun({ run_id: "run-refresh", status: "running", results: null }),
};
stubFetchSequence([
  bootstrap,
  baseRun({ run_id: "run-refresh", status: "passed" }),
]);
state.running = false;
await loadBootstrap();
check("refresh resumes polling", document.getElementById("run-status").textContent.indexOf("运行成功") >= 0, ...);
check("refresh toast", document.getElementById("toast").textContent.indexOf("运行成功") >= 0, ...);
```

注意：`pollRun` 内部还会 `setTimeout` 下一轮；测试要用一个已经返回终态的 fetch，避免真的等待 700ms。可以在 harness 里让第二次及以后的 fetch 都返回终态，或直接 `await pollRun()` 后断言。

---

### C5. 本地控制台的安全审查

**思路**：先列“已经防住什么”，再列“没防但风险可接受什么”。不要为了显得严格而夸大。

已防住：

| 攻击 | 防护 | 测试 |
|---|---|---|
| 外部主机访问 | 只绑定 127.0.0.1 + Host 白名单 | `test_non_local_host_is_rejected` |
| DNS rebinding | Host 必须是 literal localhost/127.0.0.1，攻击者域名被拒 | 同上（隐含） |
| CSRF（跨站 POST） | Origin 必须与 Host 同源 | `test_cross_origin_post_is_rejected` |
| CSRF 误杀正常请求 | 同源 Origin 放行 | `test_same_origin_post_is_allowed` |
| 路径穿越 | 静态文件白名单，不拼接用户路径 | `test_static_allowlist_serves_index_and_rejects_unknown_paths` |
| 报告被嵌入 | `X-Frame-Options: DENY` + CSP `frame-ancestors`（CSP 里没有显式 frame-ancestors，靠 XFO） | `test_report_response_has_restrictive_security_headers` |
| 报告外联 | CSP `connect-src 'none'`、`form-action 'none'`、`base-uri 'none'` | 同上 |
| MIME 嗅探 | `X-Content-Type-Options: nosniff` | 同上 |
| 超大请求体 | Content-Length 1–16384 | `test_run_endpoint_rejects_invalid_request_body` |

残余风险：

| 风险 | 说明 | 可利用性 |
|---|---|---|
| Origin 缺失时放行 | 非浏览器客户端（curl、脚本）可以 POST；本机恶意进程本来就能访问 | 低；本地工具的合理取舍 |
| IPv6 `[::1]` 被拒 | `LOCAL_HOSTS` 只有 IPv4/localhost；这是可用性问题，不是安全问题 | 低 |
| Host 不带端口也被接受 | `port in (None, server_port)`；浏览器请求通常带端口 | 低 |
| GET 无 Origin 校验 | `/api/status`、`/api/bootstrap` 只读；跨站无法读取响应（SOP） | 低 |
| CSP 允许 `script-src 'unsafe-inline'` | pytest-html 自包含报告需要内联脚本；若报告内容可注入脚本，可能执行 | 中低；pytest-html 会转义测试名/消息，但依赖上游 |
| 无 CSRF token | 依赖 Origin + Host；同源恶意页面仍可操作（但同源意味着它已经能控制页面） | 低 |
| 本地服务无认证 | 任何本机进程都能访问；这是“本地工具”的定位 | 接受 |

建议测试：

```python
def test_host_with_wrong_port_is_rejected(console_server):
    status, _, body = http_request(
        console_server, "GET", "/api/status",
        headers={"Host": "127.0.0.1:1"},
    )
    assert status == 403

def test_https_origin_is_rejected(console_server):
    origin = f"https://127.0.0.1:{console_server.server_address[1]}"
    status, _, _ = http_request(
        console_server, "POST", "/api/run",
        {"suite": "offline"}, "application/json", headers={"Origin": origin},
    )
    assert status == 403

def test_malformed_host_is_rejected(console_server):
    status, _, _ = http_request(
        console_server, "GET", "/api/status",
        headers={"Host": "127.0.0.1:not-a-port"},
    )
    assert status == 403
```

注意：第三个测试依赖 `urlsplit` 对非法端口抛 `ValueError`，`_request_is_local` 已经捕获并返回 False。

---

### C6. 这条断言是在保护行为，还是固化 bug

**思路**：先确认实际执行的命令，再看日志显示，再看断言。

事实：

```python
# app/web.py:455
self._append_output(f"$ python {' '.join(command[2:])}\n\n")
```

`command = [sys.executable, "-m", "pytest", "--verbose"]`，所以 `command[2:]` 是 `["pytest", "--verbose"]`，显示为：

```text
$ python pytest --verbose
```

实际执行的是 `python -m pytest --verbose`。**显示少了 `-m`，这是生产 bug。**

测试：

```python
# tests/test_web.py:618
assert "$ python pytest --verbose" in state["output"]
```

这条断言把错误显示固化成了契约。它不是“保护行为”，而是“保护实现细节中的错误”。

修复建议：

```python
import shlex

# 仅用于展示，不用于执行
self._append_output(f"$ {shlex.join(command)}\n\n")
```

或者更明确：

```python
self._append_output(f"$ {sys.executable} -m pytest {' '.join(command[3:])}\n\n")
```

跨平台注意：

- `shlex.join` 使用 POSIX 引号规则，在 Windows 上显示可能带单引号；用于日志展示可以接受，但不能拿去执行。
- 如果希望 Windows 风格，可以用 `subprocess.list2cmdline(command)`，但它会按 Windows 规则加引号，跨平台输出不一致。
- 关键是：**显示命令**和**执行命令**必须分离，永远不要用拼接后的字符串去 `shell=True`。

测试修改建议：

```python
assert "$ " in state["output"]
assert "-m pytest" in state["output"]
assert "--verbose" in state["output"]
```

这样既保护“日志包含可读命令”，又不会因为解释器路径或引号风格变化而失败。

判断标准：如果修复生产行为后测试失败，而修复后的行为更正确，那么该测试需要更新；如果修复后行为仍然错误，而测试通过，那么测试本身有问题。这里属于前者。

---

## 阶段 D：独立设计

### D1. 设计一个新的提示词场景与规则

**思路**：选一个“模型容易理解、规则可确定、失败可解释”的格式类场景。日期是合适候选，但正则只能校验格式，不能校验真实日期。

参考 JSON（`data/test_cases.json`）：

```json
{
  "id": "date_format",
  "prompt": "只输出一个日期，格式必须是 YYYY-MM-DD。例如 2026-10-30。不要输出解释、标点或其他文字。",
  "rules": [
    { "type": "regex", "pattern": "^\\d{4}-\\d{2}-\\d{2}$" }
  ]
}
```

选择理由：

- `regex` 是确定性规则，不需要额外模型；
- 日期格式短，模型容易遵守；
- 失败信息直接显示“回答不符合正则格式”，可解释。

等价类/边界：

| 类型 | 输入示例 | 期望 |
|---|---|---|
| 合法 | `2026-10-30` | 通过 |
| 合法闰日 | `2024-02-29` | 通过（正则不校验真实日期） |
| 非法月份 | `2026-13-01` | **正则通过**（这是局限） |
| 非法日 | `2026-02-31` | **正则通过** |
| 单位数月份 | `2026-1-1` | 失败 |
| 带时间 | `2026-10-30T12:00:00` | 失败（`$` 锚定） |
| 中文日期 | `2026年10月30日` | 失败 |
| 带空格 | ` 2026-10-30 ` | 通过（`extract_answer` 已 strip） |
| 多行 | `2026-10-30\n` | 通过（strip 后） |
| 全角数字 | `２０２６-１０-３０` | 失败 |

规则层单元测试：

```python
@pytest.mark.parametrize(
    ("answer", "ok"),
    [
        ("2026-10-30", True),
        ("2026-1-1", False),
        ("2026-10-30T12:00:00", False),
        ("2026年10月30日", False),
        ("２０２６-１０-３０", False),
    ],
)
def test_date_format_rule(answer, ok):
    rule = {"type": "regex", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
    failures = validate_answer(answer, [rule])
    assert (failures == []) is ok
```

真实 API 测试：

- 预期：模型输出 `YYYY-MM-DD`，`test_answer_quality` 通过；
- 不稳定性：模型可能输出带解释的文本、使用中文、或输出多个日期；
- 不加重试；失败时打印实际回答（现有 `test_answer_quality` 已经包含 `answer!r`）；
- 如果发现模型经常不遵守，应该改 prompt 的明确度，而不是放宽规则到失去意义。

是否影响离线套件：

- 新增 case 会让 `api_case` 参数化多 3 个测试（仍 skip），收集数 +3，离线运行时间几乎不变；
- 真实 API 运行时多 1 次请求（3 个测试共享），耗时取决于模型；
- 不会让离线测试变脆，因为规则测试是纯函数。

如果要校验“真实日期”（月份 1–12、闰年），`regex` 不够。可选方案：

1. 新增规则类型 `date`，内部用 `datetime.strptime`（需要改 `validation.py` + 测试 + 文档）；
2. 继续用 `regex`，接受“格式对但日期不存在”的假阳性；
3. 用 `json_object` + 模型输出结构化字段，仍然无法校验日期语义。

推荐先做 1 的简化版：新增 `date` 规则，明确它是项目能力扩展，而不是悄悄把业务逻辑塞进正则。

---

### D2. 设计一个端到端运行测试模块

**思路**：E2E 的关键不是“跑得全”，而是“可重复、可清理、不会卡死”。选择 `offline` suite，避免依赖 Ollama。

设计 `tests/test_web_e2e.py`：

```python
"""End-to-end: real HTTP server + real pytest subprocess, offline only."""

import json
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

import app.web as web
from app.web import ConsoleServer, RunManager


@pytest.fixture
def e2e_server(monkeypatch):
    monkeypatch.setattr(web.ConsoleHandler, "log_message", lambda *a, **k: None)
    server = ConsoleServer(("127.0.0.1", 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()


def wait_for_terminal(server, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = server.manager.snapshot()
        if state["status"] != "running":
            return state
        time.sleep(0.1)
    pytest.fail("pytest subprocess did not finish within 60s")


def test_offline_run_end_to_end(e2e_server, tmp_path, monkeypatch):
    results = tmp_path / "results.json"
    report = tmp_path / "report.html"
    command = [
        web.sys.executable, "-m", "pytest",
        "-q", "-o", "addopts=",
        "-p", "app.result_plugin",
        f"--results-json={results}",
        f"--html={report}", "--self-contained-html",
        "tests/test_client.py",
    ]
    # _execute 读取模块级 RESULTS_PATH，必须在启动前替换
    monkeypatch.setattr(web, "RESULTS_PATH", results)
    monkeypatch.setattr(web, "REPORT_PATH", report)

    state = e2e_server.manager.start(command, "offline")
    assert state["status"] == "running"

    final = wait_for_terminal(e2e_server)
    assert final["status"] == "passed"
    assert final["execution_status"] == "completed"
    assert final["result_status"] == "valid"
    assert final["returncode"] == 0
    assert final["results"]["summary"]["failed"] == 0
    assert final["results"]["summary"]["passed"] == 7
    assert results.is_file()
    assert report.is_file()
```

关键设计点：

1. **端口 0**：让操作系统分配空闲端口，避免 8765 冲突。
2. **真实子进程**：`RunManager.start` 会启动 `python -m pytest`；`cwd=PROJECT_ROOT` 保证能导入 `app`。
3. **隔离产物**：用 `tmp_path` 的 `--results-json`/`--html`，并 monkeypatch `web.RESULTS_PATH`/`REPORT_PATH`（`_execute` 和 `/report` 读模块级变量）。不要写死 `reports/`，否则并行测试会互相覆盖。
4. **有界等待**：`wait_for_terminal` 最多 60 秒，超时 `pytest.fail`，不会永久卡住。
5. **清理**：`server.shutdown()` + `server_close()` + `thread.join(timeout=5)`；`RunManager` 的 worker 是 daemon，子进程由 `_reap_process` 有界回收。
6. **CI 策略**：标记 `@pytest.mark.slow` 或 `@pytest.mark.e2e`，在 CI 里只在一个 Python 版本运行（例如 3.12），避免 5 个矩阵版本都跑子进程。需要先在 `pytest.ini` 注册 marker。
7. **避免与全局状态冲突**：不要在测试里使用 `reports/web-results.json`；测试后不需要删除，`tmp_path` 自动清理。
8. **失败可诊断**：断言失败时，`pytest.fail` 可以附带 `final["output"]` 的尾部；建议在 `wait_for_terminal` 超时时打印最后 2000 字符。

可选增强：

- 再发一个 HTTP `POST /api/run` 和轮询 `/api/status`，走完整 HTTP 层；但这样会依赖 `build_pytest_command` 的固定路径，隔离更麻烦。建议先做 manager 级 E2E，再做 HTTP 级 E2E。
- 加一个“第二次启动返回 409”的断言，验证单任务约束在真实并发下成立。

---

### D3. 设计 HTML 报告生成失败的处理方案

**思路**：先明确“报告失败”不等于“测试失败”。报告是产物，测试结果才是结论。两者要在状态里分开。

失败原因：

1. `pytest-html` 未安装（requirements 有，但环境可能坏）；
2. `--html` 路径不可写（权限/只读目录）；
3. 磁盘满；
4. pytest 在生成报告前崩溃（内部错误）；
5. 用户/命令覆盖了 `--html` 参数，写到别处；
6. 报告文件被其他进程占用（Windows）。

推荐数据模型：

```json
{
  "report_status": "pending|ready|missing|failed",
  "report_error": "",
  "report_path": "reports/web-report-<run_id>.html"
}
```

状态语义：

- `pending`：运行中，尚未检查；
- `ready`：文件存在且大小 > 0；
- `missing`：运行结束但文件不存在；
- `failed`：尝试读取/生成时发生 OSError。

实现建议：

1. **每次运行使用独立文件名**：`web-report-<run_id>.html`，避免旧报告被误认为新报告。`/report` 只服务当前 run 的文件；没有则 404。
2. **运行前记录**：不需要删除旧文件；用 run_id 隔离即可。
3. **运行后检测**：在 `_execute` 的 `finally` 前检查 `REPORT_PATH`（实际是当前 run 的路径）是否存在、大小是否 > 0。注意 `_execute` 目前不知道 run_id 对应的报告路径，需要扩展 `RunManager.start` 参数或状态。
4. **不要因为报告失败把 `status` 改成 failed**：测试本身的结论仍然有效。UI 单独显示“报告生成失败”，并提供“重新生成/查看终端”入口。
5. **/report 行为**：
   - `ready` → 200 + CSP；
   - `missing` → 404“本次运行未生成报告”；
   - `failed` → 500“报告生成失败：<原因>”。

测试清单：

```python
def test_report_missing_after_successful_run_marks_report_missing(...):
    # Popen 成功、结果有效、但不创建报告文件
    # 断言 status == "passed" 且 report_status == "missing"

def test_report_read_permission_error_returns_500(console_server, monkeypatch):
    # 让 REPORT_PATH.read_bytes 抛 PermissionError
    # 断言 500 和错误消息

def test_report_ready_after_run(console_server, tmp_path, monkeypatch):
    # 创建文件，GET /report，断言 200 + CSP + 内容
```

思考过程：

- 如果把报告失败并入 `status`，用户会以为测试失败，排查方向完全错。
- 如果用 `mtime` 判断“是不是新报告”，时钟回拨/文件系统精度会导致误判；用 run_id 命名更可靠。
- 删除旧报告可以简化，但会丢失历史；对于本地学习工具，保留历史更有价值，代价是需要清理策略（可以只保留最近 N 个）。

---

### D4. 设计结果契约 v2 的迁移方案

**思路**：契约变更的核心是“生产者/消费者/UI/测试”四方同步。先兼容，再切换，最后收紧。

v2 schema：

```json
{
  "schema_version": 2,
  "run_id": "…",
  "finished_at": "…",
  "exit_status": 0,
  "summary": {
    "total": 10,
    "passed": 8,
    "failed": 1,
    "error": 1,
    "skipped": 0,
    "collection_errors": 0,
    "duration": 1.2
  },
  "tests": [
    {
      "nodeid": "tests/test_x.py::test_y",
      "name": "test_y",
      "outcome": "error",
      "phase": "setup",
      "duration": 0.01,
      "message": "…"
    }
  ]
}
```

不变量：

```text
total == passed + failed + error + skipped
len(tests) == total
逐项 outcome 计数 == summary 对应字段
```

兼容策略（推荐）：

- web 同时接受 v1 和 v2；
- v1（无 `schema_version`）按 v1 规则校验，`error=0`、`phase` 可选；
- v2 要求 `schema_version == 2`，按新不变量校验；
- `/api/status` 原样返回结果，UI 根据 `schema_version` 或字段存在性决定是否显示 error；
- 旧结果文件不会被新 web 误判为 invalid。

行为矩阵：

| 结果文件 | web 版本 | 行为 |
|---|---|---|
| v1 | 旧 web | 正常 |
| v1 | 新 web | 兼容读取，error 视为 0 |
| v2 | 旧 web | 拒绝（invalid），因为 outcome=error 不在枚举 |
| v2 | 新 web | 正常 |

迁移顺序：

1. **校验先行**：`_results_validation_error` 支持 v1/v2，先发版；此时生产者仍写 v1。
2. **生产者切换**：`ResultCollector` 写 v2，增加 `schema_version`、error、phase。
3. **UI 增强**：增加 error badge、筛选、统计。
4. **测试同步**：`test_result_plugin`、`test_web`、DOM harness、手工 payload。
5. **观察期**：保留 v1 兼容至少一个版本；确认没有旧文件后再收紧。

回滚方案：

- 环境变量 `LATC_RESULT_SCHEMA=1` 让 `ResultCollector` 临时写 v1；
- web 的兼容分支保留；
- 不改 `run_id` 语义。

风险与防线：

- **全站误红**：先在测试环境用新旧混合文件验证；
- **测试大规模修改**：用共享的 payload 工厂（`valid_payload` 支持 `schema_version` 参数），减少重复；
- **UI 误显示**：`outcomeBadge` 对未知 outcome 已有兜底（`?` + idle 样式），但仍应显式支持 error；
- **v1/v2 混用**：`schema_version` + `run_id` 双重校验；不要把 v1 文件当 v2 解析。

---

### D5. 写一份 PR 审查意见

**背景**：`PR_REVIEW_CASEBOOK.md` 案例 4 的模拟 Diff 删除了 `_execute` 中的 `results["summary"]["failed"] == 0` 条件，理由是“退出码 0 就应该通过”，并同步修改了 `test_execute_rejects_failed_summary_even_with_zero_exit`。

参考 review：

```markdown
## 结论：Request changes

这是一个 blocker 级别的假阳性风险：删除该条件后，pytest 退出码为 0、但结构化结果明确记录 failed 的运行会被标记为 passed。用户会看到绿色状态，但结果表里有失败用例。

### Blocker 1：`app/web.py` 的通过条件被削弱

删除 `results["summary"]["failed"] == 0` 后，`passed` 只依赖退出码、结果文件和 exit_status 一致性。以下场景会误判：

- 结果文件由旧版本/人工写入，`summary.failed > 0`，但 `exit_status == 0`；
- 结果收集器有 bug，漏写了退出码但写了 failed 明细；
- 进程被包装/替换，退出码不可信。

最小复现（基于现有测试工具）：

```python
state = execute_with_results(
    monkeypatch, tmp_path,
    payload=valid_payload(exit_status=0, outcomes=("failed",)),
    returncode=0,
)
# 修复前：status == "failed"
# 该 PR 后：status == "passed"
```

对应测试 `tests/test_web.py::test_execute_rejects_failed_summary_even_with_zero_exit` 正是这个契约。修改这条测试的期望结果是“让测试适配错误行为”，不是修复。

### Major 2：测试修改方向错误

PR 修改了该测试的断言，使其接受 passed。请恢复测试，并保留生产条件。如果作者认为“exit_status 与退出码一致就够了”，需要在 PR 描述中给出为什么 `summary.failed` 不可信的证据，而不是直接删除防线。

### Major 3：缺少反向回归

即使要调整语义，也应新增一个测试证明“存在 failed 明细时绝不显示 passed”。当前 PR 没有新增，反而删除了唯一防线。

### Minor 4：提示文案

如果删除条件后仍显示“运行成功”，`completionMessage` 会在 `status=passed` 时输出“测试完成，运行成功”，与结果表矛盾。UI 也需要同步，但这不是主要问题。

### 建议

1. 恢复 `results["summary"]["failed"] == 0`；
2. 恢复原测试，不要修改期望值；
3. 如果确实需要兼容某种特殊结果，增加显式的 `allow_failed_with_zero_exit` 配置，并默认关闭；
4. 补一条端到端测试：运行一个包含失败用例的 pytest 子进程，断言 web 状态不是 passed。

### 批准条件

满足 1–4 后可以重新审查。当前版本不应合并。
```

思考过程：

- 先找“这个改动会让哪个真实故障溜过去”，而不是先评价代码风格。
- 用现有测试工具构造最小复现，证明风险不是理论。
- 区分“改代码修复行为”和“改测试接受行为”；后者在没有充分理由时是危险信号。
- 结论必须与严重级别一致：blocker 存在时不能 Approve。

---

## 附录：参考代码验证记录

为避免“答案看起来对、实际跑不通”，以下片段已在 `git archive HEAD` 导出的**临时副本**中实际运行，仓库本身未修改。

| 片段 | 运行方式 | 结果 |
|---|---|---|
| B1（4 个非法记录用例） | 临时副本 `pytest` | 通过 |
| B2（5 个空白字符 + 零宽空格） | 临时副本 `pytest` | 6 项通过 |
| B3（超时异常 + 副作用） | 临时副本 `pytest` | 通过 |
| B5（未 drain + terminate 失败 + 第二次 poll 已退出） | 临时副本 `pytest`，使用项目真实 `FakeProcess`/`execute_with_process` | 通过 |
| B6（collection error 结果形状） | 临时副本 `pytester` | 通过 |
| B7（invalid 结果 DOM 断言） | 临时副本，真实 Chrome DOM harness | 通过 |
| 刷新轮询修复 + 回归 | 临时副本，修改 `loadBootstrap` 并加 DOM 检查 | 修复后通过；**未修复时失败**，失败项为 `refresh resumes polling` 与 `refresh toast` |

合计：B1/B2/B3/B5/B6 共 **13 passed**；B7 与刷新回归在真实浏览器中 **1 passed**。未修复 `loadBootstrap` 时，同一 DOM 测试会明确报出两个失败项，说明回归确实能抓住该缺陷，而不是“写了但没用”。
