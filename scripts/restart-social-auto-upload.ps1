# ==================================================================
#  重启整套开发环境（后端 Flask 5409 + 前端 Vite 5173）
#
#  做的事：
#    1. 调 restart-backend-of-social-auto-upload.ps1  重启后端
#    2. 调 restart-frontend-of-social-auto-upload.ps1 重启前端
#    3. 汇总两边结果；任意一边失败则退出码为 1
#
#  说明：
#    - 顺序固定为「先后端、后前端」：前端只是静态资源 + /api 代理，
#      后端先就绪可避免页面打开后接口一片 502
#    - 两个子脚本各自负责自己端口的「结束旧进程 -> 启动 -> 等就绪」，
#      本脚本不重复实现，避免逻辑分叉
#
#  用法（直接双击 restart-of-social-auto-upload.bat 即可）：
#    restart-of-social-auto-upload.bat                       重启前后端
#    restart-of-social-auto-upload.bat -BackendPort 5409 -FrontendPort 5173
#    restart-of-social-auto-upload.bat -TimeoutSeconds 90
#    restart-of-social-auto-upload.bat -OpenBrowser          前端就绪后打开浏览器
# ==================================================================
[CmdletBinding()]
param(
    [int]$BackendPort = 5409,
    [int]$FrontendPort = 5173,
    [int]$TimeoutSeconds = 60,
    [switch]$OpenBrowser
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Invoke-ChildScript {
    # 调子脚本并把它是否成功归一成布尔值（子脚本用 exit 0/1 表达结果）
    param([string]$Path, [hashtable]$Arguments)

    try {
        & $Path @Arguments
        return ($LASTEXITCODE -eq 0)
    } catch {
        Write-Host "      执行 $Path 失败：$($_.Exception.Message)" -ForegroundColor Red
        return $false
    }
}

# ---------------- 主流程 ----------------
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $scriptDir

$backendScript = Join-Path $scriptDir 'restart-backend-of-social-auto-upload.ps1'
$frontendScript = Join-Path $scriptDir 'restart-frontend-of-social-auto-upload.ps1'

foreach ($required in @($backendScript, $frontendScript)) {
    if (-not (Test-Path $required)) {
        Write-Host "缺少脚本：$required" -ForegroundColor Red
        exit 1
    }
}

Write-Host "项目目录：$root"
Write-Host ""

Write-Host "========== [1/2] 重启后端 ==========" -ForegroundColor Cyan
$backendOk = Invoke-ChildScript -Path $backendScript -Arguments @{
    Port           = $BackendPort
    TimeoutSeconds = $TimeoutSeconds
}

Write-Host ""
Write-Host "========== [2/2] 重启前端 ==========" -ForegroundColor Cyan
$frontendOk = Invoke-ChildScript -Path $frontendScript -Arguments @{
    Port           = $FrontendPort
    TimeoutSeconds = $TimeoutSeconds
    OpenBrowser    = [bool]$OpenBrowser
}

Write-Host ""
Write-Host "========== 结果 ==========" -ForegroundColor Cyan
$color = if ($backendOk) { 'Green' } else { 'Red' }
Write-Host ("  后端  http://localhost:{0}  {1}" -f $BackendPort, $(if ($backendOk) { '已启动' } else { '失败' })) -ForegroundColor $color
$color = if ($frontendOk) { 'Green' } else { 'Red' }
Write-Host ("  前端  http://localhost:{0}  {1}" -f $FrontendPort, $(if ($frontendOk) { '已启动' } else { '失败' })) -ForegroundColor $color
Write-Host "  日志  $(Join-Path $root 'logs')"

if ($backendOk -and $frontendOk) {
    Write-Host ""
    Write-Host "前后端已就绪，打开 http://localhost:$FrontendPort 即可使用" -ForegroundColor Green
    exit 0
}

Write-Host ""
Write-Host "有服务未启动成功，请看上面的日志尾部定位问题" -ForegroundColor Red
exit 1
