"""落點模型：由歷年門檻的「全國名次」預測下一年每一關的最低級分，並給出機率分布。

想法
1. 級分會受題目難易影響，名次不會。先把每年門檻換成該組合的累計人數位置，再取歷年加權平均。
2. 在這個基準上，用梯度提升樹學「修正量」：名額與倍率變動、去年暴漲暴跌、同系其他關卡、
   同校同系的其他分組、學校整體水準。換了採計科目而沒有歷史的關卡，也靠這些推估。
3. 誤差大小另外建模；誤差形狀與機率校正都取自「只用過去資料往前預測」的實際失誤，不假設常態。
4. 名次分布換回目標年度的級分，得到每個級分成為門檻的機率。

位置一律用 z 表示：z = 標準常態反函數(1 − 名次比例)，越大越前面。
"""
from __future__ import annotations

import math
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import ceec  # noqa: E402
from panel import ACADEMIC, YEARS, base_name  # noqa: E402

ND = NormalDist()
DECAY = 0.8            # 每早一年，權重乘 0.8
SEEDS = 3
RHO = 0.27             # 同一校系各關預測誤差的相關（114、115 年回測殘差）
FIRST = 112            # 最早可當訓練目標的年度（至少要有一年歷史）
FEATURES = (
    ["gap_last", "spread", "d_seats", "d_total", "d_last", "n_hist",
     "other", "overlap", "sibling", "school", "base",
     "log_seats", "log_quota", "log_mult", "is_last", "order", "n_stage", "n_subj", "unfilled", "n_extra"]
    + [f"has_{s}" for s in ACADEMIC])


def clip(p):
    return min(max(p, 1e-6), 1 - 1e-6)


@lru_cache(maxsize=None)
def position(year, subjects, grade):
    return ND.inv_cdf(clip(1 - ceec.table(year, subjects).middle(int(grade))))


@lru_cache(maxsize=None)
def edges(year, subjects):
    """edges[g] 是 g 級分這一群的下緣；最後一格是滿級分的上緣。"""
    t = ceec.table(year, subjects)
    return np.array([ND.inv_cdf(clip(1 - n / t.total)) for n in t.above])


def to_grade(year, subjects, z):
    e = edges(year, subjects)
    return int(min(max(np.searchsorted(e, z, side="right") - 1, 0), len(e) - 2))


class History:
    """某個年度之前就已公開的門檻。建立時就把之後的年度排除，避免偷看答案。"""

    def __init__(self, depts, before):
        self.last = before - 1
        self.dept, self.family, school = {}, defaultdict(list), defaultdict(list)
        for d in depts:
            if d.year >= before:
                continue
            self.dept[d.year, d.key] = d
            self.family[d.year, self._family(d)].append(d)
            if d.year == self.last:
                school[d.key[0]] += [position(d.year, s.subjects, s.grade)
                                     for s in d.stages if s.grade is not None]
        self.school = {k: float(np.mean(v)) for k, v in school.items() if v}

    @staticmethod
    def _family(d):
        return d.key[0], base_name(d.key[1]), d.key[2]

    def years(self):
        return range(self.last, YEARS[0] - 1, -1)

    def features(self, d, s, table_year):
        """回傳 (特徵, 基準 z)。table_year 是用來表示級分的分布年度。"""
        nan = float("nan")
        total = ceec.table(table_year, s.subjects).total
        seats = math.log(max(d.quota, 1) * s.mult)
        same, other, overlap, sibling = {}, [], [], []
        unfilled = appeared = 0
        mine = set(s.subjects.split("+"))
        for y in self.years():
            p = self.dept.get((y, d.key))
            if p:
                appeared += 1
                for q in p.stages:
                    if q.grade is None:
                        unfilled += 1
                        continue
                    z = position(y, q.subjects, q.grade)
                    if q.subjects == s.subjects:
                        # 同一年有兩關同科目時，取倍率最接近的那關
                        if y not in same or abs(q.mult - s.mult) < abs(same[y][3] - s.mult):
                            same[y] = (z, math.log(max(p.quota, 1) * q.mult),
                                       math.log(ceec.table(y, q.subjects).total), q.mult, float(q.last))
                    else:
                        other.append(z)
                        if mine & set(q.subjects.split("+")):
                            overlap.append(z)
            for p in self.family.get((y, self._family(d)), ()):
                if p.key != d.key:
                    sibling += [position(y, q.subjects, q.grade) for q in p.stages
                                if q.grade is not None and (q.last or q.subjects == s.subjects)]

        def mean(v):
            return float(np.mean(v)) if v else nan

        f = dict(other=mean(other), overlap=mean(overlap), sibling=mean(sibling),
                 school=self.school.get(d.key[0], nan))
        if same:
            ys = sorted(same, reverse=True)
            w = np.array([DECAY ** (self.last - y) for y in ys])
            w /= w.sum()
            z, st, tt, _, la = np.array([same[y] for y in ys]).T
            avg = float(w @ z)
            d_total = math.log(total) - float(w @ tt)
            # 應考人數變多時，同樣的名次會落在比較前面的百分比
            base = ND.inv_cdf(clip(1 - (1 - ND.cdf(avg)) * math.exp(-d_total)))
            f.update(gap_last=float(z[0]) - avg, spread=float(z.std()) if len(z) > 1 else nan,
                     d_seats=seats - float(w @ st), d_total=d_total, d_last=float(s.last) - float(w @ la))
        else:
            base = next((f[k] for k in ("overlap", "other", "sibling", "school") if f[k] == f[k]), 0.0)
            f.update(gap_last=nan, spread=nan, d_seats=nan, d_total=nan, d_last=nan)
        for k in ("other", "overlap", "sibling", "school"):
            f[k] -= base
        f.update(n_hist=len(same), base=base, log_seats=seats, log_quota=math.log(max(d.quota, 1)),
                 log_mult=math.log(s.mult), is_last=float(s.last), order=s.order, n_stage=len(d.stages),
                 n_subj=len(mine), unfilled=unfilled / max(appeared, 1), n_extra=len(d.other))
        for a in ACADEMIC:
            f[f"has_{a}"] = float(a in mine)
        return [f[k] for k in FEATURES], base


def dataset(depts, year, table_year=None, targets=True):
    """某年度的所有關卡。targets=False 用於真正的預測，此時不需要（也不會讀）當年門檻。"""
    table_year = table_year or year
    hist = History(depts, year)
    rows = []
    for d in depts:
        if d.year != year:
            continue
        for s in d.stages:
            if targets and s.grade is None:
                continue
            x, base = hist.features(d, s, table_year)
            rows.append((d, s, x, base, position(year, s.subjects, s.grade) if targets else None))
    return rows


GRID = np.linspace(0, 1, 201)


def role(d, s):
    """關卡類型：唯一一關、多關的末關、前面的關卡。校正時分開處理。"""
    return "only" if len(d.stages) == 1 else "final" if s.last else "early"


def _booster(seed, **k):
    from sklearn.ensemble import HistGradientBoostingRegressor

    args = dict(loss="absolute_error", max_iter=300, learning_rate=0.04, max_leaf_nodes=12,
                min_samples_leaf=25, l2_regularization=5.0, max_features=0.4)
    return HistGradientBoostingRegressor(random_state=seed, **{**args, **k})


class Placement:
    """fit() 吃 dataset() 的結果；predict() 回傳每一關的 z 中位數與誤差尺度。"""

    def fit(self, rows):
        x = np.array([r[2] for r in rows], float)
        base = np.array([r[3] for r in rows])
        z = np.array([r[4] for r in rows])
        years = np.array([r[0].year for r in rows])

        def train(m, seed):
            return _booster(seed).fit(x[m], (z - base)[m])

        every = np.ones(len(rows), bool)
        self.models = [train(every, s) for s in range(SEEDS)]
        # 誤差取自「真的往前預測」：用 y 年以前的資料預測 y 年。
        # 門檻每年會集體漲跌（112 年普遍後退、114 與 115 年普遍前進），放榜前無法得知，
        # 但這樣取誤差，機率就會把這種失誤算進去；改用留一年的方式會過度樂觀。
        # 只有一年可訓練時沒有往前預測可用，改為整系留出。
        mu = np.full(len(rows), np.nan)
        span = np.unique(years)
        if len(span) > 1:
            for y in span[1:]:
                mu[years == y] = base[years == y] + train(years < y, 0).predict(x[years == y])
        else:
            keys = sorted({r[0].key for r in rows})
            part = {k: i % 4 for i, k in enumerate(keys)}
            fold = np.array([part[r[0].key] for r in rows])
            for f in range(4):
                mu[fold == f] = base[fold == f] + train(fold != f, 0).predict(x[fold == f])
        ok = ~np.isnan(mu)
        res = (z - mu)[ok]
        self.scale = _booster(0, loss="squared_error", max_iter=120, max_leaf_nodes=8, min_samples_leaf=60)
        self.scale.fit(x[ok], np.log(np.abs(res) + 0.02))
        size = np.exp(self.scale.predict(x[ok]))
        self.shape = np.sort(res / size)
        self._calibrate([r for r, k in zip(rows, ok) if k], mu[ok], size)
        return self

    def _calibrate(self, rows, mu, sigma):
        """用往前預測的結果檢查「說 30% 是否真的 30%」，差多少就照差的方向修正。

        答案落在預測分布的哪一段，照理應該平均；GRID 上的對照表把它拉回平均。
        """
        self.fix = {}
        spans = defaultdict(list)
        for (d, s, *_), m, sg in zip(rows, mu, sigma):
            c = self._raw(d.year, s.subjects, m, sg)
            g = int(s.grade)
            spans[role(d, s)].append((c[g], max(c[g + 1], c[g] + 1e-9)))
        for k, v in spans.items():
            lo, hi = np.array(v).T
            curve = np.array([np.clip((u - lo) / (hi - lo), 0, 1).mean() for u in GRID])
            curve[0], curve[-1] = 0.0, 1.0
            self.fix[k] = np.maximum.accumulate(curve)

    def predict(self, rows):
        x = np.array([r[2] for r in rows], float)
        mu = np.array([r[3] for r in rows]) + np.mean([m.predict(x) for m in self.models], 0)
        return mu, np.exp(self.scale.predict(x))

    def cdf(self, t):
        """標準化殘差的經驗累積分布（線性內插）。"""
        q = (np.arange(len(self.shape)) + 0.5) / len(self.shape)
        return np.interp(t, self.shape, q, left=0.0, right=1.0)

    def _raw(self, year, subjects, mu, sigma):
        c = self.cdf((edges(year, subjects) - mu) / sigma)
        c[0], c[-1] = 0.0, 1.0
        return c

    def grades(self, year, subjects, mu, sigma, kind):
        """每個級分成為門檻的機率，index 就是級分。kind 見 role()。"""
        return np.diff(np.interp(self._raw(year, subjects, mu, sigma), GRID, self.fix[kind]))


NODES, WEIGHTS = np.polynomial.hermite_e.hermegauss(15)
WEIGHTS = WEIGHTS / WEIGHTS.sum()


def combine(ps, rho=RHO):
    """各關都到門檻的機率。誤差有共同因素（整個系變熱門），所以不能直接相乘。"""
    ps = [clip(p) for p in ps]
    if not ps:
        return 1.0
    a, b = math.sqrt(rho), math.sqrt(1 - rho)
    q = np.array([ND.inv_cdf(p) for p in ps])
    return float(sum(w * math.prod(ND.cdf((v - a * t) / b) for v in q) for t, w in zip(NODES, WEIGHTS)))
