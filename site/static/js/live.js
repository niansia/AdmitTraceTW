// 116 年即時回報。清單由收件端整理好，這裡只負責顯示。校系頁列本系，/live/ 列全部。
// 讀不到時頁面上原有的資料照常看得到，不會整頁壞掉。
import { h, getScores, sumFor, comboLabel, loadJSON, normalizeText, matches } from "./core.js";
import * as trail from "./trail.js";

const YEAR = 116, EVERY = 60000, PAGE = 30;
const COMBO = /^(國|英|數A|數B|自|社)(\+(國|英|數A|數B|自|社))*$/;
const whole = (n, top) => Number.isInteger(n) && n >= 0 && n <= top;

/** 只留下格式正確的列。路徑被別的網頁接走、或收件端出錯時，不會把奇怪的內容畫上來。 */
export function readList(reply) {
  if (reply?.year !== YEAR || !Array.isArray(reply.rows) || !whole(reply.made, 1e14)) throw new Error("live");
  const rows = reply.rows.filter(row => Array.isArray(row) && typeof row[0] === "string" && /^\d{6}(-[^\s<>"'\\]{1,33})?$/.test(row[0]) &&
    typeof row[1] === "string" && COMBO.test(row[1]) && whole(row[2], 90) && whole(row[3], 1e6) && row[3] > 0)
    .map(([dept, subjects, value, n, flagged]) =>
      ({ id: [dept, subjects, value].join("|"), dept, code: dept.slice(0, 6), subjects, value, n, flagged: flagged === 1 }));
  const held = new Map(Object.entries(reply.held ?? {}).filter(([, n]) => whole(n, 1e6)));
  return { made: reply.made, rows, held };
}

export async function fetchList(request = fetch) {
  const response = await request("/api/live", { credentials: "omit", redirect: "error", signal: AbortSignal.timeout(15000) });
  if (!response.ok) throw new Error("live");
  return readList(await response.json());
}

/** 看著頁面時才更新。每個人的間隔錯開一點，連續讀不到就越等越久，不會擠在同一秒重試。 */
function watch(show, fail, repeat) {
  let timer, last = 0, misses = 0, busy = false;
  function plan() {
    clearTimeout(timer);
    if (document.hidden || !(repeat || (misses && misses < 4))) return;
    timer = setTimeout(run, Math.min(600000, EVERY * 2 ** misses) * (1 + Math.random() / 5));
  }
  async function run() {
    if (busy) return;
    busy = true;
    const list = await fetchList().catch(() => null);
    busy = false;
    last = Date.now();
    misses = list ? 0 : misses + 1;
    plan();
    if (list) show(list);
    else fail();
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) clearTimeout(timer);
    else if (Date.now() - last > EVERY) run();
    else plan();
  });
  run();
}

const clock = time => new Date(time).toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
/** 檢舉的對象放在 # 後面。這是公開清單上的級分，不是考生自己的，而且 # 後面的內容不會送到伺服器。 */
const flagLink = row => h("a", { class: "live-flag", href: `/flag/?dept=${row.code}#${encodeURIComponent(row.id)}`,
  "aria-label": `檢舉${comboLabel(row.subjects)} ${row.value} 級分這一項` }, "檢舉");
const value = row => h("span", { class: "live-value" },
  h("span", { class: "digits", "aria-label": row.value + " 級分" }, [...String(row.value)].map(n => h("i", { "aria-hidden": "true" }, n))),
  h("small", null, row.n + " 筆"));
const mark = row => row.flagged && h("small", { class: "live-mark" }, "有人檢舉，待審");

function initDept(box) {
  const code = box.dataset.live, body = box.querySelector("[data-live-rows]"), state = box.querySelector("[data-live-state]");
  let list;
  function draw() {
    const scores = getScores(), rows = list.rows.filter(row => row.code === code).sort((a, b) => b.n - a.n), held = list.held;
    const hidden = [...held].reduce((sum, [dept, n]) => sum + (dept.slice(0, 6) === code ? n : 0), 0);
    body.replaceChildren(...rows.map(row => {
      const mine = sumFor(scores, row.subjects);
      return h("div", { class: "live-row" },
        h("span", { class: "live-subj" }, comboLabel(row.subjects), mine != null && h("small", { class: "live-you" }, "你 " + mine), mark(row)),
        value(row), flagLink(row));
    }));
    state.textContent = (rows.length ? clock(list.made) + " 更新" : "這個系還沒有人回報") +
      (hidden ? `，另有 ${hidden} 項因多人檢舉暫時隱藏` : "") + "。";
  }
  window.addEventListener("at:scores", () => { if (list) draw(); });
  watch(next => { list = next; draw(); }, () => { if (!list) state.textContent = "暫時讀不到回報，稍後會再試。"; }, false);
}

/** 只插入新的、移走沒有的，原本的列留在原地。正在看或正要點的那一列不會跳掉。 */
function place(box, wanted) {
  const keep = new Set(wanted);
  for (const el of [...box.children]) if (!keep.has(el)) el.remove();
  wanted.forEach((el, i) => { if (box.children[i] !== el) box.insertBefore(el, box.children[i] ?? null); });
}

export async function init() {
  const depts = document.querySelectorAll("[data-live]"), all = document.querySelector("[data-live-all]");
  // 放榜前收件端一律回覆尚未開放，不必去問
  if (document.documentElement.dataset.open == null) return;
  depts.forEach(initDept);
  if (!all) return;
  const get = name => all.querySelector(`[data-live-${name}]`);
  const search = get("search"), sort = get("sort"), body = get("rows"), state = get("state"), more = get("more");
  const kept = trail.memo(), drawn = new Map();
  let list, names = {}, limit = whole(kept.limit, 1e5) ? Math.max(PAGE, kept.limit) : PAGE;
  search.value = typeof kept.q === "string" ? kept.q : "";
  if (trail.params().get("sort") === "count") sort.value = "count";
  const named = row => names[row.dept] ?? names[row.code];
  function element(row) {
    const signature = [row.n, row.flagged].join();
    const old = drawn.get(row.id);
    if (old?.signature === signature) return old.el;
    const dept = named(row);
    const text = [h("small", null, [dept?.school, row.code].filter(Boolean).join(" · ")), h("b", null, dept?.name ?? "代碼 " + row.code)];
    const el = h("div", { class: "live-row" },
      dept?.page ? h("a", { class: "live-dept", href: `/d/${encodeURIComponent(dept.page)}/` }, text) : h("span", { class: "live-dept" }, text),
      h("span", { class: "live-subj" }, comboLabel(row.subjects), mark(row)), value(row), flagLink(row));
    drawn.set(row.id, { el, signature });
    return el;
  }
  function draw() {
    if (!list) return;
    const q = normalizeText(search.value);
    let rows = list.rows.filter(row => {
      const dept = named(row);
      return !q || matches(q, normalizeText([dept?.school, dept?.name, dept?.short, row.code].join(" ")));
    });
    if (sort.value === "count") rows = [...rows].sort((a, b) => b.n - a.n);
    place(body, rows.slice(0, limit).map(element));
    more.hidden = rows.length <= limit;
    get("empty").hidden = rows.length > 0;
    get("empty").textContent = list.rows.length ? "沒有符合的回報。" : "還沒有人回報，你可以填第一筆。";
    const hidden = [...list.held.values()].reduce((a, b) => a + b, 0);
    state.textContent = `共 ${rows.length} 項，${clock(list.made)} 更新` + (hidden ? `，另有 ${hidden} 項因多人檢舉暫時隱藏` : "");
  }
  const save = () => trail.save({ q: search.value.trim(), limit }, { sort: sort.value });
  search.addEventListener("input", () => { limit = PAGE; draw(); save(); });
  sort.addEventListener("change", () => { limit = PAGE; draw(); save(); });
  more.addEventListener("click", () => {
    const next = limit;
    limit += PAGE;
    draw();
    save();
    body.children[next]?.querySelector("a").focus();
  });
  // 校名載入失敗時仍列出代碼
  names = (await loadJSON(`/static/data/submit/${YEAR}.json`).catch(() => null))?.rows ?? {};
  let first = true;
  watch(next => {
    list = next;
    draw();
    if (first && trail.returning()) trail.restoreScroll();
    if (first) trail.keepScroll();
    first = false;
  }, () => { state.textContent = list ? `連線不穩，先顯示 ${clock(list.made)} 的內容` : "暫時讀不到回報，稍後會再試。"; }, true);
}
