# 本地 AI 测试小工具

**Local AI Test Center** · 基于 Ollama + pytest 的本地大模型 API 自动化测试与可视化控制台

[简体中文](README.md) · [English](README.en.md)

这是一个可运行、可复现、适合学习的本地 AI API 测试项目。它不仅检查接口是否返回 HTTP 200，还覆盖响应结构、异常数据、网络故障和模型回答规则，并提供一键启动的深色网页控制台、实时日志和 HTML 报告。

> 项目定位：自动化测试学习资产与个人作品集，而不是模型性能基准或生产级质量认证工具。

![本地 AI 测试小工具网页控制台](docs/images/dashboard.png)

## 项目亮点

- **一键网页控制台**：双击启动器，自动打开浏览器。
- **真实模型测试**：选择 Ollama 模型、超时和提示词场景。
- **快速离线测试**：无需模型服务即可运行单元测试和故障模拟。
- **完整异常覆盖**：连接失败、超时、HTTP 错误、无效 JSON、字段缺失和类型错误。
- **批量回答检查**：支持关键词、正则表达式和 JSON 对象规则。
- **结构化结果**：展示通过率、耗时、逐项结果和失败原因。
- **多格式报告**：网页实时结果、自包含 HTML、JSON 与 Markdown 摘要。
- **本地优先**：控制台只监听 `127.0.0.1`，无遥测，不上传提示词或结果。
- **零前端依赖**：HTML、CSS、原生 JavaScript 和 Python 标准库网页服务。

## 代码学习地图

[打开交互式学习地图](docs/learning-map.html)，按“全局架构 → 三条执行链路 → 测试体系 → 模块索引 → 学习路线”的顺序理解项目。页面为自包含 HTML，可离线打开。

## 技术栈

| 层次 | 技术 |
|---|---|
| API 客户端 | Python、requests |
| 自动化测试 | pytest、pytest-html、Mock |
| 网页服务 | Python `ThreadingHTTPServer`、subprocess |
| 前端 | HTML5、CSS3、原生 JavaScript |
| 本地模型 | Ollama，默认 `deepseek-r1:8b` |
| 配置与数据 | JSON |

## 环境要求

- Windows 11；命令行部分也可用于其他支持 Python 和 Ollama 的系统
- Python 3.10+
- Ollama（仅真实 API 测试需要）
- 默认模型：`deepseek-r1:8b`

## 快速开始

### 1. 获取项目并安装依赖

克隆仓库后，在项目根目录打开 PowerShell：

```powershell
cd local-ai-test-center
python -m pip install -r requirements.txt
```

### 2. 准备本地模型（可选）

只运行离线测试时可以跳过此步。真实 API 测试需要启动 Ollama 并下载模型：

```powershell
ollama pull deepseek-r1:8b
```

如果 Ollama 已在运行，无需重复执行 `ollama serve`。

### 3. 一键启动

在文件资源管理器中双击：

```text
启动测试中心.bat
```

启动器会检查依赖，缺少时自动安装，然后启动控制台并打开：

```text
http://127.0.0.1:8765
```

运行期间保持终端窗口开启；按 `Ctrl+C` 停止服务。也可以手动启动：

```powershell
python -m app.web
```

### 可选：安装为命令

也可以把项目安装到当前 Python 环境，使用 `latc` 和 `latc-doctor` 命令：

```powershell
python -m pip install .
latc
latc-doctor
```

安装包包含网页静态资源、默认配置和提示词数据。运行 `latc` 时优先读取当前目录的 `config.json`；没有时使用安装包内的默认配置。报告写入当前目录的 `reports/`。也可以通过 `LATC_CONFIG` 环境变量指定配置文件。

## 网页控制台怎么用

| 测试范围 | 用途 | 是否需要 Ollama |
|---|---|---|
| 完整测试 | 单元测试与真实模型测试 | 是 |
| 快速离线 | 快速验证客户端、配置、边界和故障处理 | 否 |
| 真实 API | 只测试所选模型和提示词 | 是 |
| 异常处理 | 模拟连接失败、超时和传输异常 | 否 |
| 响应校验 | 验证 JSON 结构与字段边界 | 否 |

1. 选择测试范围。
2. 对真实测试选择模型、超时和至少一组提示词。
3. 点击「开始测试」。
4. 在执行监视器中查看实时日志。
5. 在逐项结果中筛选通过、失败和跳过用例。
6. 点击「查看完整报告」打开自包含 HTML 报告。

同一时刻只能运行一组测试，避免多个模型请求互相干扰。运行中的测试可以点击「取消测试」终止本地 pytest 进程；取消的测试不会生成报告，也不会作为完成结果统计。

## 命令行用法

网页与命令行共用同一套 pytest 测试，不存在两套断言逻辑。

```powershell
# 检查配置、Ollama 服务和模型是否就绪
python -m app.doctor

# 离线测试；真实 API 用例会显示 skipped
python -m pytest

# 运行全部测试，包括真实模型
python -m pytest --run-api

# 只运行真实 API 测试
python -m pytest --run-api -m api

# 只运行异常处理测试
python -m pytest -m errors

# 只运行指定提示词
python -m pytest --run-api --case-id addition

# 运行多组提示词并覆盖模型与超时
python -m pytest --run-api --model deepseek-r1:8b --api-timeout 120 --case-id addition --case-id capital

# 离线测试并生成 JSON 与 Markdown 报告
python -m pytest -p app.result_plugin --results-json=reports/test-results.json --results-md=reports/test-results.md

# 真实 API 测试并生成报告
python -m pytest --run-api -p app.result_plugin --results-json=reports/api-results.json --results-md=reports/api-results.md
```

报告路径：

- 默认命令行报告：`reports/report.html`
- 网页运行报告：`reports/web-report.html`
- 网页结构化结果：`reports/web-results.json`
- 网页 Markdown 报告：`reports/web-results.md`

JSON 与 Markdown 报告由 `app.result_plugin` 生成，命令行需通过 `-p app.result_plugin` 加载插件。报告包含开始与完成时间、Python/pytest 版本、测试总数与通过/失败/跳过数量、失败用例名称和错误摘要，以及可靠的测试模式（离线或真实 API）；不会推测或伪造模型名称。

`python -m pytest` 只运行离线测试，真实 API 用例会跳过；只有显式添加 `--run-api` 才会连接 Ollama 并调用模型。

## 配置

修改 `config.json` 即可切换服务、模型、超时和测试数据文件：

```json
{
  "base_url": "http://127.0.0.1:11434",
  "model": "deepseek-r1:8b",
  "timeout_seconds": 180,
  "test_cases_file": "app/data/test_cases.json"
}
```

相对测试数据路径以配置文件所在目录为基准。客户端设置 `trust_env = False`，避免本地请求被系统代理干扰。本项目不需要 API Key 或 `.env` 文件。

## 批量提示词与回答规则

测试场景位于 `app/data/test_cases.json`。每项包含唯一 `id`、非空 `prompt` 和至少一条规则：

| 规则 `type` | 字段 | 含义 |
|---|---|---|
| `contains_any` | `values` | 至少包含一个关键词 |
| `contains_all` | `values` | 包含全部必要关键词 |
| `regex` | `pattern` | 使用 `re.search` 检查格式 |
| `json_object` | `expected` | JSON 对象必须包含指定字段和值，允许额外字段 |

模型回答具有随机性，因此项目避免对自由文本逐字匹配。API 契约和回答质量分别断言，便于区分接口故障与模型未遵守提示词。

## 项目结构

```text
local-ai-test-center/
├─ app/
│  ├─ static/              # HTML、CSS、JavaScript 控制台
│  ├─ data/test_cases.json # 可复用提示词和规则
│  ├─ config.json          # 安装包内置默认配置
│  ├─ cases.py             # 批量提示词加载与校验
│  ├─ client.py            # Ollama 请求、响应解析和日志
│  ├─ config.py            # JSON 配置与校验
│  ├─ doctor.py            # 独立环境检查
│  ├─ errors.py            # 可区分的项目异常
│  ├─ result_plugin.py     # pytest JSON/Markdown 报告插件
│  ├─ validation.py        # 模型回答规则
│  └─ web.py               # 本地网页服务与测试进程管理
├─ docs/
│  ├─ images/              # README 项目截图
│  └─ learning-map.html    # 交互式代码学习地图
├─ reports/                # 本地生成的报告，不提交运行产物
├─ tests/                  # 单元、故障模拟与真实 API 测试
├─ config.json
├─ pyproject.toml          # 打包、Ruff、mypy 与覆盖率配置
├─ pytest.ini
├─ requirements.txt
├─ requirements-dev.txt    # Ruff、mypy、pytest-cov
├─ LICENSE                 # MIT 许可证
├─ CONTRIBUTING.md         # 贡献说明
├─ SECURITY.md             # 安全边界与报告方式
├─ 启动测试中心.bat        # Windows 一键启动器
├─ README.md               # 简体中文说明
└─ README.en.md            # English documentation
```

## 适合学习哪些知识

1. 使用 `requests.Session` 管理连接，并处理本地代理问题。
2. 使用 fixture 复用模型响应，避免同一提示词重复请求。
3. 使用 `pytest.mark`、参数化和 `-k` 组织、筛选测试。
4. 使用 `Mock` 稳定模拟故障，而不是关闭真实服务。
5. 对 JSON 结构、字段类型和空白回答进行防御性校验。
6. 用自定义异常和异常链保留清晰、可调试的错误信息。
7. 用 `logging` 记录模型、HTTP 状态和耗时，避免记录完整内容。
8. 用 `subprocess` 参数数组安全启动测试，不拼接 shell 命令。
9. 用 Python 标准库和原生 JavaScript 构建轻量本地测试控制台。

## 持续集成

GitHub Actions 在 push 和 pull request 时运行以下任务：

- Python 3.10–3.14 的离线测试矩阵；
- Ruff 静态检查、mypy 类型检查和 88% 覆盖率门禁；
- Windows + Python 3.12 的离线测试。

真实 Ollama API 测试不在 CI 中运行，避免依赖模型服务和硬件资源。

## 已完成的本地验证

验证环境：Windows 11、Python 3.14.4、pytest 9.2.0。

- 离线回归：**112 passed，9 skipped**；跳过项为未显式启用的真实 API 测试。
- 覆盖率：**90%**（`app` 包），CI 阈值为 88%。
- 网页选择 `addition` 调用真实 `deepseek-r1:8b`：**3 passed，0 failed**。
- 已验证模型、提示词和超时参数传递、实时状态轮询与 HTML 报告访问。
- 已实际渲染检查桌面和窄屏控制台。
- 测试输出中的 `langsmith` 弃用警告不影响本项目结果。

## 排错与限制

- **启动器立即退出**：已修复 Windows `cmd.exe` 对 UTF-8 中文批处理块的解析问题；启动器保留 ASCII 内容并在失败时暂停。
- **无法连接 Ollama**：先运行 `python -m app.doctor`，确认服务和端口。
- **请求超时**：检查模型是否正在加载、机器资源是否不足，再调整超时。
- **HTTP 404**：`base_url` 只填写服务根地址，客户端会自动追加 `/api/chat`。
- **回答质量失败**：查看实际回答和规则；这不一定是 API 故障。
- **结果含义**：测试通过只表示符合当前断言，不代表覆盖所有模型风险。
- **运行时间**：真实测试耗时取决于模型加载、硬件和回答长度。

## 许可证

本项目采用 MIT 许可证，详见 [LICENSE](LICENSE)。

## 使用 GitHub Desktop 打开

选择 **File → Add local repository**，添加本仓库目录。提交初始版本后，可通过 **Publish repository** 发布到你自己的 GitHub 账号；发布前建议确认可见性，并保留 `LICENSE` 中的版权信息。
