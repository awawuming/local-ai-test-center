/* Real-DOM checks for the console run-status rendering.
 *
 * Loaded after app.js (defer order) from a patched copy of web/index.html.
 * fetch is stubbed to a never-resolving promise so app.js stays idle until
 * these checks drive renderRun()/completionMessage()/showToast() directly.
 * Results are serialised into #dom-test-result for the pytest wrapper.
 */
(async function () {
  "use strict";

  const results = [];

  function check(name, condition, detail) {
    results.push({
      name: name,
      pass: Boolean(condition),
      detail: detail === undefined ? "" : String(detail),
    });
  }

  function hintText() {
    return document.getElementById("execution-hint").textContent.trim();
  }

  function rows() {
    return document.querySelectorAll("#results-body tr").length;
  }

  function emptyTitle() {
    return document.querySelector("#results-empty strong").textContent;
  }

  function validResults(failed) {
    const tests = failed
      ? [
          { outcome: "passed", name: "test_ok", nodeid: "tests/test_demo.py::test_ok", duration: 0.05, message: "" },
          { outcome: "failed", name: "test_bad", nodeid: "tests/test_demo.py::test_bad", duration: 0.06, message: "assert failed" },
        ]
      : [
          { outcome: "passed", name: "test_ok", nodeid: "tests/test_demo.py::test_ok", duration: 0.05, message: "" },
          { outcome: "passed", name: "test_ok2", nodeid: "tests/test_demo.py::test_ok2", duration: 0.06, message: "" },
        ];
    return {
      summary: {
        total: 2,
        passed: failed ? 1 : 2,
        failed: failed ? 1 : 0,
        errors: 0,
        skipped: 0,
        collection_errors: 0,
        duration: 0.11,
      },
      tests: tests,
    };
  }

  function resultsWithError() {
    return {
      summary: {
        total: 2,
        passed: 1,
        failed: 0,
        errors: 1,
        skipped: 0,
        collection_errors: 0,
        duration: 0.11,
      },
      tests: [
        { outcome: "passed", name: "test_ok", nodeid: "tests/test_demo.py::test_ok", duration: 0.05, message: "" },
        { outcome: "error", name: "test_setup", nodeid: "tests/test_demo.py::test_setup", duration: 0.06, message: "setup exploded" },
      ],
    };
  }

  function collectionErrorResults() {
    return {
      summary: {
        total: 0,
        passed: 0,
        failed: 0,
        errors: 0,
        skipped: 0,
        collection_errors: 1,
        duration: 0,
      },
      tests: [],
    };
  }

  function baseRun(overrides) {
    return Object.assign(
      {
        run_id: "run-base",
        suite: "offline",
        status: "passed",
        execution_status: "completed",
        result_status: "valid",
        output_status: "complete",
        returncode: 0,
        results: validResults(false),
        output: "pytest output",
        elapsed: 1.23,
      },
      overrides || {}
    );
  }

  const fixtures = {
    passedComplete: baseRun({ run_id: "run-1" }),
    passedPartial: baseRun({ run_id: "run-2", output_status: "partial" }),
    passedOutputFailed: baseRun({ run_id: "run-3", output_status: "failed" }),
    failedPartial: baseRun({
      run_id: "run-4",
      status: "failed",
      returncode: 1,
      output_status: "partial",
      results: validResults(true),
    }),
    failedOutputFailed: baseRun({
      run_id: "run-5",
      status: "failed",
      returncode: 1,
      output_status: "failed",
      results: validResults(true),
    }),
    startFailed: baseRun({
      run_id: "run-6",
      status: "failed",
      execution_status: "start_failed",
      result_status: "missing",
      output_status: "failed",
      returncode: -1,
      results: null,
    }),
    reapFailed: baseRun({
      run_id: "run-7",
      status: "failed",
      execution_status: "reap_failed",
      result_status: "missing",
      output_status: "complete",
      returncode: null,
      results: null,
    }),
    stale: baseRun({
      run_id: "run-8",
      status: "failed",
      result_status: "stale",
      returncode: 1,
      results: null,
    }),
    failedError: baseRun({
      run_id: "run-10",
      status: "failed",
      returncode: 1,
      results: resultsWithError(),
    }),
    collectionError: baseRun({
      run_id: "run-11",
      status: "failed",
      result_status: "valid",
      returncode: 2,
      results: collectionErrorResults(),
    }),
    unknownOutput: baseRun({ run_id: "run-9", output_status: "weird" }),
  };

  function render(label, run) {
    try {
      renderRun(run);
      check(label + " renders", true);
      return true;
    } catch (error) {
      check(label + " renders", false, error && error.stack ? error.stack : error);
      return false;
    }
  }

  function warningState() {
    const element = document.getElementById("log-warning");
    const style = getComputedStyle(element);
    return {
      hidden: element.hidden,
      display: style.display,
      height: element.getBoundingClientRect().height,
      text: element.textContent,
    };
  }

  function toastState(run) {
    try {
      showToast(completionMessage(run));
    } catch (error) {
      check("completionMessage handles snapshot", false, error && error.stack ? error.stack : error);
      return { text: "", hidden: true };
    }
    const element = document.getElementById("toast");
    return { text: element.textContent, hidden: element.hidden };
  }

  function stubFetch(run) {
    window.fetch = function () {
      return Promise.resolve({
        ok: true,
        headers: { get: function () { return "application/json"; } },
        json: function () { return Promise.resolve(run); },
      });
    };
  }

  function stubFetchSequence(responses) {
    window.fetch = function (url) {
      const key = String(url);
      const payload = Object.prototype.hasOwnProperty.call(responses, key)
        ? responses[key] : responses["*"];
      return Promise.resolve({
        ok: true,
        headers: { get: function () { return "application/json"; } },
        json: function () { return Promise.resolve(payload); },
      });
    };
  }

  function expectWarning(label, run, expectedText, visible) {
    if (!render(label, run)) return;
    const state = warningState();
    if (visible) {
      check(
        label + " warning visible",
        state.hidden === false && state.display === "flex" && state.height > 0,
        JSON.stringify(state)
      );
      check(label + " warning text", state.text.indexOf(expectedText) >= 0, state.text);
    } else {
      check(
        label + " warning hidden",
        state.hidden === true && state.display === "none" && state.height === 0 && state.text === "",
        JSON.stringify(state)
      );
    }
  }

  try {
    expectWarning("passed-complete", fixtures.passedComplete, "", false);
    check("passed-complete results retained", rows() === 2, rows());
    check("passed-complete hint success", hintText().indexOf("校验通过") >= 0, hintText());

    expectWarning("passed-partial", fixtures.passedPartial, "日志采集不完整", true);
    check("passed-partial results retained", rows() === 2, rows());
    check("passed-partial empty state hidden", document.getElementById("results-empty").hidden === true, "");

    expectWarning("failed-partial", fixtures.failedPartial, "日志采集不完整", true);
    check("failed-partial results retained", rows() === 2, rows());
    check("failed-partial hint failure", hintText().indexOf("失败用例") >= 0, hintText());

    expectWarning("failed-error", fixtures.failedError, "", false);
    check("failed-error hint", hintText().indexOf("执行错误") >= 0, hintText());
    check("failed-error results retained", rows() === 2, rows());
    check(
      "failed-error badge",
      document.querySelector("#results-body tr:nth-child(2) .status-pill").textContent.indexOf("错误") >= 0,
      document.querySelector("#results-body tr:nth-child(2) .status-pill").textContent
    );
    elements.resultFilter.value = "error";
    renderResults();
    check("error filter", rows() === 1, rows());
    elements.resultFilter.value = "all";
    renderResults();

    expectWarning("collection-error", fixtures.collectionError, "", false);
    check("collection-error hint", hintText().indexOf("收集失败") >= 0, hintText());
    check("collection-error results empty", rows() === 0, rows());

    expectWarning("failed-output-failed", fixtures.failedOutputFailed, "未能采集到测试输出", true);

    expectWarning("start-failed", fixtures.startFailed, "未能采集到测试输出", true);
    check("start-failed hint", hintText().indexOf("启动失败") >= 0, hintText());
    check("start-failed results cleared", rows() === 0 && emptyTitle().indexOf("不可用") >= 0, emptyTitle());

    expectWarning("reap-failed", fixtures.reapFailed, "", false);
    check("reap-failed hint", hintText().indexOf("退出码未知") >= 0, hintText());
    check("reap-failed results cleared", rows() === 0, rows());

    expectWarning("stale", fixtures.stale, "", false);
    check("stale hint", hintText().indexOf("已忽略") >= 0, hintText());
    check("stale results cleared", rows() === 0, rows());

    let toast = toastState(fixtures.passedComplete);
    check("toast passed-complete", toast.hidden === false && toast.text === "测试完成，运行成功。", toast.text);

    toast = toastState(fixtures.passedPartial);
    check(
      "toast passed-partial",
      toast.hidden === false && toast.text.indexOf("日志采集不完整") >= 0 && toast.text.indexOf("运行成功") < 0,
      toast.text
    );

    toast = toastState(fixtures.passedOutputFailed);
    check(
      "toast passed-output-failed",
      toast.text.indexOf("未能采集到测试输出") >= 0 && toast.text.indexOf("运行成功") < 0,
      toast.text
    );

    toast = toastState(fixtures.failedPartial);
    check(
      "toast failed-partial",
      toast.text.indexOf("测试未通过") >= 0 && toast.text.indexOf("日志采集不完整") >= 0,
      toast.text
    );

    toast = toastState(fixtures.failedError);
    check(
      "toast failed-error",
      toast.text.indexOf("测试未通过") >= 0 && toast.text.indexOf("执行错误") >= 0,
      toast.text
    );

    toast = toastState(fixtures.collectionError);
    check(
      "toast collection-error",
      toast.text.indexOf("测试未通过") >= 0 && toast.text.indexOf("收集失败") >= 0,
      toast.text
    );

    toast = toastState(fixtures.failedOutputFailed);
    check(
      "toast failed-output-failed",
      toast.text.indexOf("未能采集到测试输出") >= 0 && toast.text.indexOf("运行成功") < 0,
      toast.text
    );

    toast = toastState(fixtures.startFailed);
    check(
      "toast start-failed",
      toast.text.indexOf("启动失败") >= 0 && toast.text.indexOf("运行成功") < 0,
      toast.text
    );

    toast = toastState(fixtures.reapFailed);
    check(
      "toast reap-failed",
      toast.text.indexOf("退出码未知") >= 0 && toast.text.indexOf("运行成功") < 0,
      toast.text
    );

    toast = toastState(fixtures.stale);
    check("toast stale", toast.text.indexOf("已忽略") >= 0, toast.text);

    try {
      renderRun({ status: "failed" });
      check("sparse failed snapshot renders", true);
      check("sparse failed hint", hintText().indexOf("退出码未知") >= 0, hintText());
    } catch (error) {
      check("sparse failed snapshot renders", false, error && error.stack ? error.stack : error);
    }

    try {
      renderRun({});
      check("empty snapshot renders", true);
    } catch (error) {
      check("empty snapshot renders", false, error && error.stack ? error.stack : error);
    }

    try {
      check(
        "sparse completionMessage",
        completionMessage({ status: "failed" }).indexOf("测试未通过") >= 0,
        completionMessage({ status: "failed" })
      );
    } catch (error) {
      check("sparse completionMessage", false, error && error.stack ? error.stack : error);
    }

    expectWarning("unknown-output", fixtures.unknownOutput, "", false);

    // Exercise the real pollRun -> renderRun -> completionMessage wiring.
    stubFetch(baseRun({ run_id: "run-poll-partial", output_status: "partial" }));
    state.running = true;
    await pollRun();
    const pollToast = document.getElementById("toast");
    check(
      "pollRun passed-partial toast",
      pollToast.hidden === false && pollToast.textContent.indexOf("日志采集不完整") >= 0,
      pollToast.textContent
    );

    stubFetch(
      baseRun({
        run_id: "run-poll-start-failed",
        status: "failed",
        execution_status: "start_failed",
        result_status: "missing",
        output_status: "failed",
        returncode: -1,
        results: null,
      })
    );
    state.running = true;
    await pollRun();
    check(
      "pollRun start-failed toast",
      pollToast.hidden === false && pollToast.textContent.indexOf("启动失败") >= 0,
      pollToast.textContent
    );

    // Reloading the page while a run is active must resume polling.
    const runningRun = baseRun({
      run_id: "run-refresh",
      status: "running",
      execution_status: null,
      result_status: null,
      output_status: null,
      returncode: null,
      results: null,
      output: "",
      elapsed: 1.0,
    });
    stubFetchSequence({
      "/api/bootstrap": {
        config: { base_url: "http://127.0.0.1:11434", model: "demo", timeout_seconds: 180 },
        cases: [],
        ollama: { online: true, models: ["demo"], error: "" },
        run: runningRun,
      },
      "/api/status": baseRun({ run_id: "run-refresh" }),
    });
    await loadBootstrap();
    await new Promise(function (resolve) { setTimeout(resolve, 30); });
    check("refresh resumes polling", state.running === false, state.running);
    const refreshToast = document.getElementById("toast");
    check(
      "refresh toast",
      refreshToast.hidden === false && refreshToast.textContent.indexOf("测试完成") >= 0,
      refreshToast.textContent
    );
  } catch (error) {
    check("harness completed", false, error && error.stack ? error.stack : error);
  }

  const payload = {
    total: results.length,
    failures: results.filter((item) => !item.pass).length,
    results: results,
  };
  const output = document.createElement("pre");
  output.id = "dom-test-result";
  output.textContent = JSON.stringify(payload).replace(/&/g, "\\u0026").replace(/</g, "\\u003c");
  document.body.appendChild(output);
})();
