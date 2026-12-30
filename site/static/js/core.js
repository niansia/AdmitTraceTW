// 共用小工具：DOM、儲存、級分計算、篩選關卡判定、提示框

export const SUBJECTS = ["國", "英", "數A", "數B", "自", "社"];
export const SUBJECT_NAMES = { "國": "國文", "英": "英文", "數A": "數學A", "數B": "數學B", "自": "自然", "社": "社會", "數A/B": "數學A/B" };
export const STAGE_SHORT = {
  check: "檢定", ratio: "倍率", over1: "超篩一", over2: "超篩二", over3: "超篩三",
  over4: "超篩四", over5: "超篩五", over6: "超篩六", min: "最低總和",
};
export const STAGE_NAMES = {
  check: "學測檢定", ratio: "倍率篩選", over1: "超額篩選一", over2: "超額篩選二", over3: "超額篩選三",
  over4: "超額篩選四", over5: "超額篩選五", over6: "超額篩選六", min: "通過者最低總和",
};
export const LABELS = {
  marks: "大考中心", official: "甄選會", reference: "機讀待核", confirmed: "多筆一致",
  single: "單筆參考", double: "兩筆一致", web: "網路分享", reported: "比序待核", pending: "待確認", none: "資料不足",
};

/** h("a", {href, class}, "文字", child) — 字串一律當成文字節點，不解析 HTML */
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k === "style") el.style.cssText = v;   // 安全性政策不准行內 style 屬性，改用物件設定
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

const SVG_NS = "http://www.w3.org/2000/svg";
export function s(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

const ICON_PATHS = {
  check: "m5 12.5 4.5 4.5L19 7",
  x: "M7 7l10 10M17 7 7 17",
  eq: "M6 9.5h12M6 14.5h12",
  minus: "M6 12h12",
  arrow: "M5 12h14M13 6l6 6-6 6",
};
export function icon(name, cls = "ic") {
  return s("svg", { class: cls, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "2.2",
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, s("path", { d: ICON_PATHS[name] }));
}

// ── 儲存（隱私模式等情況可能丟例外，一律包起來） ─────────────
export const store = {
  get(key, fallback = null) {
    try { const v = localStorage.getItem(key); return v == null ? fallback : JSON.parse(v); } catch { return fallback; }
  },
  set(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* 無法儲存就算了 */ }
  },
  remove(key) { try { localStorage.removeItem(key); } catch { /* ignore */ } },
};

const SCORE_KEY = "at.scores";
let unsaved = null;
export function getScores() {
  const raw = unsaved || store.get(SCORE_KEY, {}) || {};
  const out = {};
  for (const k of SUBJECTS) {
    const v = raw[k];
    if (Number.isInteger(v) && v >= 0 && v <= 15) out[k] = v;
  }
  return out;
}
export function setScores(scores) {
  // 瀏覽器停用本機儲存時，仍保留本頁的劃記。
  try {
    localStorage.setItem(SCORE_KEY, JSON.stringify(scores));
    unsaved = null;
  } catch { unsaved = scores; }
  window.dispatchEvent(new CustomEvent("at:scores", { detail: scores }));
}
export function hasScores(scores = getScores()) { return Object.keys(scores).length > 0; }

/** 校系識別碼。本機儲存的內容可能被改壞，讀出來先檢查，不合格的就當作沒有。 */
export const isCode = id => typeof id === "string" && /^\d[^\s<>"'\\]{2,79}$/.test(id);

// 最近看過的校系代碼，只存在這台裝置
const RECENT_KEY = "at.recent";
export function getRecent() {
  const list = store.get(RECENT_KEY, []);
  return Array.isArray(list) ? list.filter(isCode).slice(0, 6) : [];
}
export function pushRecent(code) {
  store.set(RECENT_KEY, [code, ...getRecent().filter(c => c !== code)].slice(0, 6));
}
export function clearRecent() { store.remove(RECENT_KEY); }

// ── 科目組合 ─────────────────────────────────────────────
export function parseCombo(key) {
  if (!key || key === "?") return null;
  return key.split("+");
}
export function comboLabel(subj) {
  if (typeof subj === "string") subj = parseCombo(subj);
  return subj ? subj.join("") : "採計科目";
}
export function comboPlus(subj) {
  if (typeof subj === "string") subj = parseCombo(subj);
  return subj ? subj.join("+") : "採計科目";
}
/** 依組合加總；缺科回傳 null。數A/B 取兩者較高。 */
export function sumFor(scores, subj) {
  if (typeof subj === "string") subj = parseCombo(subj);
  if (!subj?.length) return null;
  let total = 0;
  for (const k of subj) {
    if (k === "數A/B") {
        const vals = ["數A", "數B"].map(x => scores[x]).filter(Number.isFinite);
      if (!vals.length) return null;
      total += Math.max(...vals);
    } else if (Number.isFinite(scores[k])) total += scores[k];
    else return null;
  }
  return total;
}
export function missingFor(scores, subj) {
  if (typeof subj === "string") subj = parseCombo(subj);
  return (subj || []).filter(k => k === "數A/B"
    ? !Number.isFinite(scores["數A"]) && !Number.isFinite(scores["數B"])
    : !Number.isFinite(scores[k]));
}

function comparison(scores, [stage, subj, cut, label, n]) {
  return { stage, subj, cut, label, n, you: sumFor(scores, subj) };
}

/** 歷年試算與落點分析共用的學測檢定。數 A / B 同列時，任一科達標即可。 */
export function checkMarks(marks, scores) {
  const steps = [], missing = [];
  marks = marks || {};
  const either = Number.isFinite(marks["數A"]) && Number.isFinite(marks["數B"]);
  const math = ["數A", "數B"];
  for (const [subject, cut] of Object.entries(marks)) {
    if ((either && math.includes(subject)) || !SUBJECTS.includes(subject) || !Number.isFinite(cut)) continue;
    const mark = comparison(scores, ["check", subject, cut, "marks"]);
    steps.push(mark);
    if (mark.you == null) missing.push(subject);
    else if (mark.you < cut) return { steps, missing, failed: mark };
  }
  if (either && !math.some(k => Number.isFinite(scores[k]) && scores[k] >= marks[k])) {
    const taken = math.filter(k => Number.isFinite(scores[k]));
    if (taken.length < 2) missing.push(taken.length ? math.find(k => !taken.includes(k)) : "數A/B");
    else {
      const k = taken.sort((a, b) => (scores[b] - marks[b]) - (scores[a] - marks[a]))[0];
      const failed = comparison(scores, ["check", k, marks[k], "marks"]);
      steps.push(failed);
      return { steps, missing, failed };
    }
  }
  return { steps, missing, failed: null };
}

/** 各倍率都必須達標，只有最後一關同分者才用到後續的超篩科目。 */
export function evaluate(chain, scores, year = {}) {
  if (year.incomplete || !chain?.length) return { verdict: "nodata" };
  const ratio = chain.filter(([stage]) => stage === "ratio");
  const canCompare = ([, key, value]) => Number.isFinite(value) &&
    parseCombo(key)?.every(k => SUBJECTS.includes(k) || k === "數A/B");
  if (!ratio.length || !ratio.every(canCompare)) return { verdict: "nodata" };

  const { steps, missing: required, failed } = checkMarks(year.marks, scores);
  const decision = (verdict, at) => ({ verdict, at, margin: at.you - at.cut, steps });
  if (failed) return decision("below", failed);
  const missing = new Set(required);
  const unknown = () => ({ verdict: "missing", missing: [...missing], steps });
  const compare = item => {
    const st = comparison(scores, item);
    if (st.you == null) missingFor(scores, st.subj).forEach(k => missing.add(k));
    steps.push(st);
    return st;
  };
  let last;
  for (const item of ratio) {
    last = compare(item);
    if (last.you != null && last.you < last.cut) return decision("below", last);
  }
  if (missing.has("數A") || missing.has("數B")) missing.delete("數A/B");
  if (missing.size) return unknown();
  if (last.you > last.cut) return decision("above", last);
  // 只採用已核對、從第一項連續往下的比序，不能跳過未確認項目。
  if (year.over !== false) {
    let i = 1;
    const canon = subjects => [...(subjects || [])].sort().join("+");
    const fixedKey = canon(parseCombo(last.subj));
    const order = year.over_order || [];
    for (const item of chain.filter(([stage]) => stage.startsWith("over"))) {
      // 開頭比序與末關相同時，所有進超篩者這一項都同分。
      while (item[0] !== "over" + i && i <= order.length && canon(order[i - 1]) === fixedKey) i++;
      // 僅限核過比序、至少三筆一致的項目。缺樣本數也不能據此判定或要求補科目。
      if (item[0] !== "over" + i || item[3] !== "confirmed" ||
          !Number.isInteger(item[4]) || item[4] < 3 || !canCompare(item)) break;
      if (order.length && canon(order[i - 1]) !== canon(parseCombo(item[1]))) break;
      i++;
      last = compare(item);
      if (last.you == null) return unknown();
      if (last.you !== last.cut) return decision(last.you > last.cut ? "above" : "below", last);
    }
  }
  return decision("tie", last);
}

export function deptVerdict(d, scores, year) {
  const pick = year || Object.keys(d.y).sort().pop();
  const record = d.y[pick];
  return { ...evaluate(record?.c, scores, record), year: pick, record };
}

export function tieNote(record, step) {
  if (step?.stage !== "ratio") return "與超篩回報同分";
  if (record?.over === false) return "該年未超篩";
  if (record?.over === true) return "另有超篩";
  return "超篩情形待查";
}

export const VERDICTS = {
  above: { text: "高於門檻", icon: "check" },
  tie: { text: "與門檻同分", icon: "eq" },
  below: { text: "低於門檻", icon: "x" },
  missing: { text: "缺少科目", icon: "minus" },
  nodata: { text: "沒有資料", icon: "minus" },
};
export function verdictChip(verdict, text) {
  const v = VERDICTS[verdict];
  return h("span", { class: `verdict v-${verdict}` }, icon(v.icon), text || v.text);
}

export function badge(label) {
  const el = h("span", { class: `badge b-${label}` });
  if (label === "confirmed") el.append(icon("check", "ic ic-xs"));
  if (label === "pending") el.append(h("span", { class: "dot-q" }, "?"));
  el.append(LABELS[label]);
  return el;
}

// ── 資料載入（同一頁只抓一次） ──────────────────────────────
const cache = new Map();
export function loadJSON(url) {
  if (!cache.has(url)) cache.set(url, fetch(url).then(r => {
    if (!r.ok) throw new Error(`${url} ${r.status}`);
    return r.json();
  }).catch(error => { cache.delete(url); throw error; }));
  return cache.get(url);
}

// ── 提示框 ────────────────────────────────────────────────
let tipEl;
export function showTip(content, x, y) {
  tipEl ||= document.querySelector(".tooltip");
  tipEl.replaceChildren(...[content].flat());
  tipEl.hidden = false;
  const pad = 12;
  const r = tipEl.getBoundingClientRect();
  let left = x + 14;
  let top = y - r.height - 12;
  if (left + r.width > window.innerWidth - pad) left = x - r.width - 14;
  if (left < pad) left = pad;
  if (top < pad) top = y + 18;
  tipEl.style.left = `${left}px`;
  tipEl.style.top = `${top}px`;
}
export function hideTip() {
  tipEl ||= document.querySelector(".tooltip");
  if (tipEl) tipEl.hidden = true;
}
/** 讓元素在滑鼠、觸控、鍵盤焦點下都能顯示提示 */
export function attachTip(el, build) {
  const at = e => {
    const r = el.getBoundingClientRect();
    const x = e && "clientX" in e && e.clientX ? e.clientX : r.left + r.width / 2;
    const y = e && "clientY" in e && e.clientY ? e.clientY : r.top;
    showTip(build(), x, y);
  };
  el.addEventListener("pointerenter", at);
  el.addEventListener("pointermove", at);
  el.addEventListener("pointerleave", hideTip);
  el.addEventListener("focus", () => at());
  el.addEventListener("blur", hideTip);
}

export function normalizeText(t) {
  return String(t ?? "").normalize("NFKC").replace(/台/g, "臺").replace(/\s+/g, "").toLowerCase();
}

export function matches(query, haystack) {
  let start = 0;
  for (const ch of query) {
    start = haystack.indexOf(ch, start);
    if (start < 0) return false;
    start++;
  }
  return true;
}

/** 搜尋字是校名或學群時，直接給清單頁。place：[類別, 名稱, 簡稱, 網址, 校系數] */
export function matchPlaces(query, places) {
  const q = normalizeText(query);
  if (q.length < 2) return [];
  const score = ([, name, short]) => {
    const full = normalizeText(name), abbr = normalizeText(short);
    if (abbr && (q === abbr || q === abbr + "大" || q === full)) return 3;
    if (full.startsWith(q) || full.replace(/^國立/, "").startsWith(q) || (abbr && abbr.startsWith(q))) return 2;
    return abbr.includes(q) ? 1 : 0;
  };
  return places.map(p => [score(p), p]).filter(([n]) => n).sort((a, b) => b[0] - a[0]).slice(0, 3).map(([, p]) => p);
}

export function debounce(fn, ms = 60) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}
