"""把甄選會「各校系篩選標準一覽表」圖片還原成表格。

流程：
  1. 找橫線 → 每一列的上下界（列帶）。
  2. 每一列帶內找直線（整條列帶高度都是深色的直行）→ 格子的左右界。
  3. 每一列重排成一張乾淨長條圖（去底色、去格線、格子之間留大空白、放大），交給 Windows OCR（ocr.ps1）。
  4. OCR 的字依位置放回格子；「--」「*」這種 OCR 讀不出來的符號，改用像素判斷。

這裡只負責「圖 → 格子文字」，欄位意義與檢查在 official.py。
"""
from __future__ import annotations

import re

import numpy as np
from PIL import Image

DARK = 110      # 灰階低於這個值算深色（格線是黑色，底色是淺粉紅／淺藍／灰）
INK = 150       # 字的顏色門檻
GAP = 48        # 重排時格子之間留的空白（原圖像素）
PAD = 8
MAX_DIM = 9800  # Windows OCR 的圖片單邊上限是 10000


def load_gray(path):
    im = Image.open(path)
    if im.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", im.size, "white")
        im = im.convert("RGBA")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    return np.array(im.convert("L"))


def _group(idx, gap=2):
    out = []
    for i in idx:
        if out and i - out[-1][-1] <= gap:
            out[-1].append(i)
        else:
            out.append([i])
    return [(g[0], g[-1]) for g in out]


def find_rows(gray):
    """回傳所有列帶 [{"y": (y0, y1), "boxes": [(x0, x1), ...]}]，由上而下。"""
    dark = gray < DARK
    h, w = dark.shape
    # 列分隔線要幾乎橫跨整張表；APCS、術科列內部上下兩層之間那種只畫一半的線不能算
    lines = _group(np.where(dark.sum(axis=1) > w * 0.6)[0])
    rows = []
    for (a0, a1), (b0, b1) in zip(lines, lines[1:]):
        y0, y1 = a1 + 1, b0 - 1
        if y1 - y0 < 10 or y1 - y0 > 200:
            continue
        frac = dark[y0:y1].mean(axis=0)
        seps = _group(np.where(frac > 0.92)[0])
        boxes = [(int(s[1]) + 1, int(e[0]) - 1) for s, e in zip(seps, seps[1:]) if e[0] - s[1] > 4]
        if len(boxes) >= 3:
            rows.append({"y": (int(y0), int(y1)), "boxes": boxes})
    return rows


def text_height(gray, rows):
    """估計單行字高（取所有列帶高度的中位數附近），用來決定放大倍數。"""
    hs = sorted(r["y"][1] - r["y"][0] for r in rows)
    return hs[len(hs) // 4] if hs else 20


def cell_ink(gray, row, i):
    y0, y1 = row["y"]
    x0, x1 = row["boxes"][i]
    return gray[y0 + 1:y1, x0 + 1:x1] < INK


def symbol(gray, row, i, band):
    """空格／「--」／「*」／其他文字。只看筆畫大小形狀，不靠 OCR。
    band 是單行列帶的高度（兩行高的列也用它當基準，否則小字會被當成星號）。
    以 115 年臺大那張為例（band 27）：星號約 8×7、數字高約 13、「--」高約 2。"""
    ink = cell_ink(gray, row, i)
    if ink.sum() < 3:
        return ""
    ys, xs = np.where(ink)
    bh, bw = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    if bh <= max(3, band * 0.12) and bw >= bh * 2.5:
        return "--"
    if bh <= band * 0.38 and bw <= band * 0.38:
        return "*"
    return None


def make_strips(gray, rows, out_dir, stem, scale):
    """每一列重排成長條圖。回傳 [{"path", "spans"}]，spans 是每一格在長條圖裡的 x 範圍（原圖像素）。"""
    metas = []
    for i, row in enumerate(rows):
        y0, y1 = row["y"]
        pieces, spans, x = [], [], PAD
        for x0, x1 in row["boxes"]:
            cell = gray[y0 + 1:y1, x0 + 1:x1]
            cell = np.where(cell < INK, 0, 255).astype(np.uint8)
            pieces.append((x, cell))
            spans.append((x, x + cell.shape[1]))
            x += cell.shape[1] + GAP
        h = (y1 - y0) + PAD * 2
        canvas = np.full((h, x + PAD), 255, np.uint8)
        for px, cell in pieces:
            canvas[PAD:PAD + cell.shape[0], px:px + cell.shape[1]] = cell
        img = Image.fromarray(canvas)
        s = min(scale, MAX_DIM / canvas.shape[1])      # Windows OCR 單邊上限 10000 像素
        img = img.resize((max(1, int(canvas.shape[1] * s)), max(1, int(h * s))), Image.LANCZOS)
        path = out_dir / f"{stem}_r{i:03d}.png"
        img.save(path)
        metas.append({"path": str(path), "spans": spans, "scale": s})
    return metas


# ── 兩層格子（APCS、術科、音樂…）─────────────────────────────
def guillotine(dark, x0, x1, y0, y1, depth=0):
    """把一個格子依格線遞迴切到最小：先找橫跨整格的橫線，切不動再找貫穿整格的直線。
    例：APCS 的檢定格上層是「國｜英｜數A」三格、下層合併成一格 → 先橫切成上下，上層再直切成三格。
    回傳 [(x0, x1, y0, y1)]（不含格線）。"""
    x0, x1, y0, y1 = int(x0), int(x1), int(y0), int(y1)     # numpy 整數存不進 JSON
    if depth > 6 or x1 - x0 < 4 or y1 - y0 < 4:
        return [(x0, x1, y0, y1)] if x1 - x0 >= 4 and y1 - y0 >= 4 else []
    sub = dark[y0:y1 + 1, x0:x1 + 1]
    for axis in (1, 0):                       # 先橫切（每一列都很黑），再直切（每一行都很黑）
        frac = sub.mean(axis=axis)
        lines = _group(np.where(frac > 0.92)[0])
        cuts, start = [], 0
        for a, b in lines:
            if a - start >= 4:
                cuts.append((start, a - 1))
            start = b + 1
        if len(frac) - start >= 4:
            cuts.append((start, len(frac) - 1))
        if len(cuts) > 1 or (cuts and (cuts[0][0] > 0 or cuts[-1][1] < len(frac) - 1)):
            out = []
            for a, b in cuts:
                if axis == 1:
                    out += guillotine(dark, x0, x1, y0 + a, y0 + b, depth + 1)
                else:
                    out += guillotine(dark, x0 + a, x0 + b, y0, y1, depth + 1)
            return out
    return [(x0, x1, y0, y1)]


def rect_symbol(gray, rect, band):
    """同 symbol()，但對任意矩形。"""
    x0, x1, y0, y1 = rect
    ink = gray[y0 + 1:y1, x0 + 1:x1] < INK
    if ink.sum() < 3:
        return ""
    ys, xs = np.where(ink)
    bh, bw = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    if bh <= max(3, band * 0.12) and bw >= bh * 2.5:
        return "--"
    if bh <= band * 0.38 and bw <= band * 0.38:
        return "*"
    return None


def make_rect_strips(gray, lines, out_dir, stem, scale):
    """任意矩形排成長條圖：lines 是 [[rect, ...], ...]，每個內層清單變成一張長條圖（矩形左右排開）。
    回傳格式和 make_strips 一樣，可以直接用 fill_cells。"""
    metas = []
    for i, rects in enumerate(lines):
        if not rects:
            metas.append(None)
            continue
        pieces, spans, x = [], [], PAD
        for x0, x1, y0, y1 in rects:
            cell = gray[y0 + 1:y1, x0 + 1:x1]
            cell = np.where(cell < INK, 0, 255).astype(np.uint8)
            pieces.append((x, cell))
            spans.append((x, x + cell.shape[1]))
            x += cell.shape[1] + GAP
        h = max(c.shape[0] for _, c in pieces) + PAD * 2
        canvas = np.full((h, x + PAD), 255, np.uint8)
        for px, cell in pieces:
            top = PAD + (h - PAD * 2 - cell.shape[0]) // 2
            canvas[top:top + cell.shape[0], px:px + cell.shape[1]] = cell
        s = min(scale, MAX_DIM / canvas.shape[1], MAX_DIM / h)
        img = Image.fromarray(canvas).resize((max(1, int(canvas.shape[1] * s)), max(1, int(h * s))), Image.LANCZOS)
        path = out_dir / f"{stem}_{i:03d}.png"
        img.save(path)
        metas.append({"path": str(path), "spans": spans, "scale": s})
    return metas


VGAP = 40   # 直疊時格子之間留的空白（原圖像素）


def make_column_stacks(gray, rows, row_ids, n_cols, out_dir, stem, scale):
    """同一欄的格子上下疊成一張圖（格子之間留大空白），每一格自成獨立的一行或一段，
    OCR 不會把相鄰格子的字混在一起，兩行的格子也不會掉字。回傳 [{"path", "cells": [(列, 欄, y0, y1)], "scale"}]"""
    metas = []
    for j in range(n_cols):
        cells = []
        for r in row_ids:
            y0, y1 = rows[r]["y"]
            x0, x1 = rows[r]["boxes"][j]
            c = gray[y0 + 1:y1, x0 + 1:x1]
            cells.append((r, np.where(c < INK, 0, 255).astype(np.uint8)))
        # 依高度切批，放大後不能超過 OCR 上限
        batch, h_sum = [], PAD
        batches = []
        for r, c in cells:
            if batch and (h_sum + c.shape[0] + VGAP) * scale > MAX_DIM:
                batches.append(batch)
                batch, h_sum = [], PAD
            batch.append((r, c))
            h_sum += c.shape[0] + VGAP
        if batch:
            batches.append(batch)
        for k, batch in enumerate(batches):
            width = max(c.shape[1] for _, c in batch) + PAD * 2
            height = sum(c.shape[0] + VGAP for _, c in batch) + PAD
            canvas = np.full((height, width), 255, np.uint8)
            spans, y = [], PAD
            for r, c in batch:
                canvas[y:y + c.shape[0], PAD:PAD + c.shape[1]] = c
                spans.append((r, j, y, y + c.shape[0]))
                y += c.shape[0] + VGAP
            s = min(scale, MAX_DIM / width, MAX_DIM / height)
            img = Image.fromarray(canvas).resize((max(1, int(width * s)), max(1, int(height * s))), Image.LANCZOS)
            path = out_dir / f"{stem}_c{j:02d}_{k}.png"
            img.save(path)
            metas.append({"path": str(path), "cells": spans, "scale": s})
    return metas


def fill_column_stacks(meta, ocr):
    """直疊圖的 OCR 結果 → {(列, 欄): 文字}"""
    s = meta["scale"]
    buckets = {(r, j): [] for r, j, _, _ in meta["cells"]}
    for text, x, y, w, h in ocr["words"]:
        cy = (y + h / 2) / s
        for r, j, a, b in meta["cells"]:
            if a - VGAP / 2 <= cy <= b + VGAP / 2:
                buckets[(r, j)].append((y / s, (y + h) / s, x, text))
                break
    return {k: _lines_to_text(v) for k, v in buckets.items()}


def _lines_to_text(words):
    words.sort()
    lines = []
    for top, bot, x, t in words:
        mid = (top + bot) / 2
        for ln in lines:
            if ln["top"] - 2 <= mid <= ln["bot"] + 2:
                ln["words"].append((x, t))
                ln["top"], ln["bot"] = min(ln["top"], top), max(ln["bot"], bot)
                break
        else:
            lines.append({"top": top, "bot": bot, "words": [(x, t)]})
    lines.sort(key=lambda ln: ln["top"])
    return re.sub(r"\s+", "", "".join(t for ln in lines for _, t in sorted(ln["words"])))


def fill_cells(meta, ocr):
    """一張長條圖的 OCR 結果 → 每一格的文字。同一格裡先分行、再由左到右。"""
    scale = meta["scale"]
    cells = [[] for _ in meta["spans"]]
    for text, x, y, w, h in ocr["words"]:
        cx = (x + w / 2) / scale
        for i, (a, b) in enumerate(meta["spans"]):
            if a - GAP / 2 <= cx <= b + GAP / 2:
                cells[i].append((y / scale, (y + h) / scale, x, text))
                break
    out = []
    for c in cells:
        c.sort()
        lines = []
        for top, bot, x, t in c:
            mid = (top + bot) / 2
            for ln in lines:
                if ln["top"] - 2 <= mid <= ln["bot"] + 2:
                    ln["words"].append((x, t))
                    ln["top"], ln["bot"] = min(ln["top"], top), max(ln["bot"], bot)
                    break
            else:
                lines.append({"top": top, "bot": bot, "words": [(x, t)]})
        lines.sort(key=lambda ln: ln["top"])
        out.append("".join(t for ln in lines for _, t in sorted(ln["words"])))
    return [re.sub(r"\s+", "", s) for s in out]
