@echo off
rem BiliTune 启动器（Windows）—— 双击运行。未在 Windows 上实测。
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"
echo BiliTune 正在启动...

rem 1. 找 Python 3.11+（优先 py 启动器；python.exe 可能是微软商店的占位程序）
set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo 需要先安装免费的 Python 3（3.11 或更高）。安装时请勾选 "Add python.exe to PATH"。
  echo 即将打开下载页面，安装完成后请重新双击 BiliTune.bat。
  start "" "https://www.python.org/downloads/windows/"
  pause
  exit /b 1
)

rem 2. 虚拟环境
if not exist ".venv\Scripts\python.exe" (
  echo 第一次运行：正在准备运行环境（约 1 分钟）...
  %PY% -m venv .venv || goto :fail
)
fc /b pyproject.toml ".venv\.bilitune-installed" >nul 2>nul
if errorlevel 1 (
  echo 正在安装 BiliTune 需要的组件...
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check --upgrade pip >nul 2>nul
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -e . || goto :fail
  copy /y pyproject.toml ".venv\.bilitune-installed" >nul
)

rem 3. 更新 yt-dlp（失败不影响使用）
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check --upgrade yt-dlp >nul 2>nul

rem 4. FFmpeg
where ffmpeg >nul 2>nul && where ffprobe >nul 2>nul
if errorlevel 1 (
  echo 没有找到 FFmpeg（转换音频需要它）。
  where winget >nul 2>nul
  if not errorlevel 1 (
    set /p ANS=是否现在用 winget 安装 FFmpeg？[Y/n] 
    if /i not "!ANS!"=="n" (
      winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
      echo 安装完成后需要重新双击 BiliTune.bat，让新路径生效。
      pause
      exit /b 0
    )
  ) else (
    echo 请在 Microsoft Store 安装或更新“应用安装程序”，然后重新双击 BiliTune.bat。
  )
)

rem 5. 打开网页界面（关闭这个窗口即退出）
set "ARGS="
if defined BILITUNE_NO_BROWSER set "ARGS=--no-browser"
".venv\Scripts\bilitune.exe" web %ARGS%
pause
exit /b 0

:fail
echo 安装失败，请检查网络后重新双击 BiliTune.bat。
pause
exit /b 1
