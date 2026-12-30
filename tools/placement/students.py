"""模擬考生：用官方的組合分布反推各科相關，產生六科級分，供回測檢查機率準不準。

不使用任何真實考生資料。
"""
from __future__ import annotations

import numpy as np

import ceec
from panel import ACADEMIC


def _var(t):
    g = np.arange(t.top + 1)
    p = np.array(t.count) / t.total
    m = g @ p
    return ((g - m) ** 2) @ p


def correlation(year):
    """兩科總和的變異數 = 各自變異數 + 2 × 共變異數，由此解出相關係數。"""
    v = {s: _var(ceec.table(year, s)) for s in ACADEMIC}
    r = np.eye(6)
    for i, a in enumerate(ACADEMIC):
        for j in range(i):
            b = ACADEMIC[j]
            r[i, j] = r[j, i] = (_var(ceec.table(year, [a, b])) - v[a] - v[b]) / 2 / (v[a] * v[b]) ** 0.5
    w, q = np.linalg.eigh(r)
    r = q @ np.diag(np.maximum(w, 1e-3)) @ q.T
    d = np.sqrt(np.diag(r))
    return r / d / d[:, None]


def sample(year, n, seed=0):
    from scipy.special import ndtr

    u = ndtr(np.random.default_rng(seed).standard_normal((n, 6)) @ np.linalg.cholesky(correlation(year)).T)
    out = np.empty((n, 6), int)
    for i, s in enumerate(ACADEMIC):
        c = np.array(ceec.table(year, s).count)
        out[:, i] = np.searchsorted(np.cumsum(c) / c.sum(), u[:, i])
    return np.minimum(out, 15)
