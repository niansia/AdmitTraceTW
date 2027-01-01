"""產生下一年的落點預測檔 data/placement/<年>.json。

    python tools/placement/predict.py 116 --table 115

--table 是用哪一年的分布表示級分。學測放榜前只能用去年的（考生要先把級分換算成去年級分）；
放榜後把當年的累計表加進 fetch_ceec.py，改用 --table 116，預測就直接是當年級分。
今年的名額與倍率取自 settings_<年>.csv（見 brochure.py）；沒有這個檔案時沿用最近一年的設定。
教育部核定更名的校系，用 changes_<年>.json 已核對的對應接上舊系名的歷年門檻。
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import brochure  # noqa: E402
import ceec  # noqa: E402
import panel  # noqa: E402
from model import FIRST, FEATURES, RHO, Placement, combine, dataset, role  # noqa: E402

OUT = panel.ROOT / "data/placement"
N_HIST = FEATURES.index("n_hist")


def curve(pmf):
    """壓縮成 (起點級分, [達到該級分時過這一關的機率…])；起點以下約 0，結尾以上約 1。"""
    c = np.cumsum(pmf)
    lo = int(np.argmax(c >= 0.005))
    hi = int(np.argmax(c >= 0.995))
    return lo, [round(float(v), 3) for v in c[lo:hi + 1]]


def through(stage, grade):
    i = grade - stage["from"]
    return 0.0 if i < 0 else 1.0 if i >= len(stage["pass"]) else stage["pass"][i]


def chance(dept, scores, rho=RHO):
    """scores 例如 {"國": 13, "英": 12, …}。回傳各關都到門檻的機率；缺考採計科目時回傳 None。

    沒有算進去的：檢定標準、APCS／術科等其他關卡、末關同分時的超額篩選。
    """
    ps = []
    for s in dept["stages"]:
        names = s["subjects"].split("+")
        if any(scores.get(n) is None for n in names):
            return None
        ps.append(through(s, sum(scores[n] for n in names)))
    return combine(ps, rho) if ps else None


def renamed(year, now, last):
    """{今年代號: 去年的校系}。只認核定更名且一對一的校系，不從系名猜；對不上就停下來。"""
    path = OUT / f"changes_{year}.json"
    if not path.exists():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))["departments"]
    old, names = {d.uid: d for d in last}, {d.key for d in now}
    found = {}
    for d in now:
        r = rows.get(d.code)
        if not r or r["status"] != "renamed":
            continue
        p = old.get(r["previous"][0]) if len(r["previous"]) == 1 else None
        if (p is None or panel.identity(r["name"]) != d.key[1] or panel.identity(r["was_name"]) != p.key[1]
                or p.key[::2] != d.key[::2] or p.key in names or any(p is x for x in found.values())):
            raise ValueError(f"{d.code} {d.name} 的更名對應不符")
        found[d.uid] = p
    return found


def settings(year, depts):
    """回傳 (當年校系, {代號: 補充欄位}, 設定年度)。門檻一律清空，確保預測時讀不到答案。

    校系代碼每年重編，所以沿用前一年的校系另取代號「115:001592」，避免撞到今年別的系。
    """
    def blank(d, uid):
        return replace(d, year=year, uid=uid, over=False, stages=[replace(s, grade=None) for s in d.stages])

    now = [] if year in panel.YEARS else brochure.load(year)
    if not now:
        base = year if year in panel.YEARS else panel.YEARS[-1]
        return [blank(d, d.uid) for d in depts if d.year == base], {}, base
    last = panel.YEARS[-1]
    old = {d.key: d for d in depts if d.year == last}
    extra = {}
    former = renamed(year, now, old.values())
    for i, d in enumerate(now):
        e = extra[d.uid] = {"check": d.check}
        p = old.pop(d.key, None)
        if p:
            e["page"] = p.uid
        else:
            e["new"] = True
            if d.uid in former:
                # 查歷史時改用舊系名，顯示的校名系名仍是今年的
                p = old.pop(former[d.uid].key)
                e["former"] = {"page": p.uid, "name": p.name}
                now[i] = replace(d, key=p.key)
        if p:
            a, b = ([(s.subjects, s.mult) for s in x.stages] for x in (p, d))
            if a != b:
                e["changed"] = "mult" if [x[0] for x in a] == [x[0] for x in b] else "subjects"
    # 來源網站不列 APCS、術科與男女分列的校系；其餘對不到的視為停招或改名，不保留
    keep = [blank(d, f"{last}:{d.uid}") for d in old.values()
            if d.other or d.key[2] != "無" or "APCS" in d.name]
    for d in keep:
        extra[d.uid] = {"check": d.check, "page": d.uid.partition(":")[2], "setting_year": last}
    return now + keep, extra, year


def build(year, table_year):
    depts = panel.load()
    model = Placement().fit([r for y in range(FIRST, min(year, panel.YEARS[-1] + 1)) for r in dataset(depts, y)])
    future, extra, setting = settings(year, depts)
    rows = dataset([d for d in depts if d.year < year] + future, year, table_year, targets=False)
    mu, sigma = model.predict(rows)
    out = {}
    for (d, s, x, *_), m, sg in zip(rows, mu, sigma):
        pmf = model.grades(table_year, s.subjects, m, sg, role(d, s))
        c = np.cumsum(pmf)
        lo, ps = curve(pmf)
        e = out.setdefault(d.uid, dict(school=d.school, name=d.name, quota=d.quota, **extra.get(d.uid, {}), stages=[]))
        e["stages"].append({"subjects": s.subjects, "mult": s.mult, "last": s.last, "years": int(x[N_HIST]),
                            "mid": int(np.searchsorted(c, 0.5)), "low": int(np.searchsorted(c, 0.1)),
                            "high": int(np.searchsorted(c, 0.9)), "from": lo, "pass": ps})
        if d.other:
            e["other"] = d.other
        if not d.resolved:
            e["incomplete"] = True
    return dict(year=year, table_year=table_year, setting_year=setting, rho=RHO,
                history=[y for y in panel.YEARS if y < year], departments=out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("year", type=int)
    ap.add_argument("--table", type=int, help="用哪一年的級分表示，預設是現有最新一年")
    a = ap.parse_args()
    data = build(a.year, a.table or ceec.years()[-1])
    path = OUT / f"{a.year}.json"
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
                    encoding="utf-8", newline="\n")
    n = [s["years"] for d in data["departments"].values() for s in d["stages"]]
    kept = sum("setting_year" in d for d in data["departments"].values())
    print(f"{path.relative_to(panel.ROOT)}：{len(data['departments'])} 個校系、{len(n)} 關，"
          f"{path.stat().st_size / 1024:.0f} KB；{sum(v == 0 for v in n)} 關沒有同科歷史；"
          f"設定取自 {data['setting_year']} 年，其中 {kept} 個校系沿用前一年")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
