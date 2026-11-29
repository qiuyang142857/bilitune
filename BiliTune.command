#!/bin/bash
# BiliTune 启动器（macOS）—— 双击运行。
# 第一次运行会自动准备环境（约 1 分钟），之后每次双击直接打开网页界面。
cd "$(dirname "$0")" || exit 1
# 双击启动时 PATH 不含 Homebrew 目录
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

say() { printf '%s\n' "$*"; }
dialog() {  # 弹窗提示（不懂终端的用户能看到）
  osascript -e "display dialog \"$1\" with title \"BiliTune\" buttons {\"好\"} default button 1" >/dev/null 2>&1
}

say "BiliTune 正在启动…"

# 1. 找 Python 3.11+。/usr/bin/python3 在未安装命令行工具时会弹出安装窗口，所以只在已安装时才考虑它。
find_python() {
  local c
  local cands=(/opt/homebrew/bin/python3 /usr/local/bin/python3
    /Library/Frameworks/Python.framework/Versions/Current/bin/python3
    python3.14 python3.13 python3.12 python3.11)
  if xcode-select -p >/dev/null 2>&1; then cands+=(/usr/bin/python3); fi
  for c in "${cands[@]}"; do
    if command -v "$c" >/dev/null 2>&1 &&
       "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      command -v "$c"; return 0
    fi
  done
  return 1
}

PY="$(find_python)"
if [ -z "$PY" ]; then
  say "没有找到 Python 3.11 或更高版本。"
  dialog "需要先安装免费的 Python 3（3.11 或更高）。\n\n点“好”后会打开下载页面，安装完成后请重新双击 BiliTune。"
  open "https://www.python.org/downloads/macos/"
  exit 1
fi

# 2. 准备虚拟环境（只在 BiliTune 文件夹里，不影响系统）
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c 'import sys' >/dev/null 2>&1; then
  say "第一次运行：正在准备运行环境（约 1 分钟）…"
  rm -rf .venv
  "$PY" -m venv .venv || { dialog "创建运行环境失败，请查看终端窗口中的错误信息。"; exit 1; }
fi
STAMP=.venv/.bilitune-installed
if [ ! -f "$STAMP" ] || ! cmp -s pyproject.toml "$STAMP"; then
  say "正在安装 BiliTune 需要的组件…"
  .venv/bin/python -m pip install -q --disable-pip-version-check --upgrade pip >/dev/null 2>&1
  if ! .venv/bin/python -m pip install -q --disable-pip-version-check -e .; then
    dialog "安装组件失败，请检查网络后重新双击 BiliTune。"
    exit 1
  fi
  cp pyproject.toml "$STAMP"
  touch .venv/.ytdlp-updated
fi

# 3. 每周更新一次 yt-dlp（B 站经常调整，旧版本容易下载失败）；失败不影响使用
if [ -z "$(find .venv/.ytdlp-updated -mtime -7 2>/dev/null)" ]; then
  say "正在检查 yt-dlp 更新…"
  .venv/bin/python -m pip install -q --disable-pip-version-check --upgrade yt-dlp >/dev/null 2>&1 && touch .venv/.ytdlp-updated
fi

# 4. FFmpeg
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  say "没有找到 FFmpeg（转换音频需要它）。"
  if command -v brew >/dev/null 2>&1; then
    printf '是否现在用 Homebrew 安装 FFmpeg？[Y/n] '
    read -r ans
    case "$ans" in
      n|N) ;;
      *) brew install ffmpeg ;;
    esac
  else
    dialog "需要安装 FFmpeg 才能转换音频。\n\n请参考 BiliTune 说明里的“安装 FFmpeg”一节，安装后重新双击 BiliTune。网页界面仍会打开，并显示缺少什么。"
  fi
fi

# 5. 打开网页界面（关闭这个窗口即退出）
ARGS=()
[ -n "$BILITUNE_NO_BROWSER" ] && ARGS+=(--no-browser)
exec .venv/bin/bilitune web "${ARGS[@]}"
