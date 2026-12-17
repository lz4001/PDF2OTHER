# 注册为开机自启（需要管理员权限的 PowerShell）
#
# 为什么不用「Windows 服务」跑：Office 的 COM 转换在 Session 0 的服务里会失败，
# 必须跑在真实桌面会话中。所以这里用「当前用户登录时启动」的计划任务，
# 而不用 nssm 注册成系统服务。机器需要设置为自动登录，或用同一账号保持会话。
#
# 用法：以管理员身份运行 .\deploy\install-service.ps1

param(
    [int]$Port = 8765,
    [string]$TaskName = "PDFHub"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "找不到 .venv\Scripts\python.exe，请先创建虚拟环境并安装依赖"
}

$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = (New-Object System.Security.Principal.WindowsPrincipal $identity).IsInRole(
    [System.Security.Principal.WindowsBuiltInRole]::Administrator)

# 1. 防火墙放行（仅内网）
if ($isAdmin) {
    $ruleName = "PDFHub $Port"
    if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow `
            -Protocol TCP -LocalPort $Port -Profile Private,Domain | Out-Null
        Write-Host "已添加防火墙入站规则：TCP $Port（仅专用/域网络）" -ForegroundColor Green
    } else {
        Write-Host "防火墙规则已存在，跳过"
    }
} else {
    Write-Host "非管理员：跳过防火墙配置，请手动放行 TCP $Port" -ForegroundColor Yellow
}

# 2. 计划任务：当前用户登录时启动，避免 Session 0 里 Office COM 失效
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "已移除旧的计划任务"
}

$action = New-ScheduledTaskAction -Execute $python `
    -Argument "`"$root\run.py`" --host 0.0.0.0 --port $Port" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Days 0)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Description "PDFHub 文档转换服务" -RunLevel Highest | Out-Null

Write-Host "已注册计划任务：$TaskName（登录时自动启动）" -ForegroundColor Green
Write-Host "立即启动：Start-ScheduledTask -TaskName $TaskName"
Write-Host "访问地址：http://$($env:COMPUTERNAME):$Port"

$ips = (Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" }).IPAddress
if ($ips) { Write-Host "本机内网地址：$($ips -join ', ')" }
