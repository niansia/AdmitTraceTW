"""用歷年結果檢驗模型：預測某一年時，只給它那一年放榜前就能知道的資料。

    python tools/placement/backtest.py          # 約 20 秒，結果寫到 data/placement/backtest.json

A  去年級分      直接拿去年同一關的最低級分
B  去年名次      去年最低級分換成累計人數，再換回今年級分（大學問教學、甄戰的做法）
C  歷年名次      歷年名次加權平均
D  本模型
"""
from __future__ import annotations

import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import ceec  # noqa: E402
import panel  # noqa: E402
import students  # noqa: E402
from model import (FIRST, NODES, RHO, WEIGHTS, FEATURES, History, Placement, dataset, role,  # noqa: E402
                   to_grade)

OUT = panel.ROOT / "data/placement/backtest.json"
TESTS = panel.YEARS[2:]      # 至少要有一年可訓練、再往前一年可當歷史
BANDS = [("很有機會", 0.9, 1.01), ("偏有機會", 0.7, 0.9), ("五五波", 0.4, 0.7),
         ("有點拚", 0.15, 0.4), ("機會很低", -0.01, 0.15)]
PER_DEPT = 40
N_HIST, BASE = FEATURES.index("n_hist"), FEATURES.index("base")


def last_year(hist, d, s):
    """去年同一關（同科目、倍率最接近）的最低級分。"""
    p = hist.dept.get((hist.last, d.key))
    same = [q for q in p.stages if q.subjects == s.subjects and q.grade is not None] if p else []
    return min(same, key=lambda q: abs(q.mult - s.mult)).grade if same else None


def errors(pairs):
    e = np.abs(np.array([a - b for a, b in pairs]))
    return dict(n=len(e), mae=round(float(e.mean()), 3), exact=round(float((e == 0).mean()), 4),
                within1=round(float((e <= 1).mean()), 4), within2=round(float((e <= 2).mean()), 4),
                off4=round(float((e >= 4).mean()), 4))


def run(depts, year, data):
    model = Placement().fit([r for y in range(FIRST, year) for r in data[y]])
    hist, rows = History(depts, year), data[year]
    mu, sigma = model.predict(rows)
    out = []
    for (d, s, x, base, _), m, sg in zip(rows, mu, sigma):
        g0 = last_year(hist, d, s)
        pmf = model.grades(year, s.subjects, m, sg, role(d, s))
        out.append(dict(d=d, s=s, y=int(s.grade), n_hist=int(x[N_HIST]), pmf=pmf,
                        A=g0, B=None if g0 is None else ceec.convert(s.subjects, g0, year - 1, year),
                        C=to_grade(year, s.subjects, base) if x[N_HIST] else None,
                        D=int(np.searchsorted(np.cumsum(pmf), 0.5))))
    return out


def judge(year, rows, seed=0):
    """模擬考生逐系判斷：六科級分對每一關是否到門檻，並和真正結果比較。

    每系挑最後一關分數離「去年門檻」最近的一群人；挑選只用去年資料，不看預測也不看答案。
    """
    from scipy.special import ndtr, ndtri

    pool = students.sample(year, 6000, seed + year)
    col = {s: i for i, s in enumerate(panel.ACADEMIC)}
    rng = np.random.default_rng(seed)
    groups = {}
    for r in rows:
        groups.setdefault((r["d"].key), []).append(r)
    out = []
    for rs in groups.values():
        d = rs[0]["d"]
        if d.other or not d.resolved or len(rs) != len(d.stages) or any(r["A"] is None for r in rs):
            continue
        sums = {r["s"].subjects: pool[:, [col[x] for x in r["s"].subjects.split("+")]].sum(1) for r in rs}
        final = rs[-1]
        k = final["s"].subjects.count("+") + 1
        gap = np.abs(sums[final["s"].subjects] - final["A"])
        near = np.flatnonzero(gap <= 1 + k)
        if len(near) < PER_DEPT:
            continue
        who = rng.choice(near, PER_DEPT, replace=False)
        real = np.ones(PER_DEPT, bool)
        rule = {"A": real.copy(), "B": real.copy()}
        q = []
        for r in rs:
            x = sums[r["s"].subjects][who]
            real &= x >= r["y"]
            for m in rule:
                rule[m] &= x >= r[m]
            q.append(ndtri(np.clip(np.cumsum(r["pmf"])[x], 1e-6, 1 - 1e-6)))
        q = np.array(q)
        p = sum(w * np.prod(ndtr((q - math.sqrt(RHO) * t) / math.sqrt(1 - RHO)), 0)
                for t, w in zip(NODES, WEIGHTS))
        out.append((d.year, real, p, rule["A"], rule["B"]))
    return out


def summary(js):
    real, p, a, b = (np.concatenate([j[i] for j in js]) for i in (1, 2, 3, 4))
    bands = []
    for name, lo, hi in BANDS:
        m = (p >= lo) & (p < hi)
        # 同系的模擬考生彼此相關，誤差用「系」為單位的重抽估計
        bands.append(dict(name=name, share=round(float(m.mean()), 4), said=round(float(p[m].mean()), 4),
                          passed=round(float(real[m].mean()), 4)))
    return dict(depts=len(js), students=len(real),
                accuracy=dict(A=round(float((a == real).mean()), 4), B=round(float((b == real).mean()), 4),
                              D=round(float(((p >= 0.5) == real).mean()), 4)),
                brier=dict(A=round(float(((a - real * 1.0) ** 2).mean()), 4),
                           B=round(float(((b - real * 1.0) ** 2).mean()), 4),
                           D=round(float(((p - real) ** 2).mean()), 4)),
                false_safe=dict(A=round(float((~real)[a].mean()), 4), B=round(float((~real)[b].mean()), 4),
                                D90=round(float((~real)[p >= 0.9].mean()), 4)),
                # 推薦人數和 A 一樣多時，本模型推薦錯的比例（只看九成把握對其他方法不公平）
                false_same_n=dict(A=round(float((~real)[a].mean()), 4),
                                  D=round(float((~real)[np.argsort(-p, kind="stable")[:a.sum()]].mean()), 4)),
                bands=bands)


def one(year):
    depts = panel.load()
    rows = run(depts, year, {y: dataset(depts, y) for y in range(FIRST, year + 1)})
    return rows, judge(year, rows)


def main():
    depts = panel.load()
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    with ProcessPoolExecutor(len(TESTS)) as pool:
        runs, js = {}, {}
        for y, (rs, j) in zip(TESTS, pool.map(one, TESTS)):
            runs[y], js[y] = rs, j
    every = [r for rs in runs.values() for r in rs]
    # 四種方法必須比同一批關卡
    same = [r for r in every if r["A"] is not None]
    report = {"stages": {}, "no_history": {}, "coverage": {}, "students": {}}

    def add(name, rows):
        report["stages"][name] = {m: errors([(r[m], r["y"]) for r in rows]) for m in "ABCD"}

    for y in TESTS:
        add(str(y), [r for r in same if r["d"].year == y])
    for n in (1, 2, 3, 4):
        add(f"{n}科", [r for r in same if r["s"].subjects.count("+") == n - 1])
    add("末關", [r for r in same if r["s"].last])
    add("倍率有變", [r for r in same if abs(math.log(r["s"].mult) - _old_mult(runs, r, depts)) > 1e-9])
    add("全部", same)
    for y in TESTS:
        rows = [r for r in runs[y] if r["n_hist"] == 0]
        report["no_history"][str(y)] = errors([(r["D"], r["y"]) for r in rows])
    for y in TESTS:
        # 80% 區間實際包住答案的比例
        hit = []
        for r in runs[y]:
            c = np.cumsum(r["pmf"])
            lo, hi = np.searchsorted(c, 0.1), np.searchsorted(c, 0.9)
            hit.append((lo <= r["y"] <= hi, hi - lo + 1))
        report["coverage"][str(y)] = dict(inside=round(float(np.mean([h for h, _ in hit])), 4),
                                          width=round(float(np.mean([w for _, w in hit])), 2))
    for y in TESTS:
        report["students"][str(y)] = summary(js[y])
    report["students"]["全部"] = summary([j for y in TESTS for j in js[y]])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    show(report)


_HIST = {}


def _old_mult(runs, r, depts):
    d, s = r["d"], r["s"]
    if d.year not in _HIST:
        _HIST[d.year] = History(depts, d.year)
    p = _HIST[d.year].dept[d.year - 1, d.key]
    q = min((q for q in p.stages if q.subjects == s.subjects and q.grade is not None),
            key=lambda q: abs(q.mult - s.mult))
    return math.log(q.mult)


def show(report):
    label = dict(A="去年級分", B="去年名次", C="歷年名次", D="本模型")
    for name, ms in report["stages"].items():
        print(f"\n[{name}] {ms['A']['n']} 關")
        for m, e in ms.items():
            print(f"  {label[m]}  平均誤差 {e['mae']:.2f}  猜中 {e['exact']:.1%}  差1內 {e['within1']:.1%}"
                  f"  差2內 {e['within2']:.1%}  差4以上 {e['off4']:.1%}")
    print("\n沒有同科歷史的關卡", {k: (v["n"], v["mae"]) for k, v in report["no_history"].items()})
    print("80% 區間", report["coverage"])
    for y, s in report["students"].items():
        print(f"\n模擬考生 {y}：{s['depts']} 系、{s['students']} 人次  判對率 {s['accuracy']}  Brier {s['brier']}"
              f"  說會過卻沒過 {s['false_safe']}  推薦一樣多人時 {s['false_same_n']}")
        for b in s["bands"]:
            print(f"  {b['name']}  占 {b['share']:.1%}  預測 {b['said']:.1%}  實際 {b['passed']:.1%}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
