# 卸载开机自启项
# 用法：以管理员身份运行 .\deploy\uninstall-service.ps1

param(
    [int]$Port = 8765,
    [string]$TaskName = "PDFHub"
)

$ErrorActionPreference = "Continue"

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "已删除计划任务：$TaskName" -ForegroundColor Green
} else {
    Write-Host "计划任务不存在：$TaskName"
}

$ruleName = "PDFHub $Port"
if (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue) {
    Remove-NetFirewallRule -DisplayName $ruleName
    Write-Host "已删除防火墙规则：$ruleName" -ForegroundColor Green
}

# 兜底：结束还占着端口的 python 进程（只动本项目的进程）
Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object {
        $proc = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
        if ($proc -and $proc.Path -like "*.venv*") {
            Stop-Process -Id $proc.Id -Force
            Write-Host "已停止进程 $($proc.Id)"
        }
    }
