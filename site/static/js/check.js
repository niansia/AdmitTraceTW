// 對照結果依指定年度計算，歷年列只為畫面上的校系產生。
import { h, icon, getScores, hasScores, loadJSON, deptVerdict, verdictChip, comboPlus,
  parseCombo, normalizeText, debounce, STAGE_SHORT, SUBJECT_NAMES, VERDICTS, LABELS, tieNote } from "./core.js";
import { departmentTerms, matchDepartments } from "./department-search.js";
import { initScoreCard } from "./scores.js";
import { params, memo, save, recall, keepScroll, restoreScroll, returning } from "./trail.js";

const PAGE = 36;
const TABS = ["above", "tie", "below", "missing"];
const SHORT = { above: "高於", tie: "同分", below: "低於", missing: "缺科" };
const TAB_HELP = {
  above: "各關都達標，最後比到的一關高於門檻",
  tie: "最後比到的一關同分，請看各系的超篩註記",
  below: "至少一關低於門檻",
  missing: "補上缺的科目才能比",
};

export async function init() {
  initScoreCard(document.querySelector(".omr-score"));
  const tabsEl = document.querySelector("[data-verdict-tabs]");
  const listEl = document.querySelector("[data-results]");
  const moreBtn = document.querySelector("[data-more]");
  const legend = document.querySelector("[data-strip-legend]");
  const resultsEl = document.getElementById("results");
  const live = document.querySelector("[data-live-bar]");
  const filterBtn = document.querySelector("[data-filter-toggle]");
  const filterBox = document.getElementById("check-filters");
  const f = {
    q: document.querySelector("[data-f-q]"),
    group: document.querySelector("[data-f-group]"),
    year: document.querySelector("[data-f-year]"),
    sort: document.querySelector("[data-f-sort]"),
    confirmed: document.querySelector("[data-f-confirmed]"),
  };
  let tab = TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "above";
  let limit = PAGE;
  let results = [];
  let data;
  try {
    data = await loadJSON("/static/data/check.json");
  } catch {
    document.querySelector(".check-layout").classList.remove("is-loading");
    listEl.replaceChildren(h("div", { class: "empty-state" }, "載入校系門檻失敗。",
      h("button", { type: "button", class: "link-btn", onclick: () => location.reload() }, "重新載入")));
    return;
  }
  // 從校系頁返回或重新整理時，回到同一組條件
  const asked = params(), kept = memo(), year = asked.get("year");
  if (year && data.years.includes(+year)) f.year.value = year;
  if (year === "latest") f.year.value = "";
  const pick = (el, value) => { if ([...el.options].some(o => o.value === value)) el.value = value; };
  pick(f.group, asked.get("group"));
  pick(f.sort, asked.get("sort"));
  f.confirmed.checked ||= asked.get("confirmed") === "1";
  recall(f.q);
  limit = kept.limit > PAGE ? kept.limit : PAGE;
  const remember = () => save({ q: f.q.value.trim(), limit },
    { group: f.group.value, sort: f.sort.selectedIndex ? f.sort.value : "", confirmed: f.confirmed.checked });
  remember();   // 程式載入前就選好的條件也記下來
  const depts = data.depts.map(d => {
    const school = data.schools[d.s];
    const terms = departmentTerms(data, school, d.n);
    return { ...d, school, terms, hay: terms.combined[0] };
  });

  function compute() {
    const scores = getScores();
    results = [];
    if (!hasScores(scores)) return;
    for (const d of depts) {
      const ev = deptVerdict(d, scores, f.year.value);
      if (ev.verdict === "nodata") continue;
      const official = ev.record.c.some(c => c[0] === "ratio" && c[3] === "official");
      results.push({ dept: d, ev, official });
    }
  }

  function filtered() {
    const q = normalizeText(f.q.value);
    const found = matchDepartments(results, q, ({ dept, ev }) => ev.record.code || dept.c);
    return found.filter(({ dept, official }) =>
      (!f.group.value || dept.g === f.group.value) && (!f.confirmed.checked || official));
  }

  // 窄螢幕：學群、年度、排序收在「條件」裡，按鈕上標出已套用幾項
  const activeFilters = () => [f.group.value, f.confirmed.checked, f.year.selectedIndex > 0].filter(Boolean).length;
  function renderFilterButton() {
    const n = activeFilters();
    filterBtn.replaceChildren("條件", n ? h("b", { class: "count-dot", "aria-label": "已套用 " + n + " 項" }, n) : "");
  }
  filterBtn.addEventListener("click", () => {
    filterBtn.setAttribute("aria-expanded", String(filterBox.classList.toggle("is-open")));
  });
  function resetFilters() {
    f.q.value = f.group.value = "";
    f.confirmed.checked = false;
    refine();
    f.q.focus();
  }

  // 窄螢幕：還在劃卡、看不到結果時，底部即時顯示各類系數
  let resultsSeen = false;
  const updateLive = () => { live.hidden = resultsSeen || !hasScores(); };
  new IntersectionObserver(entries => {
    const entry = entries.at(-1);
    resultsSeen = entry.isIntersecting || entry.boundingClientRect.top < 0;
    updateLive();
  }, { rootMargin: "0px 0px -180px 0px" }).observe(resultsEl);

  function renderTabs(list) {
    const counts = Object.fromEntries(TABS.map(t => [t, 0]));
    for (const r of list) counts[r.ev.verdict]++;
    if (!tabsEl.children.length) {
      tabsEl.append(...TABS.map(t => h("button", {
        type: "button", class: "vt-" + t, title: TAB_HELP[t],
        onclick: () => {
          tab = t;
          limit = PAGE;
          save({ limit }, {}, { hash: t });
          render();
          // 分類列黏在頂端時切換，回到新清單的第一筆
          if (resultsEl.getBoundingClientRect().top < 0) resultsEl.scrollIntoView();
        }
      }, h("span", { class: "vt-label" }, icon(VERDICTS[t].icon),
        h("span", { class: "vt-full" }, VERDICTS[t].text), h("span", { class: "vt-short" }, SHORT[t])),
      h("span", { class: "vt-count" }))));
    }
    TABS.forEach((t, i) => {
      const b = tabsEl.children[i];
      b.setAttribute("aria-pressed", String(t === tab));
      b.lastChild.textContent = counts[t];
    });
    legend.querySelector("[data-tab-hint]").replaceChildren(h("b", null, counts[tab].toLocaleString("zh-TW") + " 系"), TAB_HELP[tab]);
    live.replaceChildren(...["above", "tie", "below"].map(t =>
      h("span", { class: "lb-item t-" + t }, SHORT[t], h("b", null, counts[t]))), h("span", { class: "lb-go" }, "看結果 ↓"));
  }

  function sortList(list) {
    const ps = r => r.ev.at ? r.ev.at.cut / parseCombo(r.ev.at.subj).length : 0;
    const cmp = {
      "margin-asc": (a, b) => Math.abs(a.ev.margin ?? 99) - Math.abs(b.ev.margin ?? 99) || ps(b) - ps(a),
      "margin-desc": (a, b) => Math.abs(b.ev.margin ?? 0) - Math.abs(a.ev.margin ?? 0),
      ps: (a, b) => ps(b) - ps(a),
      name: (a, b) => a.dept.hay.localeCompare(b.dept.hay, "zh-Hant"),
    }[f.sort.value];
    return list.sort(cmp);
  }

  /** 統計所有能判定的學年，包含選定年度，各年不一定連續。 */
  function pastYears(d, scores) {
    const all = data.years.map(yr => deptVerdict(d, scores, yr).verdict).filter(v => ["above", "tie", "below"].includes(v));
    if (all.length < 2) return null;
    const above = all.filter(v => v === "above").length;
    return "可比對 " + all.length + " 個學年，" + (above === all.length ? "都高於" : above ? "有 " + above + " 年高於" : "都未高於") + "門檻";
  }

  function card({ dept: d, ev }, scores) {
    const { at, year, record, verdict, missing, margin } = ev;
    const parts = [];
    if (verdict === "missing") {
      parts.push("還需要" + missing.map(k => SUBJECT_NAMES[k] || k).join("、"));
    } else {
      parts.push((at.stage === "ratio" ? "" : (STAGE_SHORT[at.stage] || at.stage) + " ") + comboPlus(at.subj).replaceAll("+", "") + "　你 " + at.you + "／門檻 " + at.cut);
      if (verdict === "tie") parts.push(tieNote(record, at));
      if (at.label !== "official" && LABELS[at.label]) parts.push(LABELS[at.label]);
      const past = pastYears(d, scores);
      if (past) parts.push(past);
    }
    const diff = margin > 0 ? "高 " + margin : margin < 0 ? "差 " + -margin : verdict === "tie" ? "同分" : null;
    return h("a", { class: "result", href: "/d/" + d.c + "/?year=" + year },
      h("div", { class: "r-school" }, d.school + (f.year.value ? "" : " · " + year + " 學年")),
      h("div", { class: "r-name" }, d.n),
      h("div", { class: "r-detail" }, parts.map(text => h("span", null, text))),
      h("div", { class: "r-right" }, verdictChip(verdict, diff || undefined)));
  }

  function render(append = false) {
    const started = hasScores();
    tabsEl.hidden = legend.hidden = !started;
    renderFilterButton();
    updateLive();
    if (!started) {
      listEl.replaceChildren(h("div", { class: "empty-state" },
        h("p", null, "在答案卡點選你的級分，就能看各校系的差距。"),
        h("p", { class: "small" }, "只劃有考的科目即可，未填的科目不會算成零分。")));
      moreBtn.hidden = true;
      return;
    }
    const list = filtered();
    renderTabs(list);
    const shown = sortList(list.filter(r => r.ev.verdict === tab));
    if (!append) listEl.replaceChildren();
    const start = listEl.childElementCount;
    const scores = getScores();
    listEl.append(...shown.slice(start, limit).map(r => card(r, scores)));
    if (append) listEl.children[start]?.focus();
    if (!shown.length) {
      const narrowed = f.q.value || f.group.value || f.confirmed.checked;
      const hint = list.length ? "其他分類裡有符合的校系，可切換上方分類。" : narrowed ? "目前的條件太窄了。" : "可以改選其他年度。";
      listEl.append(h("div", { class: "empty-state" }, h("p", null, "這一類沒有符合的校系。" + hint),
        narrowed ? h("button", { type: "button", class: "btn btn-ghost", onclick: resetFilters }, "清除篩選條件") : null));
    }
    moreBtn.hidden = shown.length <= limit;
    moreBtn.textContent = "顯示更多（還有 " + Math.max(0, shown.length - limit) + " 系）";
  }

  // 換級分會重新分類。清單長度不變，上一頁回來時才不會少掉已展開的部分。
  const update = () => { compute(); remember(); render(); };
  const refine = () => { limit = PAGE; remember(); render(); };
  window.addEventListener("at:scores", debounce(update, 40));
  f.q.addEventListener("input", debounce(refine, 80));
  [f.group, f.sort, f.confirmed].forEach(el => el.addEventListener("change", refine));
  f.year.addEventListener("change", () => {
    save({}, { year: f.year.value || "latest" });
    limit = PAGE;
    update();
  });
  moreBtn.addEventListener("click", () => { limit += PAGE; remember(); render(true); });
  compute();
  document.querySelector(".check-layout").classList.remove("is-loading");
  render();
  keepScroll();
  if (returning() && kept.y) restoreScroll();
  else if (hasScores() && TABS.includes(location.hash.slice(1)) && matchMedia("(max-width: 959px)").matches) {
    resultsEl.scrollIntoView();
  }
}
