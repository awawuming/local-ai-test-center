"use strict";

const state = {
  bootstrap: null,
  running: false,
  runId: null,
  results: [],
  output: "",
  pollTimer: null,
  toastTimer: null,
};

const $ = (id) => document.getElementById(id);
const elements = {
  form: $("test-form"),
  refresh: $("refresh-button"),
  model: $("model-select"),
  timeout: $("timeout-input"),
  caseList: $("case-list"),
  caseCount: $("case-count"),
  selectAll: $("select-all-button"),
  casesFieldset: document.querySelector(".cases-fieldset"),
  run: $("run-button"),
  runLabel: $("run-button-label"),
  status: $("run-status"),
  currentTask: $("current-task"),
  elapsed: $("run-elapsed"),
  progress: $("progress-track"),
  terminal: $("terminal-output"),
  copyLog: $("copy-log-button"),
  hint: $("execution-hint"),
  report: $("report-link"),
  resultsBody: $("results-body"),
  resultsEmpty: $("results-empty"),
  resultsCount: $("results-count"),
  resultFilter: $("result-filter"),
  logWarning: $("log-warning"),
  toast: $("toast"),
};

const suiteLabels = {
  all: "完整测试 · 单元与真实模型",
  offline: "快速离线测试",
  api: "真实 Ollama API 测试",
  errors: "异常处理模拟测试",
  response: "响应结构与边界测试",
};

const runStatus = {
  idle: { label: "等待运行", symbol: "○", hint: "准备就绪，等待你的指令" },
  running: { label: "正在执行", symbol: "◌", hint: "pytest 正在运行，请保持此窗口开启" },
  passed: { label: "运行成功", symbol: "✓", hint: "运行完成，结构化结果校验通过" },
  failed: { label: "存在问题", symbol: "×", hint: "运行完成，请检查失败明细或终端日志" },
};

const resultStatusHints = {
  missing: "本次运行未生成结构化结果文件，无法展示逐项结果。",
  invalid: "结构化结果格式无效或内容相互矛盾，无法展示逐项结果。",
  stale: "结构化结果不属于本次运行，已忽略。",
  unreadable: "结构化结果文件无法读取，请检查文件权限或编码。",
};

const executionStatusHints = {
  start_failed: "pytest 进程启动失败，请检查终端日志。",
  reap_failed: "测试进程无法确认结束，退出码未知，请查看终端日志。",
};

const outputStatusWarnings = {
  partial: "控制台日志采集不完整，部分输出可能缺失。",
  failed: "未能采集到测试输出。",
};

function executionHint(run, meta, resultHint) {
  if (run.status === "running" || run.status === "idle") return meta.hint;
  if (run.status === "failed") {
    if (run.execution_status === "start_failed") return executionStatusHints.start_failed;
    if (run.execution_status === "reap_failed" || run.returncode === null || run.returncode === undefined) {
      return executionStatusHints.reap_failed;
    }
    const summary = run.results && run.results.summary;
    if (summary && summary.collection_errors > 0) {
      return "测试收集失败：存在无法导入的测试文件，请查看终端日志。";
    }
    if (summary && summary.errors > 0) {
      return "存在执行错误：部分用例在 setup/teardown 阶段失败，请查看结果明细。";
    }
    if (resultHint) return resultHint;
    return "运行完成，但存在失败用例，请查看结果明细与终端日志。";
  }
  return meta.hint;
}

function logWarning(run) {
  if (run.status === "running" || run.status === "idle") return "";
  return outputStatusWarnings[run.output_status] || "";
}

function completionMessage(run) {
  if (run.status === "passed") {
    if (run.output_status === "partial") return "测试通过，但日志采集不完整。";
    if (run.output_status === "failed") return "测试通过，但未能采集到测试输出。";
    return "测试完成，运行成功。";
  }
  const meta = runStatus[run.status] || runStatus.idle;
  const hint = executionHint(run, meta, resultStatusHints[run.result_status] || "");
  const warning = logWarning(run);
  const missingLog = warning && run.execution_status !== "start_failed" ? ` ${warning}` : "";
  return `测试未通过：${hint}${missingLog}`;
}

function showToast(message) {
  clearTimeout(state.toastTimer);
  elements.toast.textContent = message;
  elements.toast.hidden = false;
  state.toastTimer = setTimeout(() => { elements.toast.hidden = true; }, 4200);
}

async function request(url, options = {}) {
  const response = await fetch(url, options);
  const contentType = response.headers.get("Content-Type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : { error: await response.text() };
  if (!response.ok) throw new Error(data.error || `请求失败（HTTP ${response.status}）`);
  return data;
}

function selectedSuite() {
  return document.querySelector('input[name="suite"]:checked').value;
}

function usesRealApi() {
  return ["all", "api"].includes(selectedSuite());
}

function selectedCases() {
  return [...elements.caseList.querySelectorAll('input[type="checkbox"]:checked')]
    .map((input) => input.value);
}

function updateCaseCount() {
  const selected = selectedCases().length;
  const total = state.bootstrap ? state.bootstrap.cases.length : 0;
  elements.caseCount.textContent = `已选择 ${selected} / ${total} 组提示词，每组执行 3 项检查`;
  elements.selectAll.textContent = selected === total && total > 0 ? "清空" : "全选";
}

function updateControls() {
  const enabled = usesRealApi() && !state.running;
  elements.model.disabled = !enabled;
  elements.timeout.disabled = !enabled;
  elements.caseList.querySelectorAll("input").forEach((input) => { input.disabled = !enabled; });
  elements.selectAll.disabled = !enabled;
  elements.casesFieldset.classList.toggle("is-disabled", !usesRealApi());
  document.querySelectorAll('input[name="suite"]').forEach((input) => { input.disabled = state.running; });
  elements.run.disabled = state.running || !state.bootstrap;
  elements.run.classList.toggle("is-running", state.running);
  elements.runLabel.textContent = state.running ? "测试执行中" : "开始测试";
  elements.refresh.disabled = state.running;
}

function renderModels() {
  const { config, ollama } = state.bootstrap;
  const models = [...ollama.models];
  if (!models.includes(config.model)) models.unshift(config.model);
  elements.model.replaceChildren();
  models.forEach((model) => {
    const option = document.createElement("option");
    option.value = model;
    option.textContent = model === config.model && !ollama.models.includes(model)
      ? `${model}（配置默认，未在清单中）` : model;
    option.selected = model === config.model;
    elements.model.append(option);
  });
  elements.timeout.value = config.timeout_seconds;

  const status = $("sidebar-status");
  const icon = document.querySelector(".service-icon");
  icon.classList.toggle("online", ollama.online);
  icon.classList.toggle("offline", !ollama.online);
  status.textContent = ollama.online ? "服务连接正常" : "服务连接失败";
  $("sidebar-url").textContent = config.base_url.replace(/^https?:\/\//, "");
  $("model-count").textContent = ollama.online
    ? `${ollama.models.length} 个本地模型可用`
    : (ollama.error || "请检查 Ollama 是否启动");
}

function renderCases() {
  elements.caseList.replaceChildren();
  state.bootstrap.cases.forEach((testCase) => {
    const label = document.createElement("label");
    label.className = "case-item";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.value = testCase.id;
    checkbox.checked = true;
    checkbox.addEventListener("change", updateCaseCount);

    const content = document.createElement("span");
    const title = document.createElement("span");
    title.className = "case-title";
    const name = document.createElement("strong");
    name.textContent = testCase.id;
    const tags = document.createElement("span");
    tags.className = "rule-tags";
    testCase.rules.forEach((rule) => {
      const tag = document.createElement("span");
      tag.className = "rule-tag";
      tag.textContent = rule;
      tags.append(tag);
    });
    title.append(name, tags);
    const prompt = document.createElement("span");
    prompt.className = "case-prompt";
    prompt.textContent = testCase.prompt;
    prompt.title = testCase.prompt;
    content.append(title, prompt);
    label.append(checkbox, content);
    elements.caseList.append(label);
  });
  updateCaseCount();
}

function resetStats(skipText = "测试正在执行", failedText = "结果将在运行后更新") {
  ["stat-total", "stat-rate", "stat-passed", "stat-duration"].forEach((id) => { $(id).textContent = "—"; });
  $("stat-skipped").textContent = skipText;
  $("stat-failed").textContent = failedText;
}

function clearResultsView(title, detail) {
  state.results = [];
  elements.resultsBody.replaceChildren();
  elements.resultsCount.textContent = "0 ITEMS";
  elements.resultsEmpty.hidden = false;
  elements.resultsEmpty.querySelector("strong").textContent = title;
  elements.resultsEmpty.querySelector("p").textContent = detail;
}

function renderStats(summary, elapsed) {
  if (!summary) return;
  const rate = summary.total > 0 ? Math.round((summary.passed / summary.total) * 100) : 0;
  $("stat-total").textContent = summary.total;
  $("stat-rate").textContent = `${rate}%`;
  $("stat-passed").textContent = summary.passed;
  $("stat-duration").textContent = `${Number(elapsed || summary.duration).toFixed(2)}s`;
  $("stat-skipped").textContent = `${summary.skipped} 项跳过`;
  const issueParts = [`${summary.failed} 项失败`];
  if (summary.errors) issueParts.push(`${summary.errors} 项错误`);
  if (summary.collection_errors) issueParts.push(`${summary.collection_errors} 项收集错误`);
  $("stat-failed").textContent = issueParts.join(" · ");
}

function outcomeBadge(outcome) {
  const meta = {
    passed: { label: "通过", symbol: "✓", className: "status-passed" },
    failed: { label: "失败", symbol: "×", className: "status-failed" },
    error: { label: "错误", symbol: "!", className: "status-failed" },
    skipped: { label: "跳过", symbol: "–", className: "status-idle" },
  }[outcome] || { label: outcome, symbol: "?", className: "status-idle" };
  const badge = document.createElement("span");
  badge.className = `status-pill ${meta.className}`;
  const symbol = document.createElement("span");
  symbol.className = "status-symbol";
  symbol.textContent = meta.symbol;
  const label = document.createElement("span");
  label.textContent = meta.label;
  badge.append(symbol, label);
  return badge;
}

function renderResults() {
  const filter = elements.resultFilter.value;
  const tests = state.results.filter((test) => filter === "all" || test.outcome === filter);
  elements.resultsBody.replaceChildren();
  tests.forEach((test) => {
    const row = document.createElement("tr");
    const statusCell = document.createElement("td");
    statusCell.append(outcomeBadge(test.outcome));
    const nameCell = document.createElement("td");
    nameCell.className = "test-name";
    nameCell.textContent = test.name;
    nameCell.title = test.nodeid;
    const durationCell = document.createElement("td");
    durationCell.className = "test-duration";
    durationCell.textContent = `${test.duration.toFixed(3)} s`;
    const detailCell = document.createElement("td");
    if (test.message) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "查看原因";
      const message = document.createElement("pre");
      message.textContent = test.message;
      details.append(summary, message);
      detailCell.append(details);
    } else {
      detailCell.textContent = "—";
    }
    row.append(statusCell, nameCell, durationCell, detailCell);
    elements.resultsBody.append(row);
  });
  elements.resultsCount.textContent = `${tests.length} ITEMS`;
  elements.resultsEmpty.hidden = tests.length > 0;
  if (tests.length === 0 && state.results.length > 0) {
    elements.resultsEmpty.querySelector("strong").textContent = "当前筛选没有结果";
    elements.resultsEmpty.querySelector("p").textContent = "尝试切换上方的结果筛选条件。";
  } else if (tests.length === 0) {
    elements.resultsEmpty.querySelector("strong").textContent = "没有测试结果";
    elements.resultsEmpty.querySelector("p").textContent = "本次运行没有收集到可展示的测试项。";
  }
}

function renderRun(run) {
  const meta = runStatus[run.status] || runStatus.idle;
  state.running = run.status === "running";
  elements.status.className = `status-pill status-${run.status}`;
  elements.status.replaceChildren();
  const symbol = document.createElement("span");
  symbol.className = "status-symbol";
  symbol.textContent = meta.symbol;
  const label = document.createElement("span");
  label.textContent = meta.label;
  elements.status.append(symbol, label);
  elements.progress.hidden = !state.running;
  elements.elapsed.textContent = `${Number(run.elapsed || 0).toFixed(1)} s`;
  elements.currentTask.textContent = run.status === "idle"
    ? "尚未启动测试" : (suiteLabels[run.suite] || "pytest 测试任务");
  elements.hint.replaceChildren();
  const dot = document.createElement("span");
  dot.className = `hint-dot ${run.status}`;
  const resultHint = resultStatusHints[run.result_status] || "";
  const hintText = executionHint(run, meta, resultHint);
  elements.hint.append(dot, document.createTextNode(` ${hintText}`));

  const warning = logWarning(run);
  if (warning) {
    elements.logWarning.textContent = warning;
    elements.logWarning.hidden = false;
  } else {
    elements.logWarning.textContent = "";
    elements.logWarning.hidden = true;
  }

  if (run.run_id && run.run_id !== state.runId) {
    state.runId = run.run_id;
    elements.report.hidden = true;
    clearResultsView("测试正在执行", "逐项结果将在运行结束后显示。");
    resetStats();
  }

  if (run.output && run.output !== state.output) {
    const nearBottom = elements.terminal.scrollHeight - elements.terminal.scrollTop - elements.terminal.clientHeight < 60;
    state.output = run.output;
    elements.terminal.textContent = run.output;
    if (nearBottom || state.running) elements.terminal.scrollTop = elements.terminal.scrollHeight;
  }
  if (run.result_status === "valid" && run.results) {
    state.results = run.results.tests || [];
    renderStats(run.results.summary, run.elapsed);
    renderResults();
    elements.report.hidden = false;
  } else if (run.status === "idle") {
    clearResultsView("还没有测试结果", "完成一次运行后，这里会展示每个用例的状态、耗时与失败原因。");
    resetStats("等待首次运行", "结果将在运行后更新");
  } else if (run.status === "failed") {
    clearResultsView(
      "结构化结果不可用",
      resultHint || "本次运行没有可用的结构化结果，请查看终端日志。"
    );
    resetStats("结构化结果不可用", "请查看终端日志");
  }
  updateControls();
}

async function loadBootstrap() {
  elements.refresh.disabled = true;
  try {
    const data = await request("/api/bootstrap");
    state.bootstrap = data;
    renderModels();
    renderCases();
    renderRun(data.run);
    if (data.run && data.run.status === "running") pollRun();
  } catch (error) {
    showToast(`控制台初始化失败：${error.message}`);
    $("sidebar-status").textContent = "配置读取失败";
  } finally {
    updateControls();
    if (!state.running) elements.refresh.disabled = false;
  }
}

async function pollRun() {
  clearTimeout(state.pollTimer);
  try {
    const run = await request("/api/status");
    const wasRunning = state.running;
    renderRun(run);
    if (run.status === "running") {
      state.pollTimer = setTimeout(pollRun, 700);
    } else if (wasRunning) {
      showToast(completionMessage(run));
    }
  } catch (error) {
    showToast(`状态刷新失败：${error.message}，将自动重试。`);
    state.pollTimer = setTimeout(pollRun, 1800);
  }
}

async function startRun(event) {
  event.preventDefault();
  if (state.running || !state.bootstrap) return;
  const suite = selectedSuite();
  const caseIds = selectedCases();
  if (usesRealApi() && caseIds.length === 0) {
    showToast("真实 API 测试至少需要选择一组提示词。");
    return;
  }
  state.runId = null;
  state.output = "";
  elements.report.hidden = true;
  elements.terminal.textContent = "正在启动 pytest…\n";
  clearResultsView("测试正在执行", "逐项结果将在运行结束后显示。");
  resetStats();
  state.running = true;
  elements.currentTask.textContent = suiteLabels[suite];
  updateControls();
  try {
    const run = await request("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        suite,
        model: elements.model.value,
        timeout_seconds: Number(elements.timeout.value),
        case_ids: caseIds,
      }),
    });
    renderRun(run);
    pollRun();
  } catch (error) {
    state.running = false;
    updateControls();
    showToast(`无法启动测试：${error.message}`);
  }
}

elements.form.addEventListener("submit", startRun);
elements.refresh.addEventListener("click", loadBootstrap);
elements.resultFilter.addEventListener("change", renderResults);
document.querySelectorAll('input[name="suite"]').forEach((input) => {
  input.addEventListener("change", () => {
    elements.currentTask.textContent = suiteLabels[selectedSuite()];
    updateControls();
  });
});
elements.selectAll.addEventListener("click", () => {
  const shouldSelect = selectedCases().length !== state.bootstrap.cases.length;
  elements.caseList.querySelectorAll('input[type="checkbox"]').forEach((input) => { input.checked = shouldSelect; });
  updateCaseCount();
});
elements.copyLog.addEventListener("click", async () => {
  const text = state.output || elements.terminal.textContent;
  try {
    await navigator.clipboard.writeText(text);
    showToast("日志已复制到剪贴板。");
  } catch {
    showToast("浏览器未允许复制，请在日志区域手动选择复制。");
  }
});

loadBootstrap();
