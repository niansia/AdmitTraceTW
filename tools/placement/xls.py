"""只讀儲存格數值與文字的極簡 .xls（OLE2 + BIFF8）讀取器，免安裝套件。

大考中心的統計表是舊版 .xls；這裡只支援用得到的紀錄種類，遇到不認得的格式直接報錯。
"""
from __future__ import annotations

import struct

END = 0xFFFFFFFE


def _stream(data):
    """從 OLE2 容器取出 Workbook 資料流。"""
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("不是 OLE2 檔案")
    size = 1 << struct.unpack_from("<H", data, 30)[0]
    mini = 1 << struct.unpack_from("<H", data, 32)[0]
    dir_start, = struct.unpack_from("<I", data, 48)
    cutoff, mfat_start = struct.unpack_from("<II", data, 56)
    difat_start, difat_n = struct.unpack_from("<II", data, 68)

    def sector(i):
        return data[(i + 1) * size:(i + 2) * size]

    difat = list(struct.unpack_from("<109I", data, 76))
    for _ in range(difat_n):
        block = struct.unpack(f"<{size // 4}I", sector(difat_start))
        difat += block[:-1]
        difat_start = block[-1]
    fat = []
    for i in difat:
        if i < 0xFFFFFFFA:
            fat += struct.unpack(f"<{size // 4}I", sector(i))

    def chain(i, table, read):
        out, seen = [], set()
        while i < 0xFFFFFFFA:
            if i in seen:
                raise ValueError("磁區鏈結成環")
            seen.add(i)
            out.append(read(i))
            i = table[i]
        return b"".join(out)

    entries = chain(dir_start, fat, sector)
    root = target = None
    for k in range(0, len(entries), 128):
        e = entries[k:k + 128]
        n, = struct.unpack_from("<H", e, 64)
        name = e[:max(n - 2, 0)].decode("utf-16-le")
        start, length = struct.unpack_from("<II", e, 116)
        if e[66] == 5:
            root = start
        if name in ("Workbook", "Book"):
            target = start, length
    if target is None:
        raise ValueError("找不到 Workbook")
    start, length = target
    if length >= cutoff:
        return chain(start, fat, sector)[:length]
    box = chain(root, fat, sector)
    raw = chain(mfat_start, fat, sector)
    mfat = struct.unpack(f"<{len(raw) // 4}I", raw)
    return chain(start, mfat, lambda i: box[i * mini:(i + 1) * mini])[:length]


def _records(buf):
    pos = 0
    while pos + 4 <= len(buf):
        kind, n = struct.unpack_from("<HH", buf, pos)
        yield pos, kind, buf[pos + 4:pos + 4 + n]
        pos += 4 + n


class _Parts:
    """跨 CONTINUE 紀錄讀共用字串表；字元資料被切斷時，下一段開頭會重放一個旗標。"""

    def __init__(self, parts):
        self.parts, self.i, self.p = parts, 0, 0

    def take(self, n):
        out = b""
        while n:
            if self.p >= len(self.parts[self.i]):
                self.i, self.p = self.i + 1, 0
            piece = self.parts[self.i][self.p:self.p + n]
            out += piece
            self.p += len(piece)
            n -= len(piece)
        return out

    def text(self, count, wide):
        out = ""
        while count:
            if self.p >= len(self.parts[self.i]):
                self.i, self.p = self.i + 1, 0
                wide = self.take(1)[0] & 1
            width = 2 if wide else 1
            n = min(count, (len(self.parts[self.i]) - self.p) // width)
            if not n:
                raise ValueError("共用字串切在字元中間")
            out += self.take(n * width).decode("utf-16-le" if wide else "latin-1")
            count -= n
        return out


def _strings(parts):
    r = _Parts(parts)
    _, unique = struct.unpack("<II", r.take(8))
    out = []
    for _ in range(unique):
        count, flag = struct.unpack("<HB", r.take(3))
        runs = struct.unpack("<H", r.take(2))[0] if flag & 8 else 0
        ext = struct.unpack("<I", r.take(4))[0] if flag & 4 else 0
        out.append(r.text(count, flag & 1))
        r.take(runs * 4 + ext)
    return out


def _rk(v):
    if v & 2:
        num = float(struct.unpack("<i", struct.pack("<I", v))[0] >> 2)
    else:
        num = struct.unpack("<d", struct.pack("<Q", (v & 0xFFFFFFFC) << 32))[0]
    return num / 100 if v & 1 else num


def read(path):
    """回傳 [(工作表名稱, {(列, 欄): 值})]，列欄從 0 起算。"""
    with open(path, "rb") as f:
        buf = _stream(f.read())
    recs = list(_records(buf))
    if struct.unpack_from("<H", recs[0][2])[0] != 0x0600:
        raise ValueError("只支援 BIFF8")
    sheets, sst = [], []
    for k, (_, kind, body) in enumerate(recs):
        if kind == 0x85:
            pos, _, _, n, wide = struct.unpack_from("<IBBBB", body)
            name = body[8:8 + n * (2 if wide & 1 else 1)]
            sheets.append((pos, name.decode("utf-16-le" if wide & 1 else "latin-1")))
        elif kind == 0xFC:
            parts = [body]
            while recs[k + len(parts)][1] == 0x3C:
                parts.append(recs[k + len(parts)][2])
            sst = _strings(parts)
        elif kind == 0x0A:
            break
    at = {pos: k for k, (pos, _, _) in enumerate(recs)}
    out = []
    for start, name in sheets:
        cells, depth = {}, 0
        for _, kind, body in recs[at[start]:]:
            if kind == 0x809:
                depth += 1
            elif kind == 0x0A:
                depth -= 1
                if not depth:
                    break
            elif depth != 1:
                continue  # 內嵌圖表
            elif kind == 0x203:
                r, c, _, v = struct.unpack("<HHHd", body)
                cells[r, c] = v
            elif kind == 0x27E:
                r, c, _, v = struct.unpack("<HHHI", body)
                cells[r, c] = _rk(v)
            elif kind == 0xBD:
                r, c = struct.unpack_from("<HH", body)
                for j in range((len(body) - 6) // 6):
                    cells[r, c + j] = _rk(struct.unpack_from("<I", body, 6 + j * 6)[0])
            elif kind == 0xFD:
                r, c, _, i = struct.unpack("<HHHI", body)
                cells[r, c] = sst[i]
            elif kind == 0x06 and body[12:14] != b"\xff\xff":
                r, c, _, v = struct.unpack_from("<HHHd", body)
                cells[r, c] = v
        out.append((name, cells))
    return out
