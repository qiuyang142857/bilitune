"""生成网页界面用的中文圆体子集（开发工具，运行时不需要）。

来源：Resource Han Rounded（思源柔黑体）CN v1.910，SIL OFL 1.1
      https://github.com/CyanoHao/Resource-Han-Rounded/releases/tag/v1.910 （RHR-CFF2-CN-1.910.7z）
字符：GB2312 一级常用汉字（3755 个）+ 界面与提示中出现的全部中文和符号。
输出：src/bilitune/web/fonts/rounded-cjk-{400,700}.woff2

用法（需要 fonttools 与 brotli，只在开发时安装）：
    python tools/build_cjk_font.py path/to/ResourceHanRoundedCN-VF.otf
界面文案改动后重新运行即可。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "bilitune" / "web" / "fonts"
WEIGHTS = (400, 700)


def gb2312_level1() -> set[str]:
    chars = set()
    for hi in range(0xB0, 0xD8):
        for lo in range(0xA1, 0xFF):
            try:
                chars.add(bytes([hi, lo]).decode("gb2312"))
            except UnicodeDecodeError:
                pass
    return chars


def ui_chars() -> set[str]:
    """界面 HTML 与 Python 源码里出现的所有非 ASCII 字符（中文、全角标点、箭头等）。"""
    chars = set()
    files = [ROOT / "src" / "bilitune" / "web" / "index.html", *sorted((ROOT / "src" / "bilitune").rglob("*.py"))]
    for f in files:
        chars |= {c for c in f.read_text(encoding="utf-8") if ord(c) > 127}
    return chars


def main(src: str) -> None:
    text = gb2312_level1() | ui_chars() | set("（）【】《》「」『』、。，！？：；“”‘’…—·～￥％＋－＝")
    text |= {chr(c) for c in range(0x3000, 0x3040)}  # 中文标点区
    OUT.mkdir(parents=True, exist_ok=True)
    # 先在可变字体上取子集（快得多），再固定字重；GPOS（字距）在原字体各母版间不一致会导致实例化失败，中文界面不需要，直接去掉
    base = TTFont(src)
    opts = subset.Options()
    opts.layout_features = ["locl"]
    opts.drop_tables += ["GPOS", "BASE", "VORG", "vhea", "vmtx", "VVAR"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    opts.hinting = False
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(text)))
    sub.subset(base)
    tmp = OUT / "_subset_vf.otf"
    base.save(tmp)
    for w in WEIGHTS:
        font = instancer.instantiateVariableFont(TTFont(tmp), {"wght": w, "ROND": 100})
        # 保持 CFF2 轮廓：CID 字体用 fontTools 转 CFF 会出错，而 Chrome/Edge/Safari/Firefox 都支持 CFF2
        out = OUT / f"rounded-cjk-{w}.woff2"
        font.flavor = "woff2"
        font.save(out)
        print(f"{out.name}: {out.stat().st_size // 1024} KB, {len(text)} 个字符")
    tmp.unlink()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
