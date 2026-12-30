// 同一個學年度控制表頭、實際校系代碼、各關結果與分布。
import { h, icon, getScores, hasScores, pushRecent, sumFor, evaluate, verdictChip, comboPlus, parseCombo,
  SUBJECTS, SUBJECT_NAMES, STAGE_NAMES, tieNote, hideTip } from "./core.js";
import { trendChart, distChart } from "./charts.js";
import { scoreEditor } from "./scores.js";
import { shareButton } from "./share.js";
import { getPocket, pocketButton } from "./pocket.js";

// 只收藏建站時已核對過落點的校系。切換歷年分頁時沿用同一個 page，不拿當年招生代碼查找。
function initPocket(id) {
  const entry = document.querySelector(".dept-sheet a.placement-link");
  if (!entry || new URL(entry.href).searchParams.get("dept") !== id) return;
  const name = document.querySelector(".dept-sheet .f-school .f-value").textContent
    + document.querySelector(".dept-sheet h1").textContent;
  const button = pocketButton(id, name);
  const label = h("span");
  button.append(label);
  function paint(list) {
    button.paint(list);
    const saved = list.includes(id);
    label.textContent = saved ? "已收藏" : "放進口袋";
    if (saved) button.setAttribute("aria-label", "已收藏，" + button.getAttribute("aria-label"));
  }
  paint(getPocket());
  window.addEventListener("at:pocket", event => paint(event.detail));
  entry.after(h("div", { class: "dept-pocket" }, button,
    h("a", { class: "link-btn", href: "/placement/#plan" }, "排六志願"),
    h("a", { class: "link-btn", href: "/placement/?list=pocket" }, "查看口袋名單", icon("arrow", "ic ic-xs"))));
}

export function init() {
  const data = JSON.parse(document.getElementById("dept-data").textContent);
  const tabs = [...document.querySelectorAll("[data-year-tab]")];
  const panels = [...document.querySelectorAll(".year-panel")];
  const youBox = document.querySelector("[data-you-box]");
  const ed = document.querySelector("[data-editor-panel]");
  const trendEl = document.querySelector('[data-chart="trend"]');
  const checkLink = document.querySelector("[data-check-link]");
  let active = tabs.find(t => t.getAttribute("aria-selected") === "true")?.dataset.yearTab;
  const url = new URL(location.href);
  pushRecent(data.code);
  initPocket(data.code);
  if (tabs.some(t => t.dataset.yearTab === url.searchParams.get("year"))) active = url.searchParams.get("year");
  const needed = new Set();
  for (const y of Object.values(data.years)) {
    for (const [, key] of y.chain) (parseCombo(key) || []).forEach(k => needed.add(k));
    for (const key of [...y.subjects || [], ...Object.keys(y.marks)]) needed.add(key);
  }
  const subjects = SUBJECTS.filter(k => needed.has(k) || (needed.has("數A/B") && ["數A", "數B"].includes(k)));
  const toggle = h("button", { type: "button", class: "link-btn", "aria-expanded": "false", "aria-controls": "dept-editor",
    onclick: () => {
      ed.hidden = !ed.hidden;
      toggle.setAttribute("aria-expanded", String(!ed.hidden));
      updateButton();
    }
  });
  function updateButton() {
    toggle.textContent = !ed.hidden ? "收起答案卡" : hasScores() ? "修改級分" : "劃上我的級分";
    toggle.className = !hasScores() && ed.hidden ? "btn btn-ink" : "link-btn";
  }
  const status = h("div", { class: "you-text", "aria-live": "polite" });
  ed.id = "dept-editor";
  if (subjects.length) {
    scoreEditor(ed, { subjects });
    youBox.append(status, toggle);
  }

  // 檢定標準逐科標出是否達標。數 A、數 B 擇一時，已有一科達標就不把另一科標成未達。
  function renderChecks(panel, scores) {
    const chips = [...panel.querySelectorAll("[data-check]")];
    const passed = chip => scores[chip.dataset.check] >= +chip.dataset.cut;
    const math = chips.filter(c => ["數A", "數B"].includes(c.dataset.check));
    const mathOk = math.length === 2 && math.some(passed);
    for (const chip of chips) {
      const you = scores[chip.dataset.check];
      const ok = passed(chip);
      const skip = you == null || (!ok && mathOk && math.includes(chip));
      chip.classList.toggle("is-pass", !skip && ok);
      chip.classList.toggle("is-fail", !skip && !ok);
      chip.querySelector("[data-check-you]").replaceChildren(...(skip ? [] :
        [icon(ok ? "check" : "x", "ic ic-xs"), h("span", { class: "sr-only" }, ok ? "你已達標" : "你未達標")]));
    }
  }

  function renderYou() {
    const scores = getScores();
    const y = data.years[active];
    const ev = evaluate(y.chain, scores, y);
    updateButton();
    const line = (main, sub) => [h("span", { class: "you-main" }, main), sub ? h("span", { class: "you-sub" }, sub) : null].filter(Boolean);
    if (ev.verdict === "nodata") {
      status.replaceChildren(...line(active + " 學年無法逐關試算，請看下方說明。"));
    } else if (!hasScores(scores)) {
      status.replaceChildren(...line("你的級分過得了嗎？", "劃上級分，逐關對照 " + active + " 學年門檻。"));
    } else if (ev.verdict === "missing") {
      status.replaceChildren(...line("還缺 " + ev.missing.map(k => SUBJECT_NAMES[k] || k).join("、"), "補上級分後才能對照 " + active + " 學年門檻。"));
    } else {
      const { at, margin } = ev;
      const diff = margin > 0 ? "高 " + margin + " 級分" : margin < 0 ? "差 " + -margin + " 級分" : "同分";
      const where = active + " 學年 · " + (margin < 0 ? "卡在" : "比到") + (STAGE_NAMES[at.stage] || at.stage) + (ev.verdict === "tie" ? " · " + tieNote(y, at) : "");
      status.replaceChildren(verdictChip(ev.verdict, diff),
        ...line([comboPlus(at.subj) + "　你 ", h("b", null, at.you), "／門檻 ", h("b", null, at.cut)], where));
    }
    const panel = panels.find(p => p.dataset.year === active);
    renderChecks(panel, scores);
    const steps = [...panel.querySelectorAll(".step")];
    const lastRatio = steps.filter(li => li.dataset.stage === "ratio").at(-1);
    for (const li of steps) {
      const slot = li.querySelector("[data-step-you]");
      slot.replaceChildren();
      // 倍率每一關都標差距，不只第一個沒過的；超篩只在真的比到時才標
      const step = li.dataset.stage === "ratio"
        ? { you: sumFor(scores, li.dataset.subj), cut: li.dataset.value === "" ? null : +li.dataset.value }
        : ev.steps?.find(st => st.stage === li.dataset.stage && st.subj === li.dataset.subj);
      if (!step || step.you == null || step.cut == null || li.dataset.label === "reported") continue;
      const diff = step.you - step.cut;
      const reached = li.dataset.stage === "ratio" && (li !== lastRatio || y.over === false);
      slot.append(h("span", null, h("span", { class: "you-dot" }), "你 ", h("b", null, step.you)),
        diff > 0 ? verdictChip("above", "高 " + diff) : diff < 0 ? verdictChip("below", "差 " + -diff)
          : reached ? verdictChip("above", "達標") : verdictChip("tie", "同分"));
    }
    const el = panel.querySelector('[data-chart="dist"]');
    if (el && y.dist) {
      const same = y.headline && comboPlus(y.headline.subj) === comboPlus(y.dist.subj);
      distChart(el, y.dist, {
        cut: same ? y.headline.value : null,
        you: sumFor(scores, y.dist.subj),
      });
    }
  }

  function renderTrend() {
    if (!trendEl) return;
    trendEl.replaceChildren();
    for (const series of data.trend.filter(t => t.points.length > 1)) {
      const wrap = h("div");
      trendEl.append(wrap);
      trendChart(wrap, series, { years: data.years_all, you: sumFor(getScores(), series.subj) });
    }
  }

  function select(year, focus = false) {
    active = year;
    hideTip();
    tabs.forEach(t => {
      const on = t.dataset.yearTab === year;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
      if (on && focus) t.focus();
    });
    panels.forEach(p => { p.hidden = p.dataset.year !== year; });
    document.querySelectorAll("[data-headline], [data-year-code]").forEach(el => {
      el.hidden = (el.dataset.headline || el.dataset.yearCode) !== year;
    });
    checkLink.href = "/check/?year=" + year;
    renderYou();
  }
  function switchYear(year, focus) {
    url.hash = location.hash;
    url.searchParams.set("year", year);
    if (url.hash.startsWith("#over-")) url.hash = "over-" + year;
    if (url.hash.startsWith("#yp-")) url.hash = "yp-" + year;
    history.replaceState(null, "", url);
    select(year, focus);
  }
  tabs.forEach((t, i) => {
    t.addEventListener("click", () => switchYear(t.dataset.yearTab));
    t.addEventListener("keydown", e => {
      const next = { ArrowRight: (i + 1) % tabs.length, ArrowLeft: (i + tabs.length - 1) % tabs.length,
        Home: 0, End: tabs.length - 1 }[e.key];
      if (next == null) return;
      e.preventDefault();
      switchYear(tabs[next].dataset.yearTab, true);
    });
  });
  document.querySelector(".crumbs").append(shareButton(
    () => location.origin + location.pathname + "?year=" + active, document.title));
  window.addEventListener("at:scores", () => { renderYou(); renderTrend(); });
  select(active);
  renderTrend();
  document.querySelectorAll("[data-select-year]").forEach(link => {
    link.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button !== 0) return;
      event.preventDefault();
      switchYear(link.dataset.selectYear);
      location.hash = "gates";   // 翻回「各關門檻」，由 folio.js 處理
    });
  });
}
