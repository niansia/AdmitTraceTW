// 一階規則只查當年名單；跨年網址由建站時依 previous 核對。
import { h, icon, loadJSON, normalizeText } from "./core.js";
import { departmentTerms, matchDepartments } from "./department-search.js";
import { getPocket, pocketButton } from "./pocket.js";
import { keepScroll, memo, params, restoreScroll, returning, save } from "./trail.js";

const MISSING = "尚未收錄，請查簡章";
const PAGE = 12;
const subjects = { same: "", added: "去年沒有這個組別", unseen: "去年沒有同名校系",
  regrouped: "今年分組調整，去年資料僅供參考", renamed: "校系改名" };
const fields = [["quota", "招生名額"], ["check", "檢定標準"], ["stages", "倍率篩選"], ["order", "超篩比序"]];
const filters = [
  ["", "全部", () => true],
  ["quota", "名額增減", d => changed(d, "quota")],
  ["check", "檢定變動", d => changed(d, "check")],
  ["stages", "倍率或科目", d => changed(d, "stages")],
  ["order", "超篩變動", d => changed(d, "order")],
  ["overlooked", "易漏看", d => changed(d, "order") && !changed(d, "check") && !changed(d, "stages")],
  ["group", "分組調整", d => d.status === "regrouped"],
  ["new", "去年無同名組別", d => ["added", "unseen"].includes(d.status)],
  ["renamed", "改名", d => d.status === "renamed"],
];
const num = n => n.toLocaleString("zh-TW");
const link = (to, label) => h("a", { href: to }, label, icon("arrow", "ic ic-xs"));
const btn = (label, props) => h("button", { type: "button", ...props }, label);
function labelFor(d) {
  if (d.status === "renamed") return "原" + d.was_name;
  return subjects[d.status] || (d.flags || []).join("、") ||
    (d.previous.length > 1 ? "去年分列" : d.was?.incomplete ? "去年關卡不完整，未比較倍率" :
      !d.was || d.missing.some(k => k !== "stages" || !d.mult) ? MISSING :
      d.mult ? "另有特殊倍率，請查簡章" : "已比對項目相同");
}
const changed = (d, key) => (d.flags || []).some(f => ({
  quota: /^名額/, check: /^檢定/, stages: /倍率/, order: /^超篩/,
})[key].test(f));

function ruleValue(key, value, mult, other) {
  if (key === "stages" && value == null && mult) {
    return h("ul", { class: "cr-mult" }, mult.split(/;\s*/).map(pair => {
      const [test, ratio] = pair.split(":");
      return h("li", null, test, " ", ratio === "依主修" ? "依主修項目而定，請查簡章" : ratio + " 倍");
    }));
  }
  if (value == null) return h("span", { class: "cr-missing" }, MISSING);
  if (key === "quota") return h("span", { class: "cr-quota" }, h("b", null, value), " 名");
  if (key === "check") {
    if (!value) return "未列檢定";
    const parts = value.split(/;\s*/).filter(Boolean);
    return h("ul", { class: "cr-checks" }, parts.map(pair => {
      const [subject, mark] = pair.split(":");
      const differs = other != null && !other.split(/;\s*/).includes(pair);
      return h("li", { class: differs ? "cr-diff" : "" }, h("b", null, subject), " ", mark);
    }));
  }
  if (!value.length) return key === "order" ? "簡章未列超篩比序" : "只看檢定標準，不做倍率篩選";
  return h("ol", { class: "cr-steps" }, value.map((step, i) => {
    if (key === "order") return h("li", { class: other && other[i] !== step ? "cr-diff" : "" }, step);
    const diff = part => other && other[i]?.[part] !== step[part] ? "cr-diff" : "";
    return h("li", null, h("b", { class: diff(0) }, step[0] + " 倍"), " ", h("span", { class: diff(1) }, step[1]));
  }));
}

function compare(d, data) {
  const was = d.previous.length === 1 && ["same", "renamed"].includes(d.status) ? d.was : null;
  const year = (value, code) => h("th", { scope: "col" }, value + " 年", h("small", null, code));
  const table = h("table", { class: "cr-table", "aria-label": "第一階段篩選標準" },
    h("thead", null, h("tr", null, h("th", { scope: "col" }, "項目"), year(data.year, d.code),
      was ? year(data.previous_year, d.history[0]?.code) : null)),
    h("tbody", null, fields.map(([key, label]) => {
      const flags = was && changed(d, key);
      const diff = key === "quota" && flags && d.now.quota != null && was.quota != null ? d.now.quota - was.quota : 0;
      return h("tr", { class: flags ? "cr-changed" : "" },
        h("th", { scope: "row" }, label,
          flags ? h("small", null, diff ? (diff > 0 ? "增 " : "減 ") + Math.abs(diff) + " 名" : "有變動") : null),
        h("td", { "data-cr-now": key }, ruleValue(key, d.now[key], d.mult, flags ? was[key] : null)),
        was ? h("td", { "data-cr-was": key }, key === "stages" && was.incomplete && was[key]?.length === 0 ? null :
          ruleValue(key, was[key], null, flags ? d.now[key] : null),
          key === "stages" && was.incomplete ? h("p", { class: "note" }, "去年關卡不完整，未比較倍率。") : null) : null);
    })));
  const either = [d.now, was].some(s => s?.check?.includes("數A:") && s.check.includes("數B:"));
  const history = d.history.filter(old => old.page);
  const pastLinks = history.map(old => link("/d/" + old.page + "/#criteria",
    history.length === 1 && was ? "歷年門檻與比序" : old.name));
  const name = d.school + d.name;
  const source = d.status === "renamed" && /^https:\/\//i.test(d.source || "") ?
    h("a", { href: d.source, target: "_blank", rel: "noopener noreferrer" }, "下載教育部核定表（ODS）") : null;
  return [
    h("header", { class: "cr-id" }, h("div", null, h("p", null, d.school, h("span", null, d.kind)),
      h("h2", null, d.name)), d.id ? pocketButton(d.id, name) : null),
    source ? h("p", { class: "cr-former" }, "原", d.was_name, source) : null,
    h("p", { class: "cr-summary" + (!d.flags?.length && was ? " cr-muted" : "") },
      d.status === "renamed" ? (d.flags || []).join("、") || "校系改名" : labelFor(d)),
    changed(d, "order") ? h("p", { class: "cr-special" },
      !changed(d, "check") && !changed(d, "stages") && !d.was?.incomplete && !d.mult ?
        "檢定與倍率相同，但超篩比序有變動。" : "超篩比序有變動。", "去年的超篩分界不能直接套用。") : null,
    table,
    h("div", { class: "cr-foot" },
      either ? h("p", { class: "note" }, "數 A、數 B 同列檢定時，任一科達標即可。") : null,
      !was && d.history.length > 1 ? h("p", { class: "note" }, "去年分列 " + d.history.length + " 組，不逐項比較。") : null,
      d.status === "unseen" ? h("p", { class: "note" }, "校系可能更名或調整招生，請查學校公告。") : null,
      d.status === "renamed" && d.id?.startsWith(data.year + "-") ? h("p", { class: "note" }, "本系已更名，落點預測尚未採用舊系名的歷年資料。") : null,
      h("p", { class: "note" }, "超篩比序依單一來源整理，請以正式簡章為準。"),
      h("nav", { class: "cr-actions", "aria-label": d.name + " 延伸查詢" },
        d.id ? h("a", { class: "btn btn-ink", href: "/placement/?dept=" + encodeURIComponent(d.id) },
          "看本系落點分析", icon("arrow", "ic ic-sm")) : h("span", { class: "note" }, "此組目前沒有當年落點預測。"),
        pastLinks.length === 1 ? pastLinks[0] : null,
        link("/submit/?dept=" + d.code, "填寫超篩回報")),
      pastLinks.length > 1 ? h("details", { class: "fold" }, h("summary", null, "查看去年分列的 " + pastLinks.length + " 組"),
        h("div", { class: "cr-history" }, pastLinks)) : null)
  ].filter(Boolean);
}

function searchable(data, row) {
  const terms = departmentTerms(data, row.school, row.name);
  if (row.status === "renamed") {
    const old = departmentTerms(data, row.school, row.was_name);
    terms.names.push(...old.names);
    terms.combined.push(...old.combined);
  }
  return { dept: { ...row, group: row.group || "未分類", terms } };
}

function previousList(root, data) {
  if (!root || !data.gone.length) return;
  const query = root.querySelector("input");
  const list = root.querySelector(".cr-history");
  const past = data.gone.map(row => searchable(data, row));
  function refresh() {
    const found = matchDepartments(past, normalizeText(query.value));
    list.replaceChildren(...found.map(({ dept }) => {
      const text = [dept.code, dept.school, dept.name].join("　");
      return dept.page ? link("/d/" + dept.page + "/#criteria", text) : h("span", null, text);
    }));
    if (!found.length) list.append(h("p", null, "沒有符合的去年系組。"));
    list.scrollTop = 0;
  }
  query.addEventListener("input", refresh);
  root.addEventListener("toggle", () => { if (root.open) refresh(); });
  if (root.open) refresh();
}

function bind(root, data) {
  const get = key => root.querySelector("[data-cr-" + key + "]");
  const search = get("search"), school = get("school"), group = get("group"), pocket = get("pocket");
  const count = get("count"), list = get("list"), pane = get("detail"), pages = get("pages"), clear = get("clear");
  const mobile = matchMedia("(max-width: 820px)");
  const rows = data.rows.map(row => searchable(data, row));
  previousList(get("past"), data);
  const lookup = new Map(rows.map(({ dept }) => [dept.code, dept]));
  const schools = new Map(rows.map(({ dept }) => [dept.code.slice(0, 3), dept.school]));
  for (const [id, name] of schools) school.add(new Option(name, id));
  for (const name of [...new Set(rows.map(({ dept }) => dept.group))].sort()) group.add(new Option(name, name));
  const choices = filters.filter(([, , test]) => data.rows.some(test));
  const buttons = choices.map(([key, label]) => btn([label, h("b")], {
    "data-cr-change": key, onclick: () => { kind = key; resetPage(); },
  }));
  get("filters").append(...buttons);
  let kind = "", onlySaved = false, selected = "", index = 0, unknown = false;
  const back = btn("← 返回校系列表", { class: "link-btn cr-back", "data-cr-back": true, onclick: () => {
    const was = selected;
    selected = "";
    draw();
    list.querySelector('[data-cr-code="' + was + '"]')?.focus();
  } });
  function remember(push) {
    save({ q: search.value, cr: kind, crGroup: group.value, crPage: index, crPocket: onlySaved },
      { dept: selected, school: school.value }, { push });
  }
  function open(code) {
    selected = code;
    unknown = false;
    remember(mobile.matches);
    paint(lookup.get(code));
    if (mobile.matches) { pane.focus(); window.scrollTo(0, 0); }
    else if (pane.getBoundingClientRect().bottom < 100) pane.scrollIntoView({ block: "start" });
  }
  function paint(d) {
    root.classList.toggle("cr-open", !!selected);
    pane.hidden = !d || (mobile.matches && !selected);
    if (d) pane.replaceChildren(back, ...compare(d, data));
    else pane.replaceChildren();
    for (const button of list.querySelectorAll("button")) button.setAttribute("aria-current", String(!pane.hidden && button.dataset.crCode === d?.code));
  }
  function resetPage() { selected = ""; index = 0; unknown = false; draw(); }
  function clearFilters() {
    search.value = school.value = group.value = kind = "";
    onlySaved = false;
    resetPage();
    search.focus();
  }
  function draw() {
    const saved = new Set(getPocket());
    const matches = matchDepartments(rows, normalizeText(search.value)).map(x => x.dept).filter(d =>
      (!school.value || d.code.startsWith(school.value)) && (!group.value || d.group === group.value) &&
      (!onlySaved || saved.has(d.id)));
    buttons.forEach((b, i) => {
      const [key,, test] = choices[i];
      b.setAttribute("aria-pressed", String(kind === key));
      b.lastElementChild.textContent = num(matches.filter(test).length);
    });
    const scoped = matches.filter(choices.find(([key]) => key === kind)[2]);
    get("explain").hidden = kind !== "overlooked";
    const i = scoped.findIndex(d => d.code === selected);
    if (i >= 0) index = Math.floor(i / PAGE);
    else selected = "";
    const n = Math.ceil(scoped.length / PAGE);
    index = Math.max(0, Math.min(n - 1, index));
    const shown = scoped.slice(index * PAGE, (index + 1) * PAGE);
    pocket.setAttribute("aria-pressed", String(onlySaved));
    pocket.querySelector("b").textContent = data.rows.filter(d => saved.has(d.id)).length;
    clear.hidden = !(search.value || school.value || group.value || onlySaved || kind || unknown);
    count.textContent = unknown ? "找不到此代碼，請重新查詢。" : num(scoped.length) + " 個系組";
    list.replaceChildren(...shown.map(d => btn([
      h("span", { class: "cr-school" }, d.school, h("small", null, d.code)),
      h("b", null, d.name), h("span", { class: "cr-reason" + (!d.flags?.length && d.status === "same" ? " cr-muted" : "") }, labelFor(d)),
    ], { "data-cr-code": d.code, "aria-controls": "cr-detail", onclick: () => open(d.code) })));
    if (!shown.length) list.append(h("p", { class: "cr-empty" }, onlySaved ? "口袋名單中沒有符合條件的系組。" : "找不到符合條件的系組，請換個關鍵字或清除篩選。"));
    paint(unknown ? null : lookup.get(selected) || shown[0]);
    const turn = to => {
      selected = ""; index = to; unknown = false; draw();
      list.querySelector("button")?.focus();
      count.scrollIntoView({ block: "start" });
    };
    pages.hidden = n <= 1;
    if (n > 1) {
      const choose = h("select", { "aria-label": "選擇頁碼", onchange: e => turn(Number(e.target.value)) });
      for (let j = 0; j < n; j++) choose.add(new Option((j + 1) + " / " + n, j, false, j === index));
      pages.replaceChildren(btn("上一頁", { class: "btn btn-ghost", disabled: !index, onclick: () => turn(index - 1) }),
        h("label", { class: "select-field" }, choose), btn("下一頁", { class: "btn btn-ghost", disabled: index + 1 >= n, onclick: () => turn(index + 1) }));
    }
    remember(false);
  }
  function restore(initialQuery = "") {
    const state = memo(), url = params();
    const code = url.get("dept");
    unknown = !!code && !lookup.has(code);
    selected = lookup.has(code) ? code : "";
    search.value = initialQuery || (typeof state.q === "string" ? state.q : "");
    if (initialQuery && initialQuery !== state.q) selected = "";
    kind = choices.some(([key]) => key === state.cr) ? state.cr : "";
    school.value = schools.has(url.get("school")) && (!selected || selected.startsWith(url.get("school"))) ? url.get("school") : "";
    group.value = state.crGroup || "";
    onlySaved = state.crPocket === true;
    index = Number.isSafeInteger(state.crPage) ? state.crPage : 0;
    draw();
  }
  pane.id = "cr-detail";
  search.addEventListener("input", resetPage);
  search.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.isComposing) list.querySelector("button")?.click();
  });
  school.addEventListener("change", resetPage);
  group.addEventListener("change", resetPage);
  clear.addEventListener("click", clearFilters);
  pocket.addEventListener("click", () => { onlySaved = !onlySaved; resetPage(); });
  function repaint() {
    const button = pane.querySelector("[data-pocket]");
    const focused = document.activeElement === button;
    if (onlySaved) {
      draw();
      if (focused) (pane.querySelector("[data-pocket]") || pocket).focus();
    } else {
      const saved = getPocket();
      button?.paint(saved);
      pocket.querySelector("b").textContent = saved.filter(id => data.rows.some(d => d.id === id)).length;
    }
  }
  window.addEventListener("at:pocket", repaint);
  window.addEventListener("storage", repaint);
  window.addEventListener("pageshow", e => { if (e.persisted) repaint(); });
  window.addEventListener("popstate", () => { restore(); restoreScroll(); });
  mobile.addEventListener("change", draw);
  // 分則下載完成前就能打字。第一次繪製要接住輸入，之後上一頁才復原瀏覽紀錄。
  restore(search.value);
  keepScroll();
  if (returning()) restoreScroll();
}

export async function init() {
  const root = document.querySelector("[data-cr]");
  const data = await loadJSON("/static/data/criteria.json");
  bind(root, data);
}
