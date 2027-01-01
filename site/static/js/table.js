import { h, normalizeText, matches, getScores, hasScores, loadJSON, deptVerdict, verdictChip, comboLabel, debounce, STAGE_NAMES } from "./core.js";
import { scoreStrip } from "./scores.js";
import { params, memo, save, recall, keepScroll, restoreScroll, returning } from "./trail.js";

/** 兩列的先後。不認得的排序方式維持原本順序。 */
function inOrder(by, a, b) {
  switch (by) {
    case "ps": return b.dataset.ps - a.dataset.ps;
    case "ps-asc": return (a.dataset.ps < 0) - (b.dataset.ps < 0) || a.dataset.ps - b.dataset.ps;
    case "n": return b.dataset.n - a.dataset.n;
    case "name": return a.dataset.name.localeCompare(b.dataset.name, "zh-Hant");
    case "me": return (a.dataset.gap ?? 999) - (b.dataset.gap ?? 999);
    default: return 0;
  }
}

export function init() {
  const tbody = document.querySelector("[data-sortable] tbody");
  const rows = [...tbody.rows].map(el => ({ el, name: normalizeText(el.dataset.name) }));
  const filter = document.querySelector("[data-table-filter]");
  const sort = document.querySelector("[data-table-sort]");
  const hasReports = document.querySelector("[data-table-reports]");
  const tag = document.querySelector("[data-table-tag]");
  const empty = document.querySelector("[data-table-empty]");
  const count = document.querySelector("[data-table-count]");
  const me = document.querySelector("[data-table-me]");
  const more = document.querySelector("[data-table-more]");
  const STEP = 40;
  let limit = STEP;
  let lastSort;
  // 從校系頁返回或重新整理時，回到同一組條件。「離我的級分最近」要等對照完成才選得到。
  const asked = params(), kept = memo();
  const pick = (el, value) => { if ([...el.options].some(o => o.value === value)) el.value = value; };
  recall(filter);
  pick(sort, asked.get("sort"));
  pick(tag, asked.get("tag"));
  hasReports.checked ||= asked.get("reports") === "1";
  limit = kept.limit > STEP ? kept.limit : STEP;
  let wantsMe = asked.get("sort") === "me";
  const remember = () => save({ q: filter.value.trim(), limit },
    { sort: sort.selectedIndex ? sort.value : "", tag: tag.value, reports: hasReports.checked });
  const refine = () => { wantsMe = false; limit = STEP; remember(); apply(); };
  function apply() {
    const q = normalizeText(filter.value);
    const by = sort.value;
    if (lastSort !== by) {
      rows.sort((a, b) => inOrder(by, a.el, b.el));
      tbody.replaceChildren(...rows.map(r => r.el));
      lastSort = by;
    }
    let shown = 0;
    for (const { el, name } of rows) {
      const hit = matches(q, name) && (!hasReports.checked || +el.dataset.n > 0) &&
        (tag.value === "" || el.dataset[tag.value] === "1");
      el.hidden = !hit || ++shown > limit;
    }
    more.hidden = shown <= limit;
    more.textContent = "顯示更多（還有 " + Math.max(0, shown - limit) + " 系）";
    count.textContent = shown + " / " + rows.length + " 系";
    empty.hidden = !!shown;
  }
  // 已劃過級分：每列標出和該系最近一年門檻的差距，並多一個「離我最近」的排序
  const meOption = h("option", { value: "me" }, "離我的級分最近");
  const strip = h("span");
  let ticket = 0;
  async function compare() {
    const current = ++ticket;
    const scores = getScores();
    const on = hasScores(scores);
    let depts;
    if (on) {
      try { depts = new Map((await loadJSON("/static/data/check.json")).depts.map(d => [d.c, d])); }
      catch { settle(); return; }   // 對照失敗不影響看表格
      if (current !== ticket) return;
    }
    for (const { el } of rows) {
      const slot = el.querySelector("[data-you]");
      slot.replaceChildren();
      delete el.dataset.gap;
      const d = on && el.dataset.year && depts.get(el.dataset.code);
      if (!d) continue;
      const { verdict, margin, at } = deptVerdict(d, scores, el.dataset.year);
      if (margin == null) continue;
      el.dataset.gap = Math.abs(margin);
      // 卡住的不一定是表上列的那一關（可能是檢定或前面的倍率），所以寫明科目
      const chip = verdictChip(verdict, comboLabel(at.subj) + (margin > 0 ? " 高 " + margin : margin < 0 ? " 差 " + -margin : " 同分"));
      chip.title = STAGE_NAMES[at.stage] + "　你 " + at.you + "／門檻 " + at.cut;
      slot.append(chip);
    }
    if (on) {
      sort.append(meOption);
      if (wantsMe) sort.value = "me";
    }
    else { if (sort.value === "me") sort.value = "n"; meOption.remove(); }
    lastSort = null;
    apply();
    me.hidden = false;
    me.replaceChildren(...(on ? ["已對照", strip, h("a", { href: "/check/" }, "修改級分")]
      : [h("a", { href: "/check/" }, "劃卡看自己差幾級分")]));
    settle();
  }
  // 差距標籤會改變每列高度，等第一次對照完再還原捲動位置
  let settled = false;
  function settle() {
    if (settled) return;
    settled = true;
    if (returning()) restoreScroll();
    keepScroll();
  }
  scoreStrip(strip);
  window.addEventListener("at:scores", debounce(compare, 60));
  more.addEventListener("click", () => {
    const next = limit;
    limit += STEP;
    remember();
    apply();
    rows.filter(r => !r.el.hidden)[next]?.el.querySelector("a").focus({ preventScroll: true });
  });
  document.querySelector("[data-table-reset]").addEventListener("click", () => {
    filter.value = tag.value = "";
    hasReports.checked = false;
    refine();
    filter.focus();
  });
  filter.addEventListener("input", debounce(refine, 60));
  for (const el of [sort, hasReports, tag]) el.addEventListener("change", refine);
  if (!wantsMe) remember();   // 程式載入前就選好的條件也記下來
  apply();
  compare();
}
