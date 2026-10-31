param(
    [string]$StreamlitProject = "D:\练手练习\ai-外包\streamlit-test-ui",
    [string]$ViewFile = "",
    [int]$Port = 8501
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not $ViewFile) {
    $ViewFile = Join-Path $repoRoot "reports\streamlit-view.json"
}

$viewer = Join-Path $PSScriptRoot "viewer.py"
if (-not (Test-Path $viewer)) {
    throw "找不到查看器脚本：$viewer"
}
if (-not (Test-Path $StreamlitProject)) {
    throw "找不到 Streamlit 组件库：$StreamlitProject"
}

$env:PYTHONPATH = if ($env:PYTHONPATH) {
    "$StreamlitProject;$env:PYTHONPATH"
} else {
    $StreamlitProject
}
$env:LATC_STREAMLIT_VIEW = $ViewFile
$env:STREAMLIT_SERVER_ADDRESS = "127.0.0.1"
$env:STREAMLIT_SERVER_HEADLESS = "true"
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = "false"

python -m streamlit run $viewer --server.port $Port
