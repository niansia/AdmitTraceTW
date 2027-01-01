// 這頁才載入預測。級分沿用全站答案卡，篩選與試算都在本頁進行，不會送出任何資料。
import { h, s, icon, badge, verdictChip, loadJSON, getScores, hasScores, normalizeText, debounce,
  parseCombo, SUBJECT_NAMES } from "./core.js";
import { departmentTerms, matchDepartments } from "./department-search.js";
import { initScoreCard } from "./scores.js";
import { evaluatePlacement, bandIndex } from "./placement.js";
import { loadIntro, introLine } from "./intro.js";
import { initStanding } from "./standing.js";
import { initPlanner } from "./plan.js";
import { rankTable, standing, share, people, places } from "./cumulative.js";
import { getPocket, clearPocket, restorePocket, pocketButton } from "./pocket.js";
import { params, memo, save, keepScroll, restoreScroll, returning } from "./trail.js";

const PAGE_SIZE = 20;
const CHIPS = ["above", "above", "tie", "below", "below"];
const order = new Intl.Collator("zh-Hant-TW", { numeric: true });
const count = n => n.toLocaleString("zh-TW");
const subject = k => k === "數A/B" ? "數學 A 或數學 B" : SUBJECT_NAMES[k] || k;

function percent(p) {
  // 量化後的機率表首尾會落在 0 或 1，避免把極端預測寫成確定結果。
  if (p < 0.001) return "<0.1%";
  if (p > 0.999) return ">99.9%";
  const rounded = Math.round(1000 * p) / 1000;
  const prefix = bandIndex(rounded) > bandIndex(p) ? ">" : bandIndex(rounded) < bandIndex(p) ? "<" : "";
  return prefix + (rounded * 100).toFixed(1) + "%";
}

function rowsFrom(data) {
  return Object.entries(data.departments).map(([uid, dept]) => {
    // 舊年度沿用的識別碼可能有年份或性別、主修後綴，網址只看 page。
    const code = uid.split(":").at(-1).slice(0, 6);
    const terms = departmentTerms(data, dept.school, dept.name);
    const stages = dept.stages.map(values => Object.fromEntries(data.stage_fields.map((k, i) => [k, values[i]])));
    // 指定校系的網址：有校系頁的用校系頁網址；新系組用「116-代碼」，不和歷年代碼混用。
    const id = dept.page || data.year + "-" + uid;
    const major = (dept.page ? data.intro?.d[dept.page] : data.intro?.new[code])?.[0] || 0;
    // 末關每科平均的預測中位級分。只用來排列機率相同的系組，不是分數，也不顯示。
    const last = stages.at(-1), level = last ? last.mid / parseCombo(last.subjects).length : 0;
    return { uid, id, code, terms, ...dept, stages, level, major: String(major), rules: data.criteria?.[uid],
      schoolCode: code.slice(0, 3), group: dept.group || "未分類", groupSlug: data.group_slugs[dept.group] || "other" };
  });
}

/** 檢定標準。寫法和校系頁的檢定格相同，達標與否附圖示與文字。 */
function checkDetails(dept, scores) {
  const chips = [], extra = [];
  const either = dept.marks["數A"] != null && dept.marks["數B"] != null;
  const passed = key => scores[key] != null && scores[key] >= dept.marks[key];
  const mathOk = either && (passed("數A") || passed("數B"));
  for (const field of dept.check.split(";")) {
    const [key, level] = field.trim().split(":");
    if (!key) continue;
    const cut = dept.marks[key];
    if (cut == null) { extra.push(key + " " + level); continue; }
    const you = scores[key], ok = passed(key);
    const skip = you == null || (!ok && mathOk && key.startsWith("數"));
    chips.push(h("li", { class: "ck" + (skip ? "" : ok ? " is-pass" : " is-fail") },
      h("span", null, key + " " + level), h("b", null, cut),
      skip ? null : h("span", { class: "ck-you" }, icon(ok ? "check" : "x", "ic ic-xs"),
        h("span", { class: "sr-only" }, ok ? "你已達標" : "你未達標"))));
  }
  if (!chips.length && !extra.length) return null;
  return h("section", { class: "pl-block pl-checks" }, h("h4", null, "先通過檢定"),
    chips.length ? h("ul", { class: "checks" }, chips) : null,
    either ? h("p", { class: "note" }, "數 A、數 B 擇一達標即可。") : null,
    extra.length ? h("p", { class: "pl-caution" }, "須另核對檢定　" + extra.join("、")) : null);
}

/** 預測限制。清單上用短標籤，展開後寫完整。 */
function notices(dept) {
  // 當年差異以分則為準，預測模型可能尚未連到更名前的資料。
  const changes = dept.rules?.flags;
  const multiplier = changes ? changes.includes("篩選倍率調整") : dept.changed === "mult";
  const subjectChange = changes ? changes.some(f => /^倍率(科目|組合|順序)/.test(f)) : dept.changed === "subjects";
  return [
    dept.incomplete && ["有一關缺資料", "有一關資料不完整，未計入。"],
    dept.other?.length && ["另有" + (dept.other.some(o => o.startsWith("術科")) ? "術科" : " APCS ") + "關卡",
      "另有 " + dept.other.join("、") + " 等關卡未計入。"],
    dept.setting_year && ["沿用 " + dept.setting_year + " 年設定", "一階預估沿用 " + dept.setting_year + " 年名額與倍率。"],
    multiplier && ["倍率有改", "今年倍率有改，和過去的門檻不能直接比。"],
    subjectChange && ["採計有改", "今年的採計科目、組合或順序有變動，請核對分則。"],
    dept.rules?.status === "unseen" && ["去年沒有同名校系", "去年沒有同名校系，請查閱今年簡章。"],
    dept.rules?.status === "added" && ["組別異動", "去年沒有這個組別。"],
    dept.rules?.status === "regrouped" && ["分組調整", "今年分組調整，去年資料僅供參考。"],
    dept.rules?.status === "renamed" && ["校系改名", dept.former ? "今年由「" + dept.former.name + "」更名，預測採用舊系名的歷年資料。" :
      dept.new ? "今年校系改名，預測尚未採用舊系名的歷年資料。" : "今年校系改名，請查看篩選標準的更名說明。"],
    dept.rules?.flags.some(x => x.startsWith("超篩")) && ["超篩比序調整", "去年的超篩分界不能直接套用。"],
    dept.new && !dept.rules && ["缺少歷年對照", "沒有可直接對照的歷年門檻。"],
    dept.stages.some(st => st.years <= 1) && ["歷史資料少", "有關卡同科目的歷史資料只有一年或更少，預測較不穩定。"],
  ].filter(Boolean);
}

// 非學測關卡只有名稱，無從還原插在第幾關。此時只編列學測的相對順序。
function stageLabel(dept, i) {
  return dept.other?.length || dept.incomplete ? "學測第 " + (i + 1) + " 關" : "第 " + (i + 1) + " 關";
}

/** 一關的範圍圖：灰帶是中間八成、直線是中位、紅點是你。數字都寫在旁邊，圖只幫忙看遠近。 */
function rangeBar(st) {
  const values = [st.low, st.high, st.mid, st.you ?? st.mid];
  const span = Math.max(8, Math.max(...values) - Math.min(...values) + 2);
  const start = (Math.max(...values) + Math.min(...values) - span) / 2;
  const at = v => (100 * (v - start) / span).toFixed(1) + "%";
  return s("svg", { class: "pl-range", height: 20, "aria-hidden": "true" },
    s("line", { class: "base-line", x1: "0", x2: "100%", y1: 10, y2: 10 }),
    s("rect", { class: "pl-band-fill", x: at(st.low - 0.35), y: 5, height: 10, rx: 4,
      width: (100 * (st.high - st.low + 0.7) / span).toFixed(1) + "%" }),
    s("line", { class: "cut-line", x1: at(st.mid), x2: at(st.mid), y1: 2, y2: 18 }),
    st.you == null ? null : s("circle", { class: "pl-you-dot", cx: at(st.you), cy: 10, r: 6 }));
}

/** 你和預測門檻的級分，各排在全國第幾名。門檻的名次是該級分以上的累計人數。 */
function numbers(st, data) {
  const above = rankTable(data.ceec, data.table_year, st.subjects)?.above;
  const you = standing(data.ceec, data.table_year, st.subjects, st.you);
  const range = (a, b, text = x => x) => a === b ? text(a) : text(a) + "–" + text(b);
  const row = (name, grade, rank, cls) => [h("dt", { class: cls }, cls ? h("span", { class: "you-dot" }) : null, name),
    h("dd", { class: cls }, h("b", null, grade)), h("dd", { class: cls }, rank ? "第 " + rank + " 名" : null)];
  return h("dl", { class: "pl-nums" }, row("你", st.you ?? "—", you && (you.same ? places(you) : people(you.last)), "pl-you"),
    row("預測中位", st.mid, above && people(above[st.mid])),
    row("八成範圍", range(st.low, st.high), above && range(above[st.high], above[st.low], people)));
}

function stageList(dept, ev, data) {
  const lowest = ev.bottleneck == null || ev.stages.length < 2 ? null : ev.stages[ev.bottleneck].probability;
  return h("section", { class: "pl-block pl-stages" }, h("h4", null, "各關預測"),
    h("ol", { class: "steps pl-steps" }, ev.stages.map((st, i) => h("li", { class: "step" },
      h("span", { class: "step-no", "aria-hidden": "true" }, i + 1),
      h("div", { class: "pl-step" },
        h("div", { class: "step-title" }, h("span", { class: "sr-only" }, stageLabel(dept, i)),
          h("span", { class: "step-subj" }, parseCombo(st.subjects).map(k => h("span", { class: "subj" }, k))),
          h("span", { class: "step-mult" }, st.mult + " 倍"),
          st.probability != null && st.probability === lowest ? h("span", { class: "pl-weak" }, "最可能卡在這關") : null,
          st.years <= 1 ? h("span", { class: "badge b-reference" }, "資料少") : null),
        rangeBar(st),
        numbers(st, data)),
      h("div", { class: "pl-p" }, h("b", null, st.probability == null ? "—" : percent(st.probability)), h("small", null, "達標"))))),
    data.ceec ? h("p", { class: "note" }, "名次是 " + data.table_year + " 年報考相同科目的全國考生排名，不是這個系申請者的排名。") : null);
}

/** 末關同分機率和歷年超篩放在一起看：先知道同分的可能，再看過去同分時比到哪裡。 */
function overBlock(dept, ev, year) {
  const reports = dept.reports || [], past = dept.page || dept.former?.page;
  const tie = ev.tie != null
    ? h("p", null, "你剛好落在末關門檻的機率 ", h("b", null, ev.tie === 0 ? "0%" : percent(ev.tie)),
      ev.tie > 0 ? "，同分時可能再比超篩。" : "。")
    : ev.status === "ok" ? h("p", null, "未計入完整末關，無法估算同分機率。") : null;
  if (!tie && !reports.length && !past && !dept.rules) return null;
  const order = dept.rules?.order;
  const current = !dept.rules ? null : h("p", { class: "pl-order" }, h("b", null, year + " 年比序　"),
    order == null ? "尚未收錄，請查簡章" : order.length ? order.join(" → ") : "簡章未列超篩比序",
    h("span", { class: "note" }, "（不納入機率）"));
  return h("section", { class: "pl-block pl-tie" }, h("h4", null, "同分時的超篩"), tie,
    current,
    reports.length ? h("div", { class: "pl-reports" },
      h("ul", null, reports.map(([year, step, subjects, score, n, label]) =>
        h("li", null, h("a", { href: "/d/" + past + "/?year=" + year + "#over-" + year },
          year + " 年" + (step ? "第 " + step + " 項" : "順序待核")),
        h("span", null, subjects.replaceAll("+", "") + " ", h("b", null, score)), h("small", null, n + (label === "web" ? " 篇" : " 筆")), badge(label)))),
      h("p", { class: "note" }, (dept.former ? "這是更名前「" + dept.former.name + "」的紀錄。" : "") + "來自學生回報與公開文章，未納入本次預測。各年採計與順序可能不同。"))
      : past ? h("p", { class: "note" }, "歷年沒有可公布的超篩回報。") : null);
}

function links(dept, ev, data, single) {
  // 沒有 page 的系組不連校系頁，改連依系名配對的學類介紹（/m/<學類>/），不會借用別系的門檻或回報。
  const intro = introLine(data.intro, dept);
  const known = ev.stages.filter(st => st.you != null), combo = (ev.stages[ev.bottleneck] || known.at(-1))?.subjects;
  const more = [
    data.ceec && combo ? h("a", { href: "#standing", "data-pl-combo": combo }, combo.replaceAll("+", "") + " 的全國分布", icon("arrow", "ic ic-xs")) : null,
    dept.page || dept.former ? h("a", { href: "/d/" + (dept.page || dept.former.page) + "/#criteria" }, "歷年門檻與比序", icon("arrow", "ic ic-xs")) : null,
    single ? null : h("a", { href: "/placement/?dept=" + encodeURIComponent(dept.id), "data-pl-only": dept.id }, "只看這個系", icon("arrow", "ic ic-xs")),
  ];
  const el = intro || h("div", { class: "pl-intro" });
  const own = el.querySelector(":scope > a");
  if (own) more.unshift(own);
  el.append(h("div", { class: "pl-links" }, more));
  return el;
}

function outcome(ev, data) {
  if (ev.status === "failed") {
    const f = ev.failed;
    return { chip: verdictChip("below", "檢定未過"), text: subject(f.subj) + " " + f.you + " 級分，檢定須達 " + f.cut + " 級分" };
  }
  if (ev.status === "missing") {
    return { chip: verdictChip("missing", "缺少級分"), text: "請補上" + ev.missing.map(subject).join("、") };
  }
  const i = bandIndex(ev.probability);
  return { chip: verdictChip(CHIPS[i], data.bands[i].name), odds: percent(ev.probability), band: data.bands[i] };
}

function hint(dept, ev, data, single) {
  if (ev.bottleneck == null) return null;
  const st = ev.stages[ev.bottleneck];
  const weak = ev.stages.filter(x => x.probability === st.probability).length;
  const partial = dept.other?.length || dept.incomplete;
  const rank = standing(data.ceec, data.table_year, st.subjects, st.you);
  const label = ev.stages.length === 1 ? (partial ? "唯一學測關卡 " : "") : weak > 1 ? "" : "最難關 ";
  return [h("span", null, label, h("b", null, st.subjects.replaceAll("+", ""))),
    rank ? h("span", { class: "pl-top" }, (single ? "全國前 " : "前 ") + share(rank.to)) : null,
    h("span", null, "你 ", h("b", null, st.you), "／預測 " + st.mid + (single && st.low !== st.high ? "（" + st.low + "–" + st.high + "）" : "")),
];
}

function ruleLink(dept, year) {
  if (!dept.rules) return null;
  const labels = { added: "去年沒有這個組別", regrouped: "分組調整", unseen: "去年沒有同名校系", renamed: "校系改名" };
  const summary = [labels[dept.rules.status], ...dept.rules.flags].filter(Boolean);
  return h("a", { class: "pl-rule", href: "/criteria/?dept=" + dept.rules.code },
    h("b", null, year + " 年篩選標準" + (dept.setting_year ? " · " + dept.rules.code : "")),
    h("span", null, summary.join("、") || "對照去年"),
    icon("arrow", "ic ic-sm"));
}

function detail({ dept, ev }, data, single) {
  const { band } = outcome(ev, data);
  const partial = dept.other?.length || dept.incomplete;
  const notes = notices(dept);
  return h("div", { class: "pl-detail" },
    single ? null : h("p", { class: "pl-meta" }, dept.group + " · " + dept.quota + " 名 · " + (dept.setting_year ? dept.setting_year + " 年代碼 " : "代碼 ") + dept.code),
    notes.length ? h("ul", { class: "pl-notes" }, notes.map(([, text]) => h("li", null, text))) : null,
    band ? h("p", { class: "pl-facts" }, partial ? "學測關卡合併機率 " : "合併機率 ", h("b", null, percent(ev.probability)),
      "，屬於「" + band.name + "」。拿過去的級分分布回測，同一級的實際過關率是 ", h("b", null, (band.passed * 100).toFixed(2) + "%"),
      "。這是第一階段達標機率，不是錄取機率。") : null,
    ruleLink(dept, data.year),
    stageList(dept, ev, data), checkDetails(dept, getScores()), overBlock(dept, ev, data.year),
    data.planner.entry(dept), links(dept, ev, data, single));
}

/** 清單的一列：系名、機率、最弱的一關。其他都點開再看；預測的限制只留最重要的一個標籤。 */
function card(row, data, { open = false, single = false, blank = false } = {}) {
  const { dept, ev } = row;
  const result = outcome(ev, data);
  const id = "pl-" + dept.uid.replace(":", "-");
  const caret = h("span", { class: "pl-caret", "aria-hidden": "true" });
  const cautions = notices(dept);
  const button = h("button", { type: "button", class: "pl-open", "aria-controls": id }, dept.name, caret);
  const box = h("div", { id, class: "pl-panel", hidden: true });
  const summary = h("div", { class: "pl-summary" },
    h("div", { class: "pl-id" },
      h("small", null, dept.school + (single ? " · " + (dept.setting_year ? dept.setting_year + " 年代碼 " : "") + dept.code : "")),
      h("h3", null, single ? dept.name : button)),
    h("div", { class: "pl-odds" }, blank ? h("small", null, "劃卡後計算")
      : [result.odds ? h("strong", null, result.odds) : null, result.chip]),
    h("p", { class: "pl-hint" }, blank
      ? dept.stages.map(st => h("span", null, st.subjects.replaceAll("+", "") + " 預測 ", h("b", null, st.mid)))
      : result.text || hint(dept, ev, data, single)),
    h("div", { class: "pl-tags" }, limits(dept, data).map(([kind, title]) => h("span", { class: "kind k-" + kind }, title)),
      !single && cautions.length ? h("span", { class: "is-note" }, cautions[0][0] + (cautions.length > 1 ? " 等 " + cautions.length + " 項提醒" : "")) : null,
      single ? h("span", null, dept.group + " · " + dept.quota + " 名") : null),
    pocketButton(dept.id, dept.school + dept.name));
  const toggle = on => {
    if (on && !box.children.length) box.append(detail(row, data, single));
    box.hidden = !on;
    button.setAttribute("aria-expanded", String(on));
  };
  button.addEventListener("click", () => {
    toggle(box.hidden);
    const opened = new Set(memo().open || []);
    if (box.hidden) opened.delete(dept.uid); else opened.add(dept.uid);
    save({ open: [...opened] });
  });
  toggle(open || single);
  return h("article", { class: "pl-result" + (single ? " is-single" : ""), "data-uid": dept.uid,
    "data-status": blank ? "blank" : ev.status }, summary, box);
}

/** 資格與綁約標籤，只取會影響能不能報名的種類。 */
function limits(dept, data) {
  const tags = (dept.page ? data.intro?.d[dept.page] : data.intro?.new[dept.code])?.[1] || [];
  return tags.map(i => data.intro.tags[i]).filter(([kind]) => kind === "limit" || kind === "bind");
}

function bind(data) {
  const rows = rowsFrom(data);
  const get = name => document.querySelector("[data-pl-" + name + "]");
  const q = get("search"), school = get("school"), group = get("group"), sort = get("sort");
  const majorSelect = get("major"), clearButton = get("pocket-clear");
  const bands = [...document.querySelectorAll("[data-pl-band]")];
  const status = get("status"), list = get("results"), jump = get("page"), reset = get("reset"), chips = get("chips");
  const prev = get("prev"), next = get("next"), pager = get("pages"), tools = get("tools"), focusBar = get("focus");
  const pocketTab = get("pocket"), toggle = get("toggle"), more = document.getElementById("pl-more");
  const live = document.querySelector("[data-live-bar]"), top = document.getElementById("matches");
  const layout = document.querySelector(".pl-layout");
  const pageTitle = document.title;
  const byId = new Map(rows.map(dept => [dept.id, dept]));

  const populate = (input, value, label) => {
    const options = [...new Map(rows.map(r => [r[value], r[label]]))].sort((a, b) => order.compare(a[1], b[1]));
    for (const [v, text] of options) input.append(h("option", { value: v }, text));
  };
  populate(school, "schoolCode", "school");
  populate(group, "groupSlug", "group");

  let evaluated = [], filtered = [], page = 0, band = "", major = "", dept = "", pocketOnly = false, seen = false;
  let scope = [], cleared = [], majorKey = null;
  const names = data.intro?.majors || {};
  function syncMajors() {
    if (!majorSelect || !data.intro) return;
    const key = [school.value, group.value].join("/");
    if (majorKey !== key || (major && ![...majorSelect.options].some(o => o.value === major))) {
      majorKey = key;
      const ids = new Set(rows.filter(r => (!school.value || r.schoolCode === school.value) &&
        (!group.value || r.groupSlug === group.value)).map(r => r.major));
      // 從校系頁帶來的條件要保留，即使這一組篩選剛好沒有預測。
      if (major) ids.add(major);
      const options = [...ids].filter(id => Object.hasOwn(names, id)).sort((a, b) => order.compare(names[a], names[b]));
      majorSelect.replaceChildren(h("option", { value: "" }, "全部學類"), ...options.map(id => h("option", { value: id }, names[id])));
      majorSelect.parentElement.hidden = !options.length;
    }
    majorSelect.value = major;
  }
  const codeOrder = (a, b) => a.dept.code.localeCompare(b.dept.code) || order.compare(a.dept.name, b.dept.name);
  const rank = { ok: 0, missing: 1, failed: 2 };
  function compare(a, b) {
    if (sort.value === "school") return order.compare(a.dept.school, b.dept.school) || codeOrder(a, b);
    if (sort.value === "code") return codeOrder(a, b);
    const diff = rank[a.ev.status] - rank[b.ev.status];
    if (diff || a.ev.status !== "ok") return diff || codeOrder(a, b);
    // 顯示到小數第一位，所以也以這個精度比大小。機率看起來一樣時，門檻高的系組排前面。
    const [pa, pb] = [a, b].map(r => Math.round(1000 * r.ev.probability));
    const by = sort.value === "middle" ? Math.abs(pa - 500) - Math.abs(pb - 500) :
      sort.value === "low" ? pa - pb : pb - pa;
    return by || b.dept.level - a.dept.level || codeOrder(a, b);
  }

  // ── 網址與瀏覽紀錄 ──
  const setIf = (input, value) => { input.value = [...input.options].some(o => o.value === value) ? value : input.options[0].value; };
  function read() {
    const p = params(), kept = memo();
    setIf(school, p.get("school"));
    setIf(group, p.get("group"));
    setIf(sort, p.get("sort"));
    band = bands.some(b => b.dataset.plBand === p.get("band")) ? p.get("band") : "";
    major = Object.hasOwn(names, p.get("major")) ? p.get("major") : "";
    dept = p.get("dept") || "";
    pocketOnly = p.get("list") === "pocket";
    page = Math.max(0, (Number.parseInt(p.get("page"), 10) || 1) - 1);
    q.value = kept.q || "";
  }
  const query = () => ({ school: school.value, group: group.value, major, band, dept,
    sort: sort.value === "high" ? "" : sort.value, list: pocketOnly ? "pocket" : "", page: page ? page + 1 : "" });
  const write = (push = false) => save({ q: q.value.trim(), open: [] }, query(), { push });
  /** 換條件：頁碼回到第一頁。push 用在「換一份清單」，上一頁就能回來；微調條件不增加紀錄。 */
  function change(push = false) {
    page = 0;
    write(push);
    render();
  }
  function clear(keepPocket = false) {
    q.value = school.value = group.value = "";
    sort.value = "high";
    band = major = dept = "";
    pocketOnly = keepPocket === true;
    change(true);
  }

  function renderBands(base) {
    const counts = { missing: 0, failed: 0 };
    for (const { ev } of base) {
      const key = ev.status === "ok" ? bandIndex(ev.probability) : ev.status;
      counts[key] = (counts[key] || 0) + 1;
    }
    for (const b of bands) {
      const key = b.dataset.plBand;
      b.querySelector("b").textContent = count(key ? counts[key] || 0 : base.length);
      b.setAttribute("aria-pressed", String(key === band));
    }
  }
  function renderChips() {
    const items = [
      q.value.trim() && ["搜尋：" + q.value.trim(), () => { q.value = ""; }],
      school.value && [school.selectedOptions[0].textContent, () => { school.value = ""; }],
      group.value && [group.selectedOptions[0].textContent + "學群", () => { group.value = ""; }],
      major && [data.intro.majors[major], () => { major = ""; }],
      band && [bands.find(b => b.dataset.plBand === band).dataset.name, () => { band = ""; }],
      pocketOnly && ["只看口袋名單", () => { pocketOnly = false; }],
    ].filter(Boolean);
    chips.hidden = !items.length;
    chips.replaceChildren(...items.map(([label, drop]) => h("button", { type: "button", class: "chip", "aria-label": "移除條件 " + label,
      onclick: () => { drop(); change(); status.focus({ preventScroll: true }); } }, label, icon("x", "ic ic-xs"))));
    reset.hidden = items.length === Number(pocketOnly) && sort.value === "high";
    reset.textContent = pocketOnly ? "清除篩選" : "清除全部";
    const n = [school.value, group.value, major].filter(Boolean).length;
    toggle.replaceChildren("條件", n ? h("b", { class: "count-dot", "aria-label": "已套用 " + n + " 項" }, n) : "");
  }
  function renderPocket(list = getPocket()) {
    const n = list.filter(id => byId.has(id)).length;
    if (list.length) cleared = [];
    pocketTab.hidden = !n && !pocketOnly;
    pocketTab.replaceChildren("口袋名單", h("b", null, n));
    pocketTab.setAttribute("aria-pressed", String(pocketOnly));
    get("plan").hidden = !pocketOnly;
    clearButton.hidden = !pocketOnly || (!list.length && !cleared.length);
    clearButton.textContent = cleared.length ? "復原清空" : "清空名單";
  }

  function showPage(index) {
    page = index;
    jump.value = String(page);
    prev.disabled = page === 0;
    next.disabled = (page + 1) * PAGE_SIZE >= filtered.length;
    const opened = new Set(memo().open || []), blank = !hasScores();
    list.replaceChildren(h("div", { class: "pl-list sheet flush" }, filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)
      .map(r => card(r, data, { open: opened.has(r.dept.uid), blank }))));
  }
  function goPage(index) {
    page = index;
    write(true);
    render();
    status.focus({ preventScroll: true });
    top.scrollIntoView();
  }

  const goto = target => h("a", { href: "/placement/?" + new URLSearchParams(target),
    onclick: event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      show(target);
    } });
  /** 換到另一份清單或指定校系，留下上一頁可以回來的紀錄。 */
  function show(target) {
    q.value = band = major = dept = "";
    pocketOnly = false;
    sort.value = "high";
    setIf(school, target.school || "");
    setIf(group, target.group || "");
    major = target.major || "";
    dept = target.dept || "";
    page = 0;
    write(true);
    render();
    (dept ? layout : top).scrollIntoView();
    if (dept) focusBar.focus({ preventScroll: true });
  }

  /** 指定單一校系：只放這一系，附回校系頁、同校、同學群，不用重新搜尋。 */
  function renderSingle() {
    const target = byId.get(dept);
    const back = target?.page || (!target && data.intro?.d[dept] ? dept : "");
    const blank = !hasScores();
    focusBar.replaceChildren(...[
      back ? h("a", { class: "link-btn", href: "/d/" + back + "/" }, "← 回校系頁") : null,
      target ? h("p", null, h("small", null, target.school), h("b", null, target.name),
        blank ? h("span", null, "劃好級分，就會算出這個系的達標機率") : null) : null,
      h("button", { type: "button", class: "btn btn-ghost", "data-pl-all": true, onclick: clear }, "看全部 " + count(rows.length) + " 個系組"),
    ].filter(Boolean));
    pager.hidden = true;
    if (!target) {
      document.title = pageTitle;
      status.textContent = "找不到這個系組的 " + data.year + " 年預測。";
      list.replaceChildren(h("div", { class: "sheet empty-state" },
        h("p", null, "可能改名、改組、停招，或網址不完整。可以從完整清單用校名、科系或代碼找。"),
        h("button", { type: "button", class: "btn btn-ghost", onclick: clear }, "看完整清單")));
      return;
    }
    document.title = target.school + " " + target.name + " " + pageTitle;
    const row = evaluated.find(r => r.dept === target);
    status.textContent = "";
    const link = (to, n, label) => { const a = goto(to); a.append(h("b", null, label), h("span", null, n + " 個系組")); return a; };
    const same = key => rows.filter(r => r[key] === target[key]).length;
    list.replaceChildren(...[
      card(row, data, { single: true, blank }),
      h("nav", { class: "pl-next", "aria-label": "接著看其他系組" }, h("h3", null, "接著看"),
        link({ school: target.schoolCode }, same("schoolCode"), "同校 " + target.school),
        target.groupSlug !== "other" ? link({ group: target.groupSlug }, same("groupSlug"), "同學群 " + target.group) : null,
        target.major !== "0" ? link({ major: target.major }, same("major"), "同學類 " + data.intro.majors[target.major]) : null),
    ]);
  }

  function renderLive() {
    if (!hasScores() || (dept ? !byId.has(dept) : !scope.length)) { live.hidden = true; return; }
    const one = dept && evaluated.find(r => r.dept.id === dept);
    if (one) {
      const o = outcome(one.ev, data);
      live.replaceChildren(h("span", { class: "lb-item" }, one.dept.name), h("span", { class: "lb-item" }, h("b", null, o.odds || ""), o.chip.textContent));
    } else {
      const n = i => scope.filter(({ ev }) => ev.status === "ok" && bandIndex(ev.probability) === i).length;
      live.replaceChildren(...[0, 1, 2].map(i => h("span", { class: "lb-item" }, data.bands[i].name, h("b", null, count(n(i))))));
    }
    live.append(h("span", { class: "lb-go" }, "看結果 ↓"));
    live.hidden = seen;
  }

  function render() {
    const single = !!dept;
    layout.classList.toggle("is-single", single);
    tools.hidden = single;
    focusBar.hidden = !single;
    if (single) { renderLive(); renderSingle(); return; }
    document.title = pageTitle;
    syncMajors();
    renderChips();
    renderPocket();
    const text = normalizeText(q.value), blank = !hasScores(), pocket = pocketOnly ? new Set(getPocket().filter(id => byId.has(id))) : null;
    const base = matchDepartments(evaluated.filter(({ dept: d }) =>
      (!school.value || school.value === d.schoolCode) && (!group.value || group.value === d.groupSlug) &&
      (!major || major === d.major) && (!pocket || pocket.has(d.id))), text);
    scope = base;
    renderLive();
    const noPocket = pocketOnly && !pocket.size;
    get("bands").hidden = blank || noPocket;
    if (!blank) renderBands(base);
    filtered = base.filter(({ ev }) => blank || !band || band === (ev.status === "ok" ? String(bandIndex(ev.probability)) : ev.status))
      .sort(blank ? (sort.value === "code" ? codeOrder : (a, b) => order.compare(a.dept.school, b.dept.school) || codeOrder(a, b)) : compare);
    const pages = Math.ceil(filtered.length / PAGE_SIZE);
    if (page > Math.max(0, pages - 1)) {
      page = Math.max(0, pages - 1);
      save({}, { page: page ? page + 1 : "" });
    }
    status.replaceChildren(h("strong", null, count(filtered.length) + " 個系組"),
      blank ? h("span", null, "劃卡後計算機率") : "",
      pages > 1 ? h("span", null, "第 " + (page + 1) + " / " + pages + " 頁") : "");
    pager.hidden = pages < 2;
    if (!filtered.length) {
      list.replaceChildren(h("div", { class: "sheet empty-state" },
        h("p", null, noPocket ? "口袋名單還是空的。在完整清單按系名旁的書籤，就能把想比較的系組放在一起看。"
          : pocketOnly ? "口袋名單裡沒有符合這些條件的系組。" : "沒有符合條件的系組，請放寬學校、學群或機率等級。"),
        h("button", { type: "button", class: "btn btn-ghost", onclick: () => clear(pocketOnly && !noPocket) },
          noPocket ? "看完整清單" : pocketOnly ? "查看整份口袋名單" : "清除全部條件")));
      return;
    }
    jump.replaceChildren(...Array.from({ length: pages }, (_, i) =>
      h("option", { value: String(i) }, (i + 1) + " / " + pages + " 頁")));
    showPage(page);
  }

  function compute() {
    const scores = getScores();
    evaluated = rows.map(row => ({ dept: row, ev: evaluatePlacement(row, scores, data.rho) }));
    data.planner.update(evaluated);
    render();
  }

  status.tabIndex = focusBar.tabIndex = -1;
  tools.disabled = sort.disabled = false;
  q.addEventListener("input", debounce(() => change(), 120));
  for (const input of [school, group]) input.addEventListener("change", () => {
    if (!rows.some(d => d.major === major && (!school.value || d.schoolCode === school.value) &&
      (!group.value || d.groupSlug === group.value))) major = "";
    change();
  });
  sort.addEventListener("change", () => change());
  majorSelect?.addEventListener("change", () => { major = majorSelect.value; change(); });
  for (const b of bands) b.addEventListener("click", () => { band = b.dataset.plBand; change(); });
  toggle.addEventListener("click", () => toggle.setAttribute("aria-expanded", String(more.classList.toggle("is-open"))));
  reset.addEventListener("click", () => clear(pocketOnly));
  pocketTab.addEventListener("click", () => { pocketOnly = !pocketOnly; change(true); });
  prev.addEventListener("click", () => goPage(page - 1));
  next.addEventListener("click", () => goPage(page + 1));
  jump.addEventListener("change", () => goPage(Number(jump.value)));
  const usage = new Map();
  for (const { stages } of rows) for (const k of new Set(stages.map(st => st.subjects))) usage.set(k, (usage.get(k) || 0) + 1);
  const showCombo = initStanding(get("standing"), data.ceec, { year: data.table_year, usage });
  list.addEventListener("click", event => {
    // 先換成那個組合，再由錨點翻到「科目組合位置」
    const combo = event.target.closest("[data-pl-combo]");
    if (combo) showCombo(combo.dataset.plCombo);
    const link = event.target.closest("[data-pl-only]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    show({ dept: link.dataset.plOnly });
  });
  window.addEventListener("at:scores", debounce(compute, 40));
  window.addEventListener("at:pocket", event => {
    if (pocketOnly && !dept) {
      const i = [...list.querySelectorAll("[data-pocket]")].indexOf(document.activeElement);
      render();
      if (i >= 0) {
        const remaining = list.querySelectorAll("[data-pocket]");
        (remaining[Math.min(i, remaining.length - 1)] || status).focus({ preventScroll: true });
      }
      return;
    }
    document.querySelectorAll("[data-pocket]").forEach(b => b.paint(event.detail));
    renderPocket(event.detail);
  });
  clearButton.addEventListener("click", () => {
    if (cleared.length) {
      if (!restorePocket(cleared)) renderPocket();
      return;
    }
    cleared = getPocket();
    if (!clearPocket()) renderPocket();
  });
  window.addEventListener("popstate", event => {
    // 點同頁錨點（機率怎麼看）也會觸發，那筆紀錄還沒有內容，把目前的條件帶過去就好
    if (!event.state) { save({ q: q.value.trim() }); return; }
    read();
    render();
    requestAnimationFrame(restoreScroll);
  });
  new IntersectionObserver(entries => {
    const entry = entries.at(-1);
    seen = entry.isIntersecting || entry.boundingClientRect.top < 0;
    renderLive();
  }, { rootMargin: "0px 0px -180px 0px" }).observe(top);

  data.planner = initPlanner(data, outcome, notices);
  read();
  layout.classList.remove("is-loading");
  compute();
  if (returning()) restoreScroll();
  // 從校系頁點進來：窄螢幕直接帶到級分和該系結果，不必先捲過說明
  else if (dept && !location.hash && matchMedia("(max-width: 959px)").matches) layout.scrollIntoView();
  keepScroll();
}

/** 落點說明：第一次進來自己打開，看過就記在這台裝置，之後從頁首的按鈕看。讀不到紀錄時不打擾，警示一直都在頁首。 */
function initNote() {
  const dialog = document.getElementById("pl-note"), KEY = "at.placement-note";
  const seen = () => { try { return localStorage.getItem(KEY) !== null; } catch { return true; } };
  dialog.addEventListener("close", () => { try { localStorage.setItem(KEY, "1"); } catch { /* 無法儲存就算了 */ } });
  document.querySelector("[data-pl-note-open]").addEventListener("click", () => dialog.showModal());
  // 看回測結果時先關掉視窗，再捲到下面的說明。點視窗外面也能關。
  for (const button of dialog.querySelectorAll("[data-pl-note-close], [data-pl-note-more]")) button.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
  if (!seen()) dialog.showModal();
}

export async function init() {
  initNote();
  initScoreCard(document.querySelector(".omr-score"));
  const status = document.querySelector("[data-pl-status]");
  async function load() {
    status.textContent = "正在載入落點資料…";
    let data;
    try {
      const [forecast, intro, ceec] = await Promise.all([loadJSON("/static/data/placement.json"), loadIntro(),
        // 累計人數只用來換算名次，載入失敗時機率照常顯示
        loadJSON("/static/data/ceec.json").catch(error => { console.error(error); return null; })]);
      data = { ...forecast, intro, ceec };
    } catch (error) {
      status.replaceChildren("無法載入預測資料，請檢查網路。", h("button", { class: "link-btn", type: "button", onclick: load }, "重新載入"));
      console.error(error);
      return;
    }
    bind(data);
  }
  await load();
}
