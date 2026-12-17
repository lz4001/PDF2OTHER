# PDFHub 首次部署：建虚拟环境、装依赖、按需启动
# 用法：
#   .\deploy\setup.ps1                # 只装运行依赖
#   .\deploy\setup.ps1 -WithPanel     # 顺手装运维面板（PySide6，约 150MB）
#   .\deploy\setup.ps1 -Start         # 装完直接启动服务
param(
    [switch]$WithPanel,
    [switch]$Start
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$mirror = "https://pypi.tuna.tsinghua.edu.cn/simple"

$python = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $python) {
    Write-Host "没找到 python，请先安装 Python 3.11+ 并勾选 Add to PATH" -ForegroundColor Red
    exit 1
}
Write-Host "Python：$(& python --version)" -ForegroundColor Cyan

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "创建虚拟环境 .venv ..." -ForegroundColor Cyan
    & python -m venv .venv
}

$py = Join-Path $root ".venv\Scripts\python.exe"
Write-Host "安装运行依赖（清华镜像）..." -ForegroundColor Cyan
& $py -m pip install --upgrade pip -i $mirror --quiet
& $py -m pip install -r requirements.txt -i $mirror

if ($WithPanel) {
    Write-Host "安装运维面板依赖 ..." -ForegroundColor Cyan
    & $py -m pip install -r requirements-panel.txt -i $mirror
}

Write-Host ""
Write-Host "依赖装好了。" -ForegroundColor Green
Write-Host "启动服务：.\.venv\Scripts\python.exe run.py" -ForegroundColor Green
if ($WithPanel) { Write-Host "启动面板：.\.venv\Scripts\python.exe panel.py" -ForegroundColor Green }
Write-Host "浏览器访问：http://localhost:8765" -ForegroundColor Green

if ($Start) {
    Write-Host ""
    Write-Host "正在启动服务（Ctrl+C 停止）..." -ForegroundColor Cyan
    & $py run.py
}
