# 优化落地记录

> 日期：2026-10-30
> 基线提交：`b24f358 fix(web): harden run lifecycle and status observability`
> 工作分支：`fix/false-positive-run-status`
> 状态：工作区已修改，未 commit、未 push

---

## 1. 仓库定位结论

对 `D:\练手练习\项目` 做了目录、Git 元数据和远端分支检查：

| 路径 | 是否 Git 仓库 | 结论 |
|---|---|---|
| `local-ai-test-center` | 否 | 旧快照，不能提供分支/提交历史 |
| `local-ai-test-center-ci` | 是 | 唯一真实仓库，文件时间更新 |

远端 `origin` 的 `main` 指向 `b24f358`，与本地一致；未发现其他 `local-ai-test-center*` 仓库或 worktree。因此本轮优化继续在 `local-ai-test-center-ci` 上进行。

---

## 2. 已实施的优化

### 2.1 结果 schema 单一事实源

新增 `app/results.py`，集中定义：

- `RESULT_OUTCOMES`：`passed`、`failed`、`error`、`skipped`
- `SUMMARY_COUNTS`：`total`、`passed`、`failed`、`errors`、`skipped`
- `build_results_payload()`：生产端统一构造结果 JSON
- `results_validation_error()` / `results_are_renderable()`：消费端统一校验

`app/result_plugin.py` 不再手写 payload，改调用 `build_results_payload()`；`app/web.py` 删除重复的常量和校验函数，改为从 `app/results.py` 导入。生产端和消费端现在共用同一份 schema。

### 2.2 ERROR 与 collection error 语义

- `ResultCollector` 把 call 阶段失败记为 `failed`，把 setup/teardown 阶段失败记为 `error`。
- 新增 `pytest_collectreport`，收集阶段失败单独记录。
- 结果摘要新增：
  - `summary.errors`：setup/teardown 错误数量
  - `summary.collection_errors`：收集阶段错误数量
- 不变量变为：

```text
summary.total = summary.passed + summary.failed + summary.errors + summary.skipped
```

- Web 通过判定新增两个条件：

```python
and results["summary"]["errors"] == 0
and results["summary"]["collection_errors"] == 0
```

- Web 终端输出分别提示“测试收集阶段失败”“执行错误（setup/teardown）”“存在失败用例”。
- 前端提示、统计卡片、结果徽章和筛选器都支持 `error` / `collection_errors`。

### 2.3 刷新恢复轮询

`web/app.js` 的 `loadBootstrap()` 在 `data.run.status === "running"` 时调用 `pollRun()`。用户刷新页面后不会再永久停在“正在执行”。

### 2.4 日志命令显示修复

`app/web.py` 的日志由：

```python
f"$ python {' '.join(command[2:])}"
```

改为：

```python
f"$ python {' '.join(command[1:])}"
```

显示结果从错误的 `$ python pytest ...` 变为实际的 `$ python -m pytest ...`；对应测试断言同步修正。

### 2.5 CI 强制 DOM 回归

`.github/workflows/tests.yml`：

- 设置 `LATC_REQUIRE_BROWSER=1`。
- 增加浏览器检查步骤。
- `tests/test_frontend_dom.py` 在该环境下找不到浏览器时 `pytest.fail`，不再静默 skip。
- 支持通过 `CHROME_BIN` 指定浏览器路径。

---

## 3. 契约变更

### 3.1 结果 JSON

| 字段 | 变更前 | 变更后 |
|---|---|---|
| `tests[].outcome` | `passed/failed/skipped` | `passed/failed/error/skipped` |
| `summary.failed` | 包含 setup/teardown 错误 | 只统计 call 阶段失败 |
| `summary.errors` | 不存在 | setup/teardown 错误数量 |
| `summary.collection_errors` | 不存在 | 收集阶段错误数量 |
| `summary.total` 不变量 | `passed + failed + skipped` | `passed + failed + errors + skipped` |

### 3.2 兼容性说明

旧版本写出的结果 JSON 如果缺少 `errors` 或 `collection_errors`，会被新版校验器判为 `invalid`。这是有意的严格校验：结果文件是每次运行重新生成的临时产物，不做跨版本兼容；如果未来需要保留历史报告，应增加 `schema_version` 和迁移逻辑。

---

## 4. 测试变更

新增或更新：

- `tests/test_web.py`
  - `test_execute_rejects_execution_errors_even_with_zero_exit`
  - `test_execute_rejects_collection_errors_even_with_zero_exit`
  - 非法 schema 用例新增 `missing-errors-count`、`negative-collection-errors`
  - 未知 outcome 从 `error` 改为 `timeout`
  - 日志命令断言改为 `$ python -m pytest --verbose`
- `tests/test_result_plugin.py`
  - setup/teardown 失败断言改为 `outcome == "error"`、`failed=0`、`errors=1`
  - 新增 `test_collection_error_is_counted_separately`
  - `run_with_results()` 现在会对每个真实 payload 调用共享校验器，形成生产端 → 消费端契约测试
- `tests/frontend/dom_check.js`
  - 新增 `error` outcome、执行错误、collection error、错误筛选断言
  - 新增刷新恢复轮询回归：bootstrap 返回 running，status 返回 passed
- `tests/test_frontend_dom.py`
  - 支持 `CHROME_BIN`
  - 支持 `LATC_REQUIRE_BROWSER=1` 强制要求浏览器

---

## 5. 验证记录

### 5.1 全量离线测试

```text
160 passed, 9 skipped, 13 warnings in 12.00s
```

收集总数为 169（原 164 + 新增 5 项参数化/用例）。

### 5.2 目标测试

```text
tests/test_result_plugin.py tests/test_web.py tests/test_frontend_dom.py
104 passed, 13 warnings in 12.65s
```

### 5.3 CI 浏览器要求模拟

```text
LATC_REQUIRE_BROWSER=1 python -m pytest tests/test_frontend_dom.py
1 passed
```

### 5.4 刷新回归反向验证

在临时副本中删除 `loadBootstrap()` 的 `pollRun()` 调用后运行 DOM 测试，结果失败：

```text
refresh resumes polling: true
refresh toast: 测试未通过：pytest 进程启动失败，请检查终端日志。
```

说明该回归确实能抓住“刷新后不恢复轮询”的缺陷，而不是写了不用。临时副本已删除，仓库未受影响。

### 5.5 静态检查

- `python -m compileall -q app tests`：通过
- `node --check web/app.js`、`node --check tests/frontend/dom_check.js`：通过
- `ruff check` 新文件 `app/results.py`：通过；其余报告项为改动前已有的规则告警（`TRY004`、`PLW1510`、`B023`、`PLR0402`、`UP028`），本轮未顺手重构。

### 5.6 Web 控制台端到端验证

启动真实服务并以离线套件跑完整流程：

```text
python -m app.web --no-browser --port 8799
POST /api/run {"suite": "offline"}
GET /api/status（轮询到结束）
```

结果：

```text
final status: passed
execution/result/output: completed valid complete
returncode: 0
summary: {'total': 169, 'passed': 160, 'failed': 0, 'errors': 0, 'skipped': 9, 'collection_errors': 0, 'duration': 11.882}
outcomes: ['passed', 'skipped']
output has command: True
output tail: ================ 160 passed, 9 skipped, 13 warnings in 12.21s =================
```

说明生产端写入的 JSON 能被消费端校验，Web 状态聚合、日志命令显示和最终通过判定在真实运行中一致。

### 5.7 未验证项

- GitHub Actions 尚未实际运行；工作流改动只能在本机模拟浏览器要求，真实矩阵结果需看仓库页面。
- 未跑真实 Ollama API；本轮改动不涉及客户端请求逻辑。

---

## 6. 本轮未实施的项

以下问题在分析报告中列出，但不在本次 Top 3 范围内：

- `RunManager.start()` 中 `thread.start()` 失败时状态回滚。
- `_collect_stdout()` 的宽 `except Exception` 收窄。
- 250,000 字符输出截断的可观察标记。
- `doctor.py` 测试。
- 真实 HTTP 超时/连接拒绝集成测试。
- 报告生成失败测试。

这些仍保留为后续改进项。

---

## 7. 文档基线说明

`PROJECT_WALKTHROUGH.md`、`TEST_CASE_MATRIX.md`、`LEARNING_EXERCISES*.md`、`PR_REVIEW_CASEBOOK.md`、`AI_TESTING_PROJECT_GUIDE.html` 均基于优化前的 `b24f358` 编写，用于讲解“当时为什么这样设计、问题在哪里”。本轮优化后：

- 结果 schema 已变化；
- collection error / ERROR 已有独立语义；
- 刷新轮询已修复；
- CI DOM 回归已强制。

阅读教材时，请把本文件作为差异说明。教材中的旧行为仍然有学习价值，但不应再被当作当前代码事实。
