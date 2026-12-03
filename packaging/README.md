# Windows 打包

产物：

| 文件 | 说明 |
|---|---|
| `dist/AIKB-Setup.exe` | 一键安装包（per-user，安装到 `%LOCALAPPDATA%\Programs\AI知识库`） |
| `dist/AI知识库-portable.zip` | 免安装版，解压后双击 `AI知识库.exe` |
| `dist/AI知识库/AI知识库.exe` | 目录版主程序 |

安装包和 ZIP 都包含 **4,285 个片段、索引、bge-small 嵌入模型**，首次启动不需要下载模型、不需要 Python/Docker。

## 构建

在仓库根目录：

```powershell
python -m venv E:\Temp\ai-kb-pkg
E:\Temp\ai-kb-pkg\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
E:\Temp\ai-kb-pkg\Scripts\python.exe -m PyInstaller --noconfirm --clean AI知识库.spec
```

然后用 Inno Setup 6：

```powershell
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" packaging\setup.iss
```

便携 ZIP：

```powershell
Compress-Archive -Path "dist\AI知识库\*" -DestinationPath "dist\AI知识库-portable.zip" -CompressionLevel Optimal
```

## 注意

- 打包前确保 `dist\AI知识库\.env` 不存在；安装包/ ZIP 不应携带 API Key。
- 运行时 `.env` 写在程序所在目录；安装器按当前用户安装，所以可写。
- 安装包和 exe 未做代码签名，Windows SmartScreen / 企业 AppLocker 可能提示或拦截；被拦时用便携 ZIP，或把安装包移到 `C:\Users\Public` / `D:\` 等纯 ASCII 路径再运行。
- 不要用 Anaconda 全环境直接 PyInstaller，会把 pandas/jupyter 等一起打进去；用上面的干净 venv。
