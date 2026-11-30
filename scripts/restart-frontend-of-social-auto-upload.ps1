# ==================================================================
#  重启前端开发服务器（Vite：sau_frontend，默认端口 5173）
#
#  做的事：
#    1. 结束占用 5173 端口的进程（前端没在运行时跳过这一步）
#    2. 用 node.exe 直接启动 sau_frontend\node_modules\vite\bin\vite.js
#       （--host 0.0.0.0 --port 5173）
#    3. 等待端口就绪并报告结果；失败时打印日志尾部
#
#  日志：
#    logs\frontend.log      Vite 的普通输出（启动信息、代理报错）
#    logs\frontend.err.log  Vite 的错误输出
#    每次重启都会重写这两个文件，只反映本次运行
#
#  说明：
#    - 浏览器不会自己弹出（BROWSER=none）；加 -OpenBrowser 可在就绪后打开
#    - vite.config.js 里配置的后端代理 /api -> localhost:5409 照常生效，
#      所以后端没起来时页面能打开、但接口会报错，需要先重启后端
#
#  用法（直接双击 restart-frontend-of-social-auto-upload.bat 即可）：
#    restart-frontend-of-social-auto-upload.bat                  重启前端
#    restart-frontend-of-social-auto-upload.bat -Port 5173       指定端口
#    restart-frontend-of-social-auto-upload.bat -TimeoutSeconds 60
#    restart-frontend-of-social-auto-upload.bat -OpenBrowser     就绪后打开浏览器
# ==================================================================
[CmdletBinding()]
param(
    [int]$Port = 5173,
    [int]$TimeoutSeconds = 60,
    [switch]$OpenBrowser
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Get-PortOwner {
    # 返回监听指定端口的进程 PID 列表
    param([int]$Port)

    $owners = New-Object System.Collections.Generic.List[int]
    foreach ($line in (& netstat -ano -p TCP 2>$null)) {
        $parts = @(($line -split '\s+') | Where-Object { $_ })
        if ($parts.Count -ge 5 -and $parts[3] -eq 'LISTENING' -and $parts[1] -match ":$Port$") {
            if ($parts[4] -match '^\d+$') { $owners.Add([int]$parts[4]) }
        }
    }
    return @($owners | Select-Object -Unique)
}

function Test-PortOpen {
    param([int]$Port)

    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $async.AsyncWaitHandle.WaitOne(400)) { return $false }
        $client.EndConnect($async)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Stop-Frontend {
    param([int]$Port)

    $owners = @(Get-PortOwner -Port $Port)
    if ($owners.Count -eq 0) {
        Write-Host "[1/3] 端口 $Port 空闲，前端未在运行，无需结束进程"
        return $true
    }

    foreach ($ownerId in $owners) {
        Write-Host "[1/3] 结束占用端口 $Port 的进程 PID $ownerId"
        # /T 连同 vite 拉起的子进程一起结束
        & taskkill /F /T /PID $ownerId 2>&1 | Out-Null
    }

    # 等端口真正释放，最多 10 秒
    for ($i = 0; $i -lt 20; $i++) {
        if (-not (Test-PortOpen -Port $Port)) { return $true }
        Start-Sleep -Milliseconds 500
    }
    Write-Host "      端口 $Port 仍被占用，无法重启（可能不是本项目进程）" -ForegroundColor Red
    return $false
}

function Resolve-Node {
    # 优先用 install-autostart 记录在 paths.json 里的绝对路径
    param([string]$ScriptDir)

    $pathsFile = Join-Path $ScriptDir 'paths.json'
    if (Test-Path $pathsFile) {
        try {
            $cfg = Get-Content $pathsFile -Raw | ConvertFrom-Json
            if ($cfg.node -and (Test-Path $cfg.node)) { return $cfg.node }
        } catch { }
    }

    $cmd = Get-Command node.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }

    $candidates = @()
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles 'nodejs\node.exe') }
    if ($env:ProgramW6432) { $candidates += (Join-Path $env:ProgramW6432 'nodejs\node.exe') }
    if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\nodejs\node.exe') }
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Resolve-ViteEntry {
    param([string]$FrontendDir)

    $vite = Join-Path $FrontendDir 'node_modules\vite\bin\vite.js'
    if (Test-Path $vite) { return $vite }
    return $null
}

function Start-Frontend {
    # 窗口完全隐藏，stdout / stderr 分别重定向到日志文件；
    # 这样本脚本退出后 node 进程和日志写入都不受影响。
    # 注意：Start-Process 不允许两个流写同一个文件，所以分成两个文件。
    param([string]$Node, [string]$ViteEntry, [string]$FrontendDir, [int]$Port,
          [string]$LogFile, [string]$ErrFile)

    $logDir = Split-Path -Parent $LogFile
    if (-not (Test-Path $logDir)) {
        New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    }

    # vite.config.js 里 server.open = true，这里统一用 BROWSER=none 压掉自动弹窗；
    # 需要打开时由 -OpenBrowser 在端口就绪后自己开，时机更准。
    $env:BROWSER = 'none'

    return Start-Process -FilePath $Node `
        -ArgumentList @($ViteEntry, '--host', '0.0.0.0', '--port', "$Port") `
        -WorkingDirectory $FrontendDir -WindowStyle Hidden `
        -RedirectStandardOutput $LogFile -RedirectStandardError $ErrFile -PassThru
}

function Show-LogTail {
    param([string]$LogFile, [string]$ErrFile, [int]$Lines = 20)

    foreach ($file in @($LogFile, $ErrFile)) {
        if (-not (Test-Path $file)) { continue }
        $content = @(Get-Content $file -Tail $Lines -ErrorAction SilentlyContinue)
        if ($content.Count -eq 0) { continue }
        Write-Host "      最近日志（${file}）：" -ForegroundColor DarkGray
        foreach ($line in $content) {
            Write-Host "        $line" -ForegroundColor DarkGray
        }
    }
}

# ---------------- 主流程 ----------------
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $scriptDir
$frontendDir = Join-Path $root 'sau_frontend'
$logFile = Join-Path $root 'logs\frontend.log'
$errFile = Join-Path $root 'logs\frontend.err.log'

if (-not (Test-Path $frontendDir)) {
    Write-Host "未找到前端目录：$frontendDir" -ForegroundColor Red
    exit 1
}

$node = Resolve-Node -ScriptDir $scriptDir
if (-not $node) {
    Write-Host "未找到 node.exe，请先安装 Node.js（或重跑 install-autostart.bat 刷新 paths.json）" -ForegroundColor Red
    exit 1
}

$viteEntry = Resolve-ViteEntry -FrontendDir $frontendDir
if (-not $viteEntry) {
    Write-Host "未找到 vite：$frontendDir\node_modules\vite\bin\vite.js" -ForegroundColor Red
    Write-Host "请先在 sau_frontend 目录执行：npm install" -ForegroundColor Red
    exit 1
}

Write-Host "前端目录：$frontendDir"
Write-Host ""

if (-not (Stop-Frontend -Port $Port)) { exit 1 }

Write-Host "[2/3] 启动前端：$node vite.js --host 0.0.0.0 --port $Port"
try {
    $process = Start-Frontend -Node $node -ViteEntry $viteEntry -FrontendDir $frontendDir `
        -Port $Port -LogFile $logFile -ErrFile $errFile
} catch {
    Write-Host "      启动进程失败：$($_.Exception.Message)" -ForegroundColor Red
    Write-Host "      （通常是上一轮进程还没退干净、仍占着日志文件，稍后重试即可）" -ForegroundColor Red
    exit 1
}

Write-Host "[3/3] 等待端口 $Port 就绪（最多 $TimeoutSeconds 秒）"
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$ready = $false
while ((Get-Date) -lt $deadline) {
    if ($process.HasExited) { break }
    if (Test-PortOpen -Port $Port) { $ready = $true; break }
    Start-Sleep -Milliseconds 500
}

if (-not $ready) {
    Write-Host ""
    Write-Host "前端启动失败（进程已退出：$($process.HasExited)）" -ForegroundColor Red
    Show-LogTail -LogFile $logFile -ErrFile $errFile
    exit 1
}

$url = "http://localhost:$Port"
Write-Host ""
Write-Host "前端已启动：$url" -ForegroundColor Green
Write-Host "日志：$logFile"
Write-Host "      $errFile"

if ($OpenBrowser) {
    Start-Process $url | Out-Null
    Write-Host "已在默认浏览器中打开：$url"
}
exit 0
