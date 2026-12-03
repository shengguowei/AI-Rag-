# 尝试自动安装并启动 Docker Desktop（Windows）
# 需要管理员权限；安装后可能需要重启/开启 WSL2。失败时返回非 0。
$ErrorActionPreference = "Stop"

function Test-Docker {
    docker info *> $null
    return $LASTEXITCODE -eq 0
}

if (Test-Docker) {
    Write-Host "[OK] Docker 已经在运行"
    exit 0
}

$dockerExe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
$dockerBin = Join-Path $env:ProgramFiles "Docker\Docker\resources\bin"
if (Test-Path $dockerBin) {
    $env:PATH = "$dockerBin;$env:PATH"
}

if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Host "[错误] 没有 winget，无法自动安装。请手动安装 Docker Desktop。"
    exit 1
}

if (-not (Test-Path $dockerExe)) {
    Write-Host "[提示] 正在通过 winget 安装 Docker Desktop..."
    winget install --id Docker.DockerDesktop -e --silent `
        --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[错误] winget 安装失败（退出码 $LASTEXITCODE）。"
        Write-Host "请手动安装：https://www.docker.com/products/docker-desktop/"
        exit 1
    }
}

if (Test-Path $dockerExe) {
    Write-Host "[提示] 启动 Docker Desktop..."
    Start-Process $dockerExe | Out-Null
} else {
    Write-Host "[错误] 找不到 Docker Desktop 可执行文件。"
    exit 1
}

Write-Host "[提示] 等待 Docker 引擎就绪（首次启动可能需要 1-3 分钟）..."
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 3
    if (Test-Docker) {
        Write-Host "[OK] Docker 已就绪"
        exit 0
    }
}

Write-Host "[错误] Docker 启动超时。可能需要重启电脑，或手动打开 Docker Desktop 完成初始化。"
exit 1
