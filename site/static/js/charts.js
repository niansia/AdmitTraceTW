// 手寫 SVG 圖表（不載入任何圖表套件）。依容器實際寬度繪製，視窗大小改變時重畫。
// 規範：2px 線、≥8px 點、細灰格線、柱子寬 ≤ 24px 且頂端 4px 圓角、疊柱之間 2px 間隙、
//      每個標記都有 ≥ 24px 的感應區與鍵盤焦點提示、文字一律用文字色（不用資料色）。

import { h, s, attachTip, comboPlus, STAGE_NAMES, LABELS } from "./core.js";

function niceStep(range, target = 5) {
  const raw = range / target;
  for (const st of [1, 2, 5, 10, 20]) if (raw <= st) return st;
  return 50;
}

function ticks(lo, hi, target) {
  const st = niceStep(hi - lo, target);
  const out = [];
  for (let v = Math.ceil(lo / st) * st; v <= hi + 1e-9; v += st) out.push(v);
  return out;
}

/** 容器寬度改變就重畫 */
export function responsive(el, draw) {
  let w = 0;
  const run = () => {
    const nw = Math.round(el.clientWidth);
    if (nw && nw !== w) { w = nw; draw(nw); }
  };
  new ResizeObserver(run).observe(el);
  run();
  return () => { w = 0; run(); };
}

export function tip(title, rows, sub) {
  return [
    h("div", { class: "tt-title" }, title),
    ...rows.map(([key, value, label]) => h("div", { class: "tt-row" }, key, h("b", null, value), h("span", null, label))),
    sub ? h("div", { class: "tt-sub" }, sub) : null,
  ].filter(Boolean);
}
const keyLine = cls => h("span", { class: "key-line", style: `border-color: var(${cls})` });
export const keyBox = cls => h("span", { class: "key", style: `background: var(${cls})` });

/** 上端圓角、底部方角的柱子 */
export function barPath(x, y, w, hgt, r = 4) {
  if (hgt <= 0) return "";
  r = Math.min(r, w / 2, hgt);
  return `M${x},${y + hgt}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + hgt}Z`;
}

// ── 歷年門檻走勢（單一序列折線） ─────────────────────────
export function trendChart(el, series, { years, you }) {
  const pts = series.points;
  // 即使整年沒有可用資料，也保留該年度的空位。
  years = Array.from({ length: years.at(-1) - years[0] + 1 }, (_, i) => years[0] + i);
  const title = h("p", { class: "chart-title" },
    `${series.family === "over" ? "超額篩選" : series.family === "ratio" ? "倍率篩選" : "通過者最低總和"} · ${comboPlus(series.subj)}`);
  const legend = h("div", { class: "legend" },
    pts.some(p => p.label === "official") ? h("span", null, h("span", { class: "key-dot", style: "background: var(--series-1)" }), "甄選會") : null,
    pts.some(p => p.label === "reference") ? h("span", null, h("span", { class: "key-ring" }), "機讀待核") : null,
    pts.some(p => p.label === "confirmed") ? h("span", null, h("span", { class: "key-dot", style: "background: var(--series-1)" }), "回報一致") : null,
    pts.some(p => p.label === "pending") ? h("span", null, h("span", { class: "key-ring" }), "待確認") : null,
    you != null ? h("span", null, keyLine("--series-2"), `你（${you}）`) : null);
  const box = h("div", { class: "chart" });
  el.append(h("div", null, title, legend, box));

  responsive(box, W => {
    const H = W < 480 ? 190 : 220;
    const m = { l: 28, r: you == null ? 12 : 42, t: 28, b: 28 };
    const vals = pts.map(p => p.value).concat(you != null ? [you] : []);
    let lo = Math.min(...vals) - 1, hi = Math.max(...vals) + 1;
    if (hi - lo < 4) { const mid = (hi + lo) / 2; lo = Math.floor(mid - 2); hi = Math.ceil(mid + 2); }
    const ceiling = series.subj.length * 15;
    if (hi > ceiling) { lo -= hi - ceiling; hi = ceiling; }
    lo = Math.max(0, lo);
    const x = y => m.l + (years.indexOf(y) + 0.5) * (W - m.l - m.r) / years.length;
    const yv = v => m.t + (hi - v) * (H - m.t - m.b) / (hi - lo);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
      "aria-label": `${comboPlus(series.subj)} 歷年門檻：` + pts.map(p => `${p.year} 年 ${p.value}`).join("、") });

    for (const t of ticks(lo, hi, H < 200 ? 4 : 5)) {
      svg.append(s("line", { class: "grid-line", x1: m.l, x2: W - m.r, y1: yv(t), y2: yv(t) }),
        s("text", { class: "axis-text", x: m.l - 8, y: yv(t) + 4, "text-anchor": "end" }, t));
    }
    for (const y of years) svg.append(s("text", { class: "axis-text", x: x(y), y: H - 8, "text-anchor": "middle" }, y));

    // 只連相鄰年度，中間缺年就斷開
    let seg = [];
    const flush = () => { if (seg.length > 1) svg.append(s("polyline", { class: "series-line", points: seg.join(" ") })); seg = []; };
    for (const y of years) {
      const p = pts.find(q => q.year === y);
      if (p?.break_before) flush();
      if (p) seg.push(`${x(y)},${yv(p.value)}`); else flush();
    }
    flush();

    if (you != null) {
      svg.append(s("line", { class: "you-line", x1: m.l, x2: W - m.r + 6, y1: yv(you), y2: yv(you) }),
        s("text", { class: "you-label", x: W - m.r + 10, y: yv(you) + 4 }, `你 ${you}`));
    }

    const cross = s("line", { class: "crosshair", y1: m.t - 6, y2: H - m.b, visibility: "hidden" });
    svg.append(cross);

    for (const p of pts) {
      const cx = x(p.year), cy = yv(p.value);
      svg.append(s("circle", { class: ["confirmed", "official"].includes(p.label) ? "pt" : "pt-hollow", cx, cy, r: 5 }));
      svg.append(s("text", { class: "pt-label", x: cx, y: cy - 11, "text-anchor": "middle" }, p.value));
    }
    // 感應區：每一年一整條，準星對齊年度
    const bandW = (W - m.l - m.r) / years.length;
    for (const p of pts) {
      const source = p.n ? LABELS[p.label] + " · " + p.n + " 筆" +
        (p.agree == null ? "" : " · 一致率 " + Math.round(p.agree * 100) + "%") : LABELS[p.label];
      const hit = s("rect", { class: "hit", x: x(p.year) - bandW / 2, y: m.t - 10, width: bandW, height: H - m.t - m.b + 10, tabindex: 0,
        "aria-label": `${p.year} 學年度 ${p.value} 級分，${source}` });
      attachTip(hit, () => tip(`${p.year} 學年度 · ${STAGE_NAMES[p.stage] || ""}`,
        [[keyLine("--series-1"), p.value, "級分"], ...(you != null ? [[keyLine("--series-2"), you, "你"]] : [])],
        source));
      hit.addEventListener("pointerenter", () => { cross.setAttribute("x1", x(p.year)); cross.setAttribute("x2", x(p.year)); cross.setAttribute("visibility", "visible"); });
      hit.addEventListener("focus", () => { cross.setAttribute("x1", x(p.year)); cross.setAttribute("x2", x(p.year)); cross.setAttribute("visibility", "visible"); });
      hit.addEventListener("pointerleave", () => cross.setAttribute("visibility", "hidden"));
      hit.addEventListener("blur", () => cross.setAttribute("visibility", "hidden"));
      svg.append(hit);
    }
    box.replaceChildren(svg);
  });
}

// ── 級分分布（通過／未通過疊柱） ─────────────────────────
export function distChart(el, dist, { cut, you }) {
  const pass = dist.pass || {}, fail = dist.fail || {};
  const keys = [...Object.keys(pass), ...Object.keys(fail)].map(Number);
  if (!keys.length) { el.replaceChildren(); return; }
  let lo = Math.min(...keys), hi = Math.max(...keys);
  if (cut != null) { lo = Math.min(lo, cut); hi = Math.max(hi, cut); }
  if (you != null) { lo = Math.min(lo, you); hi = Math.max(hi, you); }
  lo = Math.max(0, lo - 1); hi = Math.min(dist.subj.length * 15, hi + 1);
  const values = [];
  for (let v = lo; v <= hi; v++) values.push(v);
  const maxCount = Math.max(1, ...values.map(v => (pass[v] || 0) + (fail[v] || 0)));

  const legend = h("div", { class: "legend" },
    Object.keys(pass).length ? h("span", null, keyBox("--series-1"), "通過") : null,
    Object.keys(fail).length ? h("span", null, keyBox("--series-muted"), "未通過") : null,
    cut != null ? h("span", null, keyLine("--ink"), `門檻 ${cut}`) : null,
    you != null ? h("span", null, keyLine("--series-2"), `你 ${you}`) : null);
  const box = h("div", { class: "chart" });
  el.replaceChildren(legend, box);

  responsive(box, W => {
    const H = W < 480 ? 180 : 200;
    const m = { l: 28, r: 10, t: 22, b: 28 };
    const band = (W - m.l - m.r) / values.length;
    const bw = Math.max(1, Math.min(24, band - 2));
    const x = v => m.l + (v - lo) * band;
    const yc = c => m.t + (H - m.t - m.b) * (1 - c / maxCount);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img",
      "aria-label": `${comboPlus(dist.subj)} 總和分布，n=${dist.n}` });
    for (const t of ticks(0, maxCount, 4)) {
      if (t !== Math.round(t)) continue;
      svg.append(s("line", { class: t === 0 ? "base-line" : "grid-line", x1: m.l, x2: W - m.r, y1: yc(t), y2: yc(t) }),
        s("text", { class: "axis-text", x: m.l - 8, y: yc(t) + 4, "text-anchor": "end" }, t));
    }
    const every = band >= 22 ? 1 : band >= 11 ? 2 : 5;
    for (const v of values) {
      if (v % every === 0) svg.append(s("text", { class: "axis-text", x: x(v) + band / 2, y: H - 8, "text-anchor": "middle" }, v));
    }
    for (const v of values) {
      const p = pass[v] || 0, f = fail[v] || 0;
      const bx = x(v) + (band - bw) / 2;
      if (p) {
        const top = yc(p);
        svg.append(s("path", { class: "bar-pass", d: f ? `M${bx},${yc(0)}V${top}H${bx + bw}V${yc(0)}Z` : barPath(bx, top, bw, yc(0) - top) }));
      }
      if (f) {
        const base = yc(p) - (p ? 2 : 0);   // 2px 間隙
        const top = yc(p + f);
        svg.append(s("path", { class: "bar-fail", d: barPath(bx, top, bw, base - top) }));
      }
    }
    if (cut != null) {
      const cx = x(cut);   // 門檻畫在該級分柱子的左緣：≥ 門檻在右邊
      svg.append(s("line", { class: "cut-line", x1: cx, x2: cx, y1: m.t - 8, y2: yc(0) }),
        s("text", { class: "cut-label", x: cx > W - 62 ? cx - 4 : cx + 4, y: m.t - 10, "text-anchor": cx > W - 62 ? "end" : "start" }, `門檻 ${cut}`));
    }
    if (you != null) {
      const ux = x(you) + band / 2;
      const labelLeft = ux > W - 52 || (ux > 55 && cut != null && Math.abs(ux - x(cut)) < 60 && ux < x(cut));
      svg.append(s("line", { class: "you-line", x1: ux, x2: ux, y1: m.t + 4, y2: yc(0) }),
        s("text", { class: "you-label", x: labelLeft ? ux - 4 : ux + 4, y: m.t + 12, "text-anchor": labelLeft ? "end" : "start" }, `你 ${you}`));
    }
    for (const v of values) {
      const p = pass[v] || 0, f = fail[v] || 0;
      if (!p && !f) continue;
      const hit = s("rect", { class: "hit", x: x(v), y: m.t, width: band, height: H - m.t - m.b, tabindex: 0,
        "aria-label": v + " 級分，" + [p ? "通過 " + p + " 筆" : "", f ? "未通過 " + f + " 筆" : ""].filter(Boolean).join("，") });
      attachTip(hit, () => tip(comboPlus(dist.subj) + " = " + v,
        [p && [keyBox("--series-1"), p, "筆通過"], f && [keyBox("--series-muted"), f, "筆未通過"]].filter(Boolean)));
      svg.append(hit);
    }
    box.replaceChildren(svg);
  });
}
