# 运维面板快捷启动：必须用项目 venv 的 python，系统 Python 里没有 PySide6
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "找不到 $py" -ForegroundColor Red
    Write-Host "先执行：python -m venv .venv 然后 .\.venv\Scripts\python.exe -m pip install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}
& $py (Join-Path $root "panel.py")
