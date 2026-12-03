# 一键部署已构建好的镜像（Windows）
# 用法：
#   $env:DEMO_TOKEN="your-code"; .\scripts\deploy.ps1 -Port 8080
#   .\scripts\deploy.ps1 -Image ghcr.io/shengguowei/ai-rag:latest -Port 8080 -DemoToken "your-code"

param(
    [string]$Image = "ghcr.io/shengguowei/ai-rag:latest",
    [int]$Port = 8080,
    [string]$Name = "ai-kb-rag",
    [string]$DemoToken = $env:DEMO_TOKEN
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"

if (-not (Test-Path $envFile)) {
    throw "缺少 $envFile，请先复制 .env.example 并填写 DEEPSEEK_API_KEY"
}
if (-not $DemoToken) {
    throw "请设置 DEMO_TOKEN（公开部署必须），例如：`$env:DEMO_TOKEN='your-code'"
}

Write-Host "==> 检查镜像 $Image"
docker image inspect $Image *> $null
if ($LASTEXITCODE -eq 0) {
    Write-Host "==> 使用本地镜像"
} else {
    Write-Host "==> 拉取镜像"
    docker pull $Image
}

$existing = docker ps -a --filter "name=^/$Name$" --format "{{.Names}}"
if ($existing) {
    Write-Host "==> 移除旧容器 $Name"
    docker rm -f $Name | Out-Null
}

Write-Host "==> 启动容器，端口 $Port"
docker run -d `
    --name $Name `
    --restart unless-stopped `
    -p "${Port}:8000" `
    --env-file $envFile `
    -e "PORT=8000" `
    -e "DEMO_MODE=1" `
    -e "DEMO_TOKEN=$DemoToken" `
    -e "TRUST_PROXY=0" `
    $Image | Out-Null

Write-Host "==> 等待健康检查"
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 3
        if ($resp.StatusCode -eq 200) { $ok = $true; break }
    } catch { }
}
if (-not $ok) {
    docker logs --tail 40 $Name
    throw "健康检查失败，查看 docker logs $Name"
}

Write-Host ""
Write-Host "已启动："
Write-Host "  本机：http://127.0.0.1:$Port/?demo=$DemoToken"
Write-Host "  分享：http://<你的域名或公网IP>:$Port/?demo=$DemoToken"
Write-Host "  日志：docker logs -f $Name"
Write-Host "  停止：docker rm -f $Name"
