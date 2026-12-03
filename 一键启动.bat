@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion
title AI 知识库 RAG 一键启动
cd /d "%~dp0"

echo ==========================================
echo   AI 知识库 RAG - Docker 一键启动
echo ==========================================
echo.

where docker >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 Docker，请先安装 Docker Desktop。
    pause
    exit /b 1
)

docker info >nul 2>nul
if errorlevel 1 (
    echo [提示] Docker 未运行，正在尝试启动 Docker Desktop...
    if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" (
        start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
    ) else (
        echo [错误] 找不到 Docker Desktop，请手动启动 Docker 后重试。
        pause
        exit /b 1
    )
    set /a tries=0
    :wait_docker
    timeout /t 3 /nobreak >nul
    docker info >nul 2>nul
    if errorlevel 1 (
        set /a tries+=1
        if !tries! GEQ 40 (
            echo [错误] Docker 启动超时，请手动打开 Docker Desktop。
            pause
            exit /b 1
        )
        goto wait_docker
    )
)
echo [OK] Docker 已运行
echo.

if not exist ".env" (
    echo [提示] 未找到 .env，已从 .env.example 复制。
    copy /y ".env.example" ".env" >nul
    echo 请先在 .env 里填写 DEEPSEEK_API_KEY，保存后重新运行本文件。
    notepad ".env"
    pause
    exit /b 1
)

set "TOKEN="
if exist ".demo_token" set /p TOKEN=<".demo_token"
if not defined TOKEN (
    for /f %%i in ('powershell -NoProfile -Command "[guid]::NewGuid().ToString('N').Substring(0,8)"') do set "TOKEN=%%i"
    >".demo_token" echo !TOKEN!
)
echo [OK] 访问码: !TOKEN!
echo.

docker image inspect ai-kb-rag:latest >nul 2>nul
if errorlevel 1 (
    echo [提示] 本地没有 ai-kb-rag:latest，尝试拉取 GHCR 镜像...
    docker pull ghcr.io/shengguowei/ai-rag:latest
    if errorlevel 1 (
        echo [提示] 拉取失败，改为本地构建，首次约 8-10 分钟...
        docker build -t ai-kb-rag:latest .
        if errorlevel 1 (
            echo [错误] 镜像构建失败，请检查网络和 Docker 日志。
            pause
            exit /b 1
        )
    ) else (
        docker tag ghcr.io/shengguowei/ai-rag:latest ai-kb-rag:latest
    )
)
echo [OK] 镜像 ai-kb-rag:latest 已就绪
echo.

set "EXISTS="
for /f "delims=" %%c in ('docker ps -a --filter "name=^/ai-kb-rag$" --format "{{.Names}}"') do set "EXISTS=%%c"

if defined EXISTS (
    echo [提示] 容器 ai-kb-rag 已存在，直接启动/复用。
    for /f "delims=" %%s in ('docker inspect -f "{{.State.Running}}" ai-kb-rag') do set "RUNNING=%%s"
    if /i "!RUNNING!"=="true" (
        echo [OK] 容器已在运行
    ) else (
        docker start ai-kb-rag >nul
        if errorlevel 1 (
            echo [错误] 容器启动失败，请运行：docker logs ai-kb-rag
            pause
            exit /b 1
        )
    )
    rem 容器可能使用旧的访问码，优先复用容器里的 DEMO_TOKEN
    set "CTOKEN="
    for /f "delims=" %%t in ('docker inspect -f "{{range .Config.Env}}{{println .}}{{end}}" ai-kb-rag ^| findstr /b "DEMO_TOKEN="') do set "CTOKEN=%%t"
    if defined CTOKEN (
        set "TOKEN=!CTOKEN:~11!"
        >".demo_token" echo !TOKEN!
        echo [OK] 使用容器访问码: !TOKEN!
    )
) else (
    echo [提示] 首次运行，创建容器...
    docker run -d --name ai-kb-rag --restart unless-stopped ^
        -p 127.0.0.1:8080:8000 ^
        --env-file .env ^
        -e PORT=8000 ^
        -e DEMO_MODE=1 ^
        -e DEMO_TOKEN=!TOKEN! ^
        ai-kb-rag:latest >nul
    if errorlevel 1 (
        echo [错误] 容器创建失败。常见原因：8080 端口被占用，或 .env 格式错误。
        echo 可以运行：docker logs ai-kb-rag
        pause
        exit /b 1
    )
)
echo.

echo [提示] 等待服务就绪...
set /a health_tries=0
:wait_health
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8080/api/health' -TimeoutSec 3; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; exit 1" >nul 2>nul
if not errorlevel 1 goto ready
set /a health_tries+=1
if !health_tries! GEQ 40 (
    echo [错误] 服务启动超时。
    echo 查看日志：docker logs --tail 60 ai-kb-rag
    pause
    exit /b 1
)
timeout /t 2 /nobreak >nul
goto wait_health

:ready
echo.
echo ==========================================
echo   启动成功
echo ==========================================
echo   本机地址: http://127.0.0.1:8080/?demo=!TOKEN!
echo   访问码:   !TOKEN!
echo   查看日志: docker logs -f ai-kb-rag
echo   停止服务: docker rm -f ai-kb-rag
echo.

if /i "%AI_KB_NO_BROWSER%"=="1" goto skip_browser
start "" "http://127.0.0.1:8080/?demo=!TOKEN!"
:skip_browser

if /i "%AI_KB_NO_TUNNEL%"=="1" goto end
echo.
set "TUNNEL="
set /p TUNNEL=是否同时开启公网临时地址? 需要本机保持开机 [y/N]:
if /i "!TUNNEL!"=="y" (
    echo [提示] 正在新窗口启动隧道；窗口里出现 https://... 就是公网地址。
    start "AI KB 公网隧道" cmd /k "ssh -T -o StrictHostKeyChecking=no -o ServerAliveInterval=30 -R 80:127.0.0.1:8080 nokey@localhost.run"
)

:end
echo.
echo 完成。关闭本窗口不会停止容器；公网隧道窗口关闭则公网地址失效。
if /i "%AI_KB_NO_PAUSE%"=="1" goto end_no_pause
pause
:end_no_pause
endlocal
