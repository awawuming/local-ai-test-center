# 《local-ai-test-center 测试用例设计与覆盖矩阵》

> ⚠️ 版本提示（2026-10-30）：本文基于优化前的 `b24f358`。Top 3 优化已落地，结果 schema、ERROR/collection error 语义、刷新轮询和 CI 已变化，差异见 [OPTIMIZATION_CHANGELOG.md](OPTIMIZATION_CHANGELOG.md)。

> 基线：提交 `b24f358`，Python 3.14.4，pytest 9.2.0。
> 实测：`164 collected, 155 passed, 9 skipped`（离线）；真实 API `addition` 用例 `3 passed`。
> 本文所有“已有测试”都来自当前仓库真实代码；没有把 Mock 测试写成真实服务验证，也没有把未执行的真实 API 测试写成通过。

---

## 1. 先定义：这个项目里什么算 Unit / Integration / End-to-End

很多项目把“跑得快”当成“单元测试”，这是不准确的。本项目更合理的划分：

| 层次 | 判定标准 | 本项目中的例子 |
|---|---|---|
| 单元测试 | 不启动真实网络、子进程、浏览器；依赖全部被替换或只测纯函数 | `test_client.py`（Mock Session）、`test_config.py`、`test_response.py`、`test_validation.py`、`test_errors.py`、`test_web.py` 的 `build_pytest_command` 部分 |
| 集成测试 | 真实启动了一个外部组件，但范围仍受控 | `test_web.py` 的真实 socket HTTP 测试、`test_result_plugin.py`（真实 pytest 运行 + 插件）、`test_frontend_dom.py`（真实浏览器 DOM）、`test_api.py`（真实 Ollama） |
| 端到端测试 | 从用户入口一路走到最终可见结果，全链路无替身 | **当前没有全自动 E2E**。最接近的是手工打开网页选 `addition` 跑一次；`test_frontend_dom.py` 只驱动前端函数，不启动后端和 pytest |

重要结论：

- `test_web.py` 整体被标记为 `unit`，但它包含真实 HTTP server socket，严格说是**混合层次**。标记反映的是“无需外部服务”，不是“纯单元”。
- `test_result_plugin.py` 用 `pytester` 在临时目录真实运行 pytest，是**插件集成测试**。
- `test_api.py` 是**真实服务集成测试**，默认 skip，CI 不执行。
- 没有浏览器点击 → 后端 → pytest → 结果回显的自动化 E2E。这是当前测试体系最大的层次缺口。

---

## 2. 测试规模与分布

| 文件 | 收集数 | 层次 | 是否依赖外部环境 | 主要职责 |
|---|---:|---|---|---|
| `tests/test_api.py` | 9 | 集成（真实 Ollama） | 是，需 `--run-api` | HTTP 200、响应契约、回答质量 |
| `tests/test_client.py` | 7 | 单元 | 否 | 请求参数、URL、超时、代理、空白提示词 |
| `tests/test_config.py` | 17 | 单元 | 否 | 配置字段、用例数据、重复 id、规则非法 |
| `tests/test_errors.py` | 3 | 单元 | 否 | Timeout / ConnectionError / RequestException 翻译 |
| `tests/test_frontend_dom.py` | 1 | 集成（真实浏览器） | 需 Chrome/Edge，否则 skip | 状态渲染、toast、警告、轮询 |
| `tests/test_response.py` | 13 | 单元 | 否 | HTTP 状态码、JSON 顶层、字段类型、空白回答 |
| `tests/test_result_plugin.py` | 10 | 集成（真实 pytest） | 否 | setup/call/teardown/skip 聚合、空会话、UTF-8、耗时 |
| `tests/test_validation.py` | 16 | 单元 | 否 | 四种规则的通过与失败、非法规则 |
| `tests/test_web.py` | 88 | 混合（单元 + socket 集成 + 子进程替身） | 否 | 命令构建、API 校验、安全头、Host/Origin、进程回收、结果校验、DOM 契约 |
| **合计** | **164** | | | 离线 155 passed，API 9 skipped |

### Marker 使用

| Marker | 使用位置 | 作用 |
|---|---|---|
| `unit` | client/config/errors/response/validation/result_plugin/web/frontend_dom | 离线可跑 |
| `api` | `test_api.py` 整个模块 | `--run-api` 控制；`-m api` 可单独选 |
| `errors` | `test_errors.py` 整个模块 | 网页“异常处理”套件 |
| `response` | `test_response.py` 整个模块 | 网页“响应校验”套件 |
| `quality` | `test_validation.py`、`test_api.py::test_answer_quality` | 回答质量相关 |

注意：`unit` 不是“纯单元”的同义词；`api` 用例即使被 skip，仍然参与收集。

---

## 3. 十二个必查场景的覆盖矩阵

图例：

- ✅ 已有测试且断言充分
- 🟡 已有测试但只覆盖一部分
- ❌ 没有测试
- 类型：U=单元，I=集成，E2E=端到端
- 替身：Mock=全部替换；Fake=手写假对象；Real=真实组件

| # | 场景 | 覆盖 | 现有测试（nodeid） | 被测模块 | 类型 | 替身 | 实际断言了什么 | 缺口 |
|---|---|---|---|---|---|---|---|---|
| 1 | 正常请求 | ✅ | `test_client.py::test_chat_uses_configured_model_url_timeout_and_prompt`；`test_api.py::test_status_code` / `test_response_contract` / `test_answer_quality`；`test_web.py::test_execute_reads_matching_results_and_marks_passed` | client / api / web | U+I | Mock + Real | 请求方法/URL/超时/JSON 体；真实 HTTP 200；message.content 非空；规则通过；web 终态 passed | 真实 API 只覆盖 1 个 case 的实测；另外 2 个 case 本次未跑 |
| 2 | 空输入 | ✅ | `test_client.py::test_client_rejects_blank_prompt_before_request`（`""`/`"   "`/`None`）；`test_web.py::test_run_endpoint_rejects_invalid_request_body`（空 body）；`test_validation.py::test_blank_answer_is_reported`；`test_config.py` 的空 model/base_url/test_cases_file | client / web / validation / config | U | Mock/Fake | 请求前拒绝且 `session.request` 未被调用；HTTP 400；空白回答给出失败原因；配置非空 | 没有测试“prompt 只含 `　`/零宽字符”等 Unicode 空白 |
| 3 | 无效输入类型 | ✅ | `test_response.py::test_extract_answer_rejects_invalid_data`（content=2）；`test_config.py::test_invalid_config_is_explained`（bool/inf/空）；`test_web.py::test_run_endpoint_rejects_unhashable_suite`、`test_run_endpoint_rejects_non_object_json`、`test_invalid_web_selection_is_rejected`（case_ids=[1]）；`test_web.py::test_execute_rejects_invalid_structured_results` | response/config/web | U | Mock/Fake | 明确异常或 400；不进入请求/子进程；schema 拒绝 bool/NaN/Inf/负数/超大整数/未知 outcome | 没有测试 `str` 子类、`Decimal`、超长 model（201 字符） |
| 4 | HTTP 500 | 🟡 | `test_response.py::test_check_response_rejects_http_errors[500]`；`test_web.py::test_run_endpoint_reports_config_error` | client / web | U | Mock/Fake | 500 → `OllamaHTTPError` 且消息含状态码；web 配置错误 → HTTP 500 | 没有真实 HTTP 服务返回 500 的集成测试；没有测试 500 响应体里带 JSON 错误信息的情况（当前实现不看 body） |
| 5 | HTTP 超时 | 🟡 | `test_errors.py::test_transport_errors_are_converted[Timeout]` | client | U | Mock | `OllamaTimeoutError`，消息含“调用本地模型超时”，`__cause__` 是原异常 | 没有真实慢服务集成测试；没有验证 `timeout` 确实传给 socket；没有测试 `list_models` 的超时 |
| 6 | ConnectionError | 🟡 | `test_errors.py::test_transport_errors_are_converted[ConnectionError]` | client | U | Mock | `OllamaConnectionError`，消息含“无法连接本地 Ollama 服务”，`__cause__` | 没有“端口未监听”的真实连接拒绝测试；没有测试 `get_bootstrap` 把连接失败降级为 `ollama.online=false` |
| 7 | JSON 解析失败 | ✅ | `test_response.py::test_check_response_rejects_invalid_json`；`test_web.py::test_execute_handles_corrupt_results` | client / web | U | Mock/Fake | `OllamaResponseError` 含“不是有效 JSON”；web `result_status=invalid` 且 status failed | 没有测试“HTTP 200 + HTML 错误页”（会走 JSON 解析失败，逻辑已覆盖） |
| 8 | 响应缺少必要字段 | ✅ | `test_response.py::test_extract_answer_rejects_invalid_data`（6 种）；`test_web.py::test_execute_rejects_invalid_structured_results`（14 种 payload 变异） | client / web | U | Mock/Fake | message/content 缺失或类型错误 → 明确异常；结果缺字段/计数不一致 → invalid + status failed | 没有测试 `message` 是 dict 子类、`content` 是 `str` 子类等边缘类型 |
| 9 | content 为空字符串 | ✅ | `test_response.py` 的 `{"content": " \n"}` 用例；`test_validation.py::test_blank_answer_is_reported`；`test_api.py::test_response_contract` | client / validation / api | U+I | Mock+Real | strip 后空白 → `OllamaResponseError("模型回答为空白")`；validate_answer 返回“模型回答为空白” | 没有单独测试 `content=""`（等价类已由 `" \n"` 覆盖，但显式用例更直观） |
| 10 | 模型回答质量异常 | ✅ | `test_validation.py::test_invalid_answers_return_explanations`（6 种）；`test_api.py::test_answer_quality` | validation / api | U+I | 纯函数 + Real | 每种规则给出可读失败原因；真实回答必须满足该 case 的全部规则 | 没有测试“多条规则同时失败”的聚合；没有测试正则回溯性能；没有测试大小写/全半角差异 |
| 11 | 测试结果收集异常 | 🟡 | `test_result_plugin.py`（setup 失败、setup skip、call 失败、teardown 失败、call 失败后 teardown skip、混合结果、空会话、UTF-8、耗时累加）；`test_web.py::test_execute_*`（缺失/损坏/不可解码/过期/invalid） | plugin / web | I+U | 真实 pytest + FakeProcess | 逐项 outcome、计数、exit_status、耗时；web 对结果的分类与最终判定 | ❌ 没有自动化测试“收集期间写文件失败（磁盘只读/权限）”；❌ 没有测试 collection error（收集阶段语法错误）；❌ 没有测试 `pytest_sessionfinish` 自身抛异常 |
| 12 | HTML 报告生成异常 | 🟡 | `test_web.py::test_missing_report_returns_404`、`test_report_response_has_restrictive_security_headers` | web | U（socket） | Fake 文件 | 文件不存在 → 404；存在 → 200 + CSP/防嵌入头 + 字节一致 | ❌ 没有测试“pytest-html 生成报告失败/写权限不足”；❌ 没有测试一次真实运行后报告文件确实存在且可解析；❌ 没有测试报告被并发读取时写到一半的情况 |

### 额外场景（不在你列的 12 项内，但项目已覆盖）

| 场景 | 现有测试 | 价值 |
|---|---|---|
| 非 200 状态码 400/404/500 | `test_response.py::test_check_response_rejects_http_errors` | 防止把错误页当成功 |
| 非本地 Host | `test_web.py::test_non_local_host_is_rejected` | 防 DNS rebinding/外部访问 |
| 跨站 Origin | `test_web.py::test_cross_origin_post_is_rejected` | 防 CSRF |
| 同源 Origin | `test_web.py::test_same_origin_post_is_allowed` | 防止安全校验误杀正常请求 |
| 路径穿越 | `test_web.py::test_static_allowlist_serves_index_and_rejects_unknown_paths` | 白名单防止读任意文件 |
| 重复启动 | `test_web.py::test_run_endpoint_returns_conflict_when_busy`、`test_start_rejects_second_run` | 单任务约束 |
| 子进程启动失败 | `test_web.py::test_execute_handles_process_start_failure` | 不留下 running 假象 |
| 进程回收失败 | 多条 `test_execute_reaps_failed_*` | 退出码未知时不误判通过 |
| 结果与退出码不一致 | `test_web.py::test_execute_rejects_exit_status_mismatch` | 防伪造/错配结果 |
| 有 failed 但 exit 0 | `test_web.py::test_execute_rejects_failed_summary_even_with_zero_exit` | 防“假阳性通过” |
| 旧 run_id | `test_web.py::test_execute_rejects_results_from_previous_run` | 防旧结果污染 |
| 前端字段契约 | `test_web.py::test_frontend_declares_status_handling` | 粗粒度防字段改名 |
| 真实 DOM 渲染 | `test_frontend_dom.py::test_console_dom_status_and_toast_rendering` | 防“后端对、前端错” |

---

## 4. 现有测试的等价类与边界值分析

### 4.1 `timeout_seconds`

| 等价类/边界 | 值 | 现有覆盖 |
|---|---|---|
| 合法下界 | `1` | 代码允许，测试未显式覆盖 1 |
| 合法典型值 | `90`、`180` | `test_web.py` 90；`config.json` 180 |
| 合法上界 | `1800` | 代码允许，测试未显式覆盖 |
| 越界 | `0`、`1801` | 0 有测试；1801 无 |
| 非有限 | `NaN`、`Inf` | 都有测试（config/result） |
| 类型错误 | `True`、`"90"`、`None` | True 有测试；字符串/None 无 |
| 负数 | `-1` | result duration 有；timeout 无 |

**建议补**：`1`、`1800`、`1801`、`"90"`、`None` 的边界测试；一次参数化即可。

### 4.2 请求体长度

| 值 | 行为 | 现有覆盖 |
|---|---|---|
| `0` | 400“请求体为空或过大” | 有（空 body） |
| `1` | 允许进入 JSON 解析 | 无 |
| `16384` | 允许 | 无 |
| `16385` | 400 | 无 |
| 非数字 `Content-Length` | 400“无效的 Content-Length” | 无 |

**建议补**：16384/16385 边界；非数字长度；`Content-Length` 与实际 body 不符（客户端断开）。

### 4.3 model 名称

| 值 | 行为 | 现有覆盖 |
|---|---|---|
| `""` / `" "` | 400 | 空串有测试；纯空格无 |
| 200 字符 | 允许 | 无 |
| 201 字符 | 400 | 无 |
| 非字符串 | 400 | 无（`case_ids` 有非字符串测试） |

### 4.4 `case_ids`

| 值 | 行为 | 现有覆盖 |
|---|---|---|
| `[]` | 400 | 有 |
| `["unknown"]` | 400 | 有 |
| `["addition","addition"]` | 400 重复 | 有 |
| `[1]` | 400 类型 | 有 |
| `["addition"]` | 允许 | 有 |
| `[" addition "]` | 未知（不 strip） | 无 |

### 4.5 结果 schema 的边界

`test_web.py::INVALID_RESULT_CASES` 已覆盖 14 种变异，质量较高：

- 缺 `finished_at`、空 `run_id`；
- 缺 summary 字段、total 不等于分项和、tests 数量不等于 total、逐项统计不等于 summary；
- `NaN`、`Infinity`、负数、`10**400` 超大整数；
- bool 冒充计数、bool 冒充 exit_status；
- 未知 outcome、非字符串 message。

仍未覆盖：

- `finished_at` 是空字符串（有）但**不是合法时间格式**（没有）；
- `run_id` 是超长字符串（没有）；
- `tests` 是 tuple/生成器（JSON 里不可能，低价值）；
- 未知额外字段（应该允许，当前允许；没有显式测试）；
- `summary.total` 为 0 但 `tests` 非空（会被 len 检查拦住，逻辑覆盖）。

### 4.6 进程状态机的等价类

| 状态 | 覆盖测试 |
|---|---|
| 正常启动 + 正常读完 + 正常退出 | `test_execute_reads_matching_results_and_marks_passed` |
| 启动失败 | `test_execute_handles_process_start_failure` |
| stdout 读取失败（进程已退出） | `test_execute_marks_output_partial_when_stdout_read_fails` |
| stdout 读取失败（进程仍在跑） | `test_execute_terminates_still_running_process_after_stdout_failure` |
| wait 抛 OSError | `test_execute_does_not_pass_when_wait_raises` |
| poll 抛 OSError | `test_execute_reaps_failed_when_poll_raises` |
| terminate 超时 → kill 成功 | `test_execute_kills_after_terminate_timeout` |
| terminate 超时 → kill 超时 | `test_execute_reaps_failed_when_kill_times_out` |
| terminate 抛 OSError 但进程已退出 | `test_execute_recovers_when_terminate_fails_but_process_exited` |
| terminate + kill 都失败 | `test_execute_reaps_failed_when_terminate_and_kill_both_fail` |

这是当前测试最扎实的部分，直接对应“假阳性通过”这类历史缺陷。

---

## 5. Mock 测试设计方法（结合本项目）

### 5.1 为什么用 `Mock(spec=requests.Session)`

`tests/test_client.py:14`：

```python
session = Mock(spec=requests.Session)
```

`spec` 让 Mock 只暴露 Session 真实存在的属性，拼错方法名会立刻报错，而不是静默创建新属性。这是比裸 `Mock()` 更好的习惯。

### 5.2 响应替身要显式设置两个契约点

```python
response = Mock()
response.status_code = 200
response.json.return_value = {"message": {"content": "2"}}
```

`check_response` 只依赖 `status_code` 和 `json()`。如果测试只设置 `json()`，状态码会变成另一个 Mock 对象，`!= 200` 恒真，测试会以奇怪的方式失败。

### 5.3 异常用 `side_effect`，并断言 `__cause__`

`tests/test_errors.py:42-48`：

```python
session.request.side_effect = transport_error
...
with pytest.raises(expected_error, match=message) as caught:
    client.send_prompt("测试提示词")
assert caught.value.__cause__ is transport_error
```

断言 `__cause__` 的价值：确保异常链没有在翻译过程中丢失，排障时还能看到原始 `requests` 异常。

### 5.4 拒绝类测试要断言“没有副作用”

`tests/test_client.py:47-52`：

```python
with pytest.raises(ValueError, match="提示词必须是非空字符串"):
    client.send_prompt(prompt)
session.request.assert_not_called()
```

只断言抛错不够，必须证明“没有发请求”。同样，web 参数错误测试会断言 `manager.calls == []`，证明没有启动子进程。

### 5.5 手写 Fake 比万能 Mock 更适合状态机

`tests/test_web.py:128` 的 `FakeProcess` 用 `wait_sequence`、`running`、`poll_error`、`terminate_error`、`kill_error` 精确编排每条路径。它比 `Mock` 更可读，也更容易断言“terminate 被调用了几次、wait 的 timeout 是多少”。

### 5.6 用 `pytester` 测插件

`tests/test_result_plugin.py:16-28`：

```python
def run_with_results(pytester, source):
    output = pytester.path / "results.json"
    test_path = pytester.makepyfile(source)
    result = pytester.runpytest(
        "-o", "addopts=",
        "-p", "app.result_plugin",
        f"--results-json={output}",
        str(test_path),
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    return result, payload
```

关键点：

- `-o addopts=` 清空项目 `pytest.ini` 的 `--html`，避免污染临时目录；
- 显式 `-p app.result_plugin`，因为临时目录不会自动加载项目插件；
- 用真实 pytest 运行来验证 hook 行为，而不是直接调用 hook 函数（除了耗时累加那一个白盒测试）。

### 5.7 用 monkeypatch 替换模块级常量

`tests/test_web.py:566-567`：

```python
monkeypatch.setattr(web.subprocess, "Popen", lambda *args, **kwargs: process)
monkeypatch.setattr(web, "RESULTS_PATH", results_path)
```

比修改全局变量安全，测试结束自动恢复。

### 5.8 DOM 测试的替身策略

`tests/frontend/dom_check.js` 在加载 `app.js` 前把 `window.fetch` 替换成永不 resolve 的 Promise，防止 `loadBootstrap()` 自动跑起来；然后直接调用 `renderRun()`、`completionMessage()`、`showToast()`、`pollRun()`。结果写进 `<pre id="dom-test-result">`，由 pytest 用正则提取。

这不是“Mock 掉前端”，而是“隔离网络、保留真实 DOM 和真实渲染逻辑”。

---

## 6. 真实 Ollama 测试设计

### 6.1 显式 opt-in

`tests/conftest.py:55-59`：没有 `--run-api` 就给 `api` 用例加 skip。理由：

- CI 没有 Ollama；
- 本地模型可能未下载；
- 真实请求耗时且消耗资源；
- 默认测试必须“克隆即可跑”。

### 6.2 一次请求，三项断言

每个 case 的三个测试共享 `api_response`：

1. `test_status_code`：HTTP 层；
2. `test_response_contract`：JSON/字段层；
3. `test_answer_quality`：业务规则层。

这样失败信息能定位到层次：

- 500 → 服务/模型问题；
- 200 但 `message.content` 缺失 → 响应契约变化；
- 结构对但规则失败 → 模型没遵守提示词。

### 6.3 通过 `format: "json"` 降低随机性

`tests/conftest.py:91-99` 对含 `json_object` 规则的 case 传 `response_format="json"`。Ollama 会约束输出为 JSON，减少 Markdown 围栏导致的假失败。这是提交 `1a05251` 的核心修复。

### 6.4 真实的 flaky 风险

即使有 JSON 模式，真实模型仍可能：

- 超时（模型首次加载很慢）；
- 输出同义但不同字面（关键词规则可能误判）；
- 受温度/采样影响；
- 模型未安装或版本变化。

项目的应对是：显式 opt-in、可覆盖超时、规则尽量宽松、失败信息包含实际回答。**没有自动重试**，这是正确的：重试会掩盖不稳定，而不是解决它。

### 6.5 本次实际验证

```text
python -m pytest --run-api --model deepseek-r1:8b --case-id addition -m api
→ 3 passed, 161 deselected, 67.56s
```

这只证明 `addition` 在当前模型/机器上通过，**不能**外推为“所有 case 在所有模型上都通过”。`capital` 和 `json_format` 本次没有执行。

---

## 7. 断言设计建议

### 7.1 异常断言

推荐三段式：

```python
with pytest.raises(OllamaTimeoutError, match="调用本地模型超时") as caught:
    client.send_prompt("...")
assert caught.value.__cause__ is original_error
```

- 类型：证明翻译到了正确层级；
- `match`：证明消息对用户可读且包含关键信息；
- `__cause__`：证明原始异常没有丢。

### 7.2 返回值断言

- 纯函数：直接比较完整结构（`extract_answer(...) == "2"`）。
- 有副作用的函数：同时断言返回值和调用参数（`session.request.call_args`）。
- 状态机：断言所有相关字段，不只断言 `status`。例如通过场景要同时断言 `execution_status`、`result_status`、`output_status`、`returncode`。

### 7.3 不要只断言“没抛异常”

```python
client.send_prompt("x")  # 没有断言
```

这种测试只能发现崩溃，不能发现行为错误。至少断言请求参数或状态变化。

### 7.4 不要断言实现细节过度

`test_execute_reads_matching_results_and_marks_passed` 断言了 `"$ python pytest --verbose"`，这实际上把**显示 bug**固化成了契约（见 `PR_REVIEW_CASEBOOK.md` 案例 3）。显示格式可以测，但应该测“包含可读命令”，而不是精确复现一个丢参数的字符串。

### 7.5 安全测试要同时测“拒绝”和“放行”

只测 `test_cross_origin_post_is_rejected` 不够，还要有 `test_same_origin_post_is_allowed`，否则一个“永远拒绝”的实现也能通过安全测试。

---

## 8. FAILED / ERROR / PASSED 状态定义建议

### 8.1 当前真实行为

| 层次 | 状态 | 当前定义 |
|---|---|---|
| pytest 终端 | PASSED | call 阶段断言通过 |
| pytest 终端 | FAILED | call 阶段断言失败 |
| pytest 终端 | ERROR | setup/teardown/collection 阶段异常 |
| pytest 终端 | SKIPPED | 显式 skip 或 marker skip |
| `ResultCollector` | `passed` / `failed` / `skipped` | **没有 error**；setup/teardown 的 failed 报告归入 `failed` |
| web 快照 | `status` | `idle` / `running` / `passed` / `failed` |
| web 快照 | `execution_status` | `completed` / `start_failed` / `reap_failed` |
| web 快照 | `result_status` | `valid` / `missing` / `unreadable` / `invalid` / `stale` |
| web 快照 | `output_status` | `complete` / `partial` / `failed` |

### 8.2 当前定义带来的问题

1. **ERROR 不可见**。setup 失败、teardown 失败、fixture 异常在 UI 上都显示“失败”，和断言失败混在一起。对于测试工程，这两类问题的修复方向完全不同：
   - FAILED：被测代码行为不对；
   - ERROR：测试环境/夹具/导入/收集坏了。
2. **collection error 会显示误导性提示**。实测：临时目录里放一个语法错误的测试文件，`pytest` 退出码 2，`ResultCollector` 写出 `total=0, failed=0, tests=[]`。web 校验认为 schema 合法，最终 `status=failed`，但 `executionHint` 因为没有 failed 明细而显示“运行完成，但存在失败用例”，与实际“一个用例都没收集到”矛盾。
3. **`status=passed` 的语义很强**，但不是“所有测试都 passed”：skipped 也算通过。这是合理的，但必须在 UI/文档中明确。

### 8.3 建议的定义

**方案 A（最小改动，推荐先做）**：保留三种 outcome，但增加运行级字段：

```json
{
  "summary": {
    "total": 10,
    "passed": 8,
    "failed": 1,
    "skipped": 1,
    "errors": 1,
    "collection_errors": 0
  }
}
```

- `errors` 统计 `report.when in {"setup","teardown"} and report.failed`；
- `collection_errors` 在 `pytest_collectreport` 里统计；
- 不改变现有 `failed` 的含义（仍包含 error），只增加可解释性；
- UI 在失败提示中优先展示 error/collection 信息；
- 向后兼容：web 校验对新增字段可以选填。

**方案 B（更彻底）**：把 outcome 扩展为 `passed/failed/error/skipped`：

- `ResultCollector` 根据 `when` 和 `outcome` 映射；
- `_results_validation_error` 枚举增加 `error`；
- `INVALID_RESULT_CASES` 里 “unknown-outcome: error” 这条测试要改成别的未知值；
- 前端 `outcomeBadge` 增加 error 样式；
- `summary` 增加 `errors`，`total == passed + failed + error + skipped`；
- 所有手工构造 payload 的测试要同步。

**方案 C（不推荐）**：只改 UI 文案，不改数据。治标不治本，后续很难做统计。

### 8.4 PASSED 的判定建议

当前六个条件已经很好。建议再补两条：

1. `results["run_id"] == run_id` 已经由 `_load_results` 保证，可在 `passed` 条件里显式写出，形成“自解释”；
2. 明确 `skipped` 是否允许：当前允许。若某类 skip 代表“关键环境缺失”，应单独标记为 `environment_skipped`，不要让整轮绿灯掩盖。

---

## 9. 测试遗漏与风险清单（按优先级）

### P0：可能导致错误结论

| 风险 | 现状 | 建议 |
|---|---|---|
| 插件输出与 web 校验契约漂移 | 两边各自实现，**没有交叉测试**；本次手工验证当前一致（`_results_validation_error(real_payload) is None`） | 增加测试：用 `pytester` 生成真实 payload，再调用 `web._results_validation_error`，断言 `None` |
| collection error 提示错误 | 实测 exit 2 + total 0，UI 提示“存在失败用例” | 增加运行级 collection 状态；补 DOM 测试 |
| 页面刷新后不恢复轮询 | `loadBootstrap` 不调用 `pollRun` | 前端修复 + DOM 测试（fetch 依次返回 running → passed） |
| 真实 API 只验证了 1 个 case | 本次只跑 `addition` | 发布前在目标模型上跑全部 3 个 case，并记录模型版本 |

### P1：覆盖明显不足

| 风险 | 建议 |
|---|---|
| 没有真实 HTTP server 超时测试 | 起一个故意 sleep 的本地 socket server，验证 timeout 翻译 |
| 没有报告生成失败测试 | monkeypatch pytest-html 写文件失败，验证 web 的 404/500 与提示 |
| 没有 `doctor.py` 测试 | 当前分支无 `test_doctor.py`；补配置错误、模型缺失、Ollama 不可达三类 |
| 没有插件写文件失败测试 | `results-json` 指向只读目录，验证 sessionfinish 异常不会让 web 卡死 |
| 代理绕过只测了属性 | `test_client_disables_environment_proxy` 只断言 `trust_env is False`；增加带 `HTTP_PROXY` 的集成测试或至少断言 `session.request` 行为 |
| 前端只测了渲染，不测启动/刷新 | 补 `startRun` 失败、409 忙、刷新恢复轮询 |

### P2：健壮性与可维护性

| 风险 | 建议 |
|---|---|
| `test_web.py` 1232 行，职责过多 | 拆成 `test_web_command.py`、`test_web_http.py`、`test_run_manager.py` |
| 大量测试直接改 `manager._state` | 提供测试专用构造器或工厂，减少白盒耦合 |
| `test_frontend_declares_status_handling` 字符串 grep | 保留作快速烟雾测试，但不要替代 DOM 行为测试 |
| 输出截断 250000 字符没有标记 | `output_status` 增加 `truncated` 或在日志末尾追加提示 |
| README 测试数量过期 | 文档更新或 CI 校验（见 PR 案例 3） |

---

## 10. 推荐的测试优先级

如果只能再补 5 个测试，按顺序：

1. **插件 → web 校验的交叉契约测试**（P0，防全站误红/误绿）。
2. **collection error 的端到端状态测试**（P0，防误导提示）。
3. **刷新恢复轮询的 DOM 测试**（P0，防“看似卡死”）。
4. **真实 HTTP 超时集成测试**（P1，验证 timeout 真的生效）。
5. **报告生成失败测试**（P1，验证 404/500 与错误信息）。

每个新测试都应能回答：“它能发现哪种真实故障？没有它，哪个 bug 会溜过去？”
