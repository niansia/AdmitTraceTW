"""產生核對用的對照圖：每一列上面是官方原圖、下面是轉出來的文字（排在同樣的格子位置）。

    python tools/official/proof.py 115                 # 只畫需要看的列（待確認、辨識不一致）
    python tools/official/proof.py 115 --all           # 每一列都畫
    python tools/official/proof.py 115 --source 台灣大學.png

輸出到 data/official/proof/<年>/，每張 8 列。黃底＝兩次辨識結果不一致的格子，紅底＝自動檢查沒過的列。
    python tools/official/proof.py 115 --unverified    # Claude 還沒核對的列（逐校核對用）
加 --other 會連其他版型（APCS、術科）一起畫。
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, read_csv  # noqa: E402
from official import column_map, load_fixes, load_side, row_from_side  # noqa: E402

FONT = "C:/Windows/Fonts/msjh.ttc"
PER_SHEET = 8
KEEP = lambda field: True   # noqa: E731  全部欄位都畫（含檢定標準）


def render_row(img, row, cols, highlight, bad):
    """回傳 (原圖列, 轉寫列)，只保留 cols 這些格子，水平接起來。"""
    y0, y1 = row["y"]
    h = y1 - y0 + 2
    pieces_o, pieces_t = [], []
    size = max(12, int(min(h, 32) * 0.55))
    font = ImageFont.truetype(FONT, size)
    for i in cols:
        x0, x1 = row["boxes"][i]
        w = x1 - x0 + 2
        o = img.crop((x0 - 1, y0 - 1, x1 + 1, y1 + 1))
        t = Image.new("RGB", (w, h), (255, 244, 176) if i in highlight else ((255, 228, 228) if bad else "white"))
        d = ImageDraw.Draw(t)
        text = row["cells"][i] if i < len(row["cells"]) else ""
        # 太長就縮字
        f = font
        while f.size > 9 and d.textlength(text, font=f) > w - 4:
            f = ImageFont.truetype(FONT, f.size - 1)
        tw = d.textlength(text, font=f)
        d.text(((w - tw) / 2, (h - f.size) / 2 - 1), text, fill="black", font=f)
        d.rectangle((0, 0, w - 1, h - 1), outline=(170, 170, 170))
        pieces_o.append(o)
        pieces_t.append(t)
    def hcat(ps):
        out = Image.new("RGB", (sum(p.width for p in ps) + 2 * (len(ps) - 1), h), (60, 60, 60))
        x = 0
        for p in ps:
            out.paste(p, (x, 0))
            x += p.width + 2
        return out
    return hcat(pieces_o), hcat(pieces_t)


def main():
    args = sys.argv[1:]
    year = args[0]
    show_all = "--all" in args
    only = args[args.index("--source") + 1] if "--source" in args else None
    side = load_side(year)
    fixes = load_fixes(int(year))
    out_dir = DATA / "official" / "proof" / year
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()
    total = 0
    for source, sheet in side.items():
        if only and source != only:
            continue
        img = Image.open(DATA / "official_raw" / year / source).convert("RGB")
        picked = []
        for idx, v in sorted(sheet["rows"].items(), key=lambda kv: int(kv[0])):
            rec, cells = row_from_side(int(year), source, sheet["meta"], int(idx), v, fixes.get((source, int(idx)), {}))
            row = {"y": v["y"], "boxes": v["boxes"], "cells": cells}
            if v["kind"] == "other" and "--other" not in args:
                continue     # 對不起來的其他版型另外處理
            if "--unverified" in args:
                need = not rec.get("verified_by")
            else:
                need = rec["status"] == "review" or (rec.get("uncertain") and rec["status"] != "verified")
            if show_all or need:
                picked.append((idx, row, rec))
        for s in range(0, len(picked), PER_SHEET):
            chunk = picked[s:s + PER_SHEET]
            bands = []
            for idx, row, rec in chunk:
                colmap, _ = column_map(len(row["boxes"]))
                if colmap:
                    cols = [i for i, f in colmap.items() if KEEP(f)]
                    highlight = {i for i, f in colmap.items() if f in (rec.get("uncertain") or "").split(",")}
                else:
                    cols = list(range(len(row["boxes"])))
                    highlight = set()
                o, t = render_row(img, row, cols, highlight, rec.get("status") == "review")
                label = Image.new("RGB", (70, o.height + t.height + 2), "white")
                ImageDraw.Draw(label).text((4, 4), f"#{idx}", fill=(180, 0, 0), font=ImageFont.truetype(FONT, 18))
                band = Image.new("RGB", (label.width + o.width, label.height + 8), "white")
                band.paste(label, (0, 0))
                band.paste(o, (label.width, 0))
                band.paste(t, (label.width, o.height + 2))
                bands.append(band)
            sheet = Image.new("RGB", (max(b.width for b in bands), sum(b.height for b in bands)), "white")
            y = 0
            for b in bands:
                sheet.paste(b, (0, y))
                y += b.height
            name = f"{Path(source).stem}_{s // PER_SHEET + 1:02d}.png"
            sheet.save(out_dir / name)
            total += 1
    print(f"{total} 張對照圖 → {out_dir}")


if __name__ == "__main__":
    main()
