# 启动 PDFHub 服务（前台运行，关窗口即停）
# 用法：.\deploy\start.ps1           使用默认 0.0.0.0:8765
#       .\deploy\start.ps1 -Port 9000
param(
    [string]$HostAddr = "0.0.0.0",
    [int]$Port = 8765
)

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "找不到虚拟环境，先执行一次依赖安装：" -ForegroundColor Yellow
    Write-Host "  python -m venv .venv"
    Write-Host "  .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 1
}

$env:PDFHUB_PORT = $Port
$env:PDFHUB_HOST = $HostAddr
Write-Host "PDFHub 启动中：http://$HostAddr`:$Port" -ForegroundColor Cyan
& $python (Join-Path $root "run.py") --host $HostAddr --port $Port
