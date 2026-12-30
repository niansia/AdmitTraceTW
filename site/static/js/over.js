// 歷年超篩回報：依校系、學年度與可信度篩選。資料列在建站時就寫進頁面，沒有 JavaScript 也看得到全部。
import { h, normalizeText, matches } from "./core.js";
import * as trail from "./trail.js";

/** @param trail 給了才會把條件記進網址與瀏覽紀錄 */
export function initOver(root = document, trail = null) {
  const search = root.querySelector("[data-over-search]");
  if (!search) return;
  const rows = [...root.querySelectorAll("[data-over-year]")].map(el => {
    el.hidden = true;
    return { el, year: el.dataset.overYear, trust: el.dataset.trust, keywords: normalizeText(el.dataset.keywords) };
  });
  const select = root.querySelector("[data-over-filter]");
  const count = root.querySelector("[data-over-count]");
  const empty = root.querySelector("[data-over-empty]");
  const noMatch = empty.textContent;
  const publishedYears = new Set(rows.map(row => row.year));
  const buttons = [...root.querySelectorAll("[data-trust-filter]")];
  const tabs = buttons.map(button => {
    const total = h("span", { class: "trust-n" });
    button.append(total);
    return { button, total, key: button.dataset.trustFilter };
  });
  const next = root.querySelector("[data-over-more]");
  const prev = h("button", { type: "button", class: "link-btn", "data-over-prev": true }, "上一頁");
  const jump = h("select", { "aria-label": "超篩回報頁碼", "data-over-page": true });
  const pager = h("div", { class: "over-pager" }, prev, jump);
  next.before(pager);
  pager.append(next);
  next.textContent = "下一頁";
  const pageSize = trail ? 20 : 8;
  let trust = "", matching = [], visible = [], page = 0;

  function showPage(index, focus = true) {
    page = index;
    const start = page * pageSize;
    visible.forEach(row => { row.el.hidden = true; });
    visible = matching.slice(start, start + pageSize);
    visible.forEach(row => { row.el.hidden = false; });
    count.textContent = matching.length
      ? `顯示 ${start + 1}–${start + visible.length} / ${matching.length} 項` : "沒有符合的項目";
    prev.disabled = page === 0;
    next.disabled = start + visible.length >= matching.length;
    jump.value = String(page);
    if (focus) visible[0]?.el.focus();
    trail?.save({ q: search.value.trim(), page }, { year: select.value, trust });
  }

  function reset(first = 0) {
    const q = normalizeText(search.value);
    const year = select.value;
    // 數量隨學年度與關鍵字更新，讓讀者先看各類還有幾項，再挑可信度。
    const filtered = rows.filter(row => (!year || row.year === year) && matches(q, row.keywords));
    const counts = new Map();
    for (const row of filtered) counts.set(row.trust, (counts.get(row.trust) || 0) + 1);
    for (const { button, total, key } of tabs) {
      total.textContent = key ? counts.get(key) || 0 : filtered.length;
      button.setAttribute("aria-pressed", String(trust === key));
    }
    matching = trust ? filtered.filter(row => row.trust === trust) : filtered;
    empty.hidden = matching.length !== 0;
    if (!empty.hidden) empty.textContent = year && !publishedYears.has(year)
      ? year + " 學年度尚無符合公開條件的超篩級分。仍可用上方搜尋查詢各校系的倍率最低級分。"
      : filtered.length ? "目前條件下沒有這類回報，選「全部」可查看其他類別。" : noMatch;
    const pages = Math.ceil(matching.length / pageSize);
    pager.hidden = next.hidden = pages <= 1;
    jump.replaceChildren(...Array.from({ length: pages }, (_, i) =>
      h("option", { value: i }, `${i + 1} / ${pages} 頁`)));
    showPage(Math.max(0, Math.min(first, pages - 1)), false);
  }
  for (const { button, key } of tabs) button.addEventListener("click", () => {
    trust = key;
    reset();
  });
  search.addEventListener("input", () => reset());
  select.addEventListener("change", () => reset());
  prev.addEventListener("click", () => showPage(page - 1));
  next.addEventListener("click", () => showPage(page + 1));
  jump.addEventListener("change", () => showPage(Number(jump.value)));
  if (trail) {
    const kept = trail.memo(), asked = trail.params();
    search.value = kept.q || "";
    if ([...select.options].some(o => o.value === asked.get("year"))) select.value = asked.get("year");
    if (buttons.some(b => b.dataset.trustFilter === asked.get("trust"))) trust = asked.get("trust");
    reset(kept.page || 0);
  } else reset();
}

export function init() {
  initOver(document, trail);
  if (trail.returning()) trail.restoreScroll();
  trail.keepScroll();
}
