// 六志願和落點共用同一批計算結果。只儲存書籤順序，匯出也在瀏覽器完成。
import { h, icon, store, normalizeText, loadJSON, hasScores } from "./core.js";
import { departmentTerms, matchDepartments } from "./department-search.js";
import { getPocket, togglePocket, planKey } from "./pocket.js";
import { LIMIT, selectIds, summarize, warnings, dayList, events, csv, calendar } from "./plan-logic.js";

const el = (cls, ...content) => h("div", { class: "pn-" + cls }, ...content);
const small = text => h("small", null, text);
const note = text => h("p", { class: "pn-note" }, text);
const money = fee => fee == null ? "待核對" : fee === 0 ? "免甄試費" : fee.toLocaleString("zh-TW") + " 元";
const datesText = dates => dates?.length === 0 ? "分則未列甄試日" : dayList(dates);
const day = date => date ? dayList([date]) : "待核對";
const title = d => d.school + " " + d.name;
const external = (label, href) => h("a", { href, target: "_blank", rel: "noopener noreferrer" }, label);
const button = (text, fn, attrs) => h("button", { type: "button", onclick: fn, ...attrs }, text);
const link = d => h("a", { href: "/placement/?dept=" + encodeURIComponent(d.id) }, d.displayName || d.name);
const slot = i => h("span", { class: "pn-slot" }, i + 1);
const fact = (label, value) => h("div", null, small(label), h("strong", null, value));
const school = d => el("name", small(d.school), d.only ? h("b", null, d.name) : link(d));

function download(content, file, type) {
  const url = URL.createObjectURL(new Blob([content], { type: type + ";charset=utf-8" }));
  const a = h("a", { href: url, download: file });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function compare(items, year) {
  const fields = [
    ["一階預估", x => el("value", x.prediction, x.chip)],
    ["學群", x => x.dept.group || "—"],
    ["招生名額", x => x.dept.only ? "—" : x.dept.quota + " 名" + (x.dept.setting_year ? "（沿用 " + x.dept.setting_year + " 年）" : "")],
    ["檢定", x => x.dept.check?.replaceAll(";", "、") || "未列"],
    ["倍率篩選", x => x.dept.only ? "—" : x.dept.stages.map(s => h("p", null, s.subjects + " × " + s.mult, small("預估 " + s.mid + " 級分" + (s.years <= 1 ? " · 資料少" : ""))))],
    ["繳件截止", x => day(x.deadline)],
    ["甄試日期", x => datesText(x.dates)],
    ["甄試費", x => money(x.fee)],
    ["二階放榜", x => day(x.result)],
    ["提醒", x => x.notes.join("、") || "—"],
  ];
  const scroller = h("div", { class: "pn-scroll", role: "region", tabindex: "0", "aria-label": "校系橫向比較，可左右捲動" },
    h("table", null,
      h("thead", null, h("tr", null, h("th", { scope: "col" }, year + " 年度"),
        items.map(({ dept }, i) => h("th", { scope: "col" }, slot(i), school(dept))))),
      h("tbody", null, fields.map(([label, value]) => h("tr", null, h("th", { scope: "row" }, label),
        items.map(item => h("td", null, value(item))))))));
  const move = dir => scroller.scrollBy({ left: dir * scroller.querySelector("td").offsetWidth });
  return el("compare", el("row", note(items.length < 2 ? "再選一個系組就能並排比較。" : "左右滑動比較，點系名看完整落點。"),
    items.length > 1 ? el("actions", button("←", () => move(-1), { "aria-label": "向左看" }),
      button("→", () => move(1), { "aria-label": "向右看" })) : null), scroller,
    note("倍率依關卡順序列出，級分為預測中位數。數 A、數 B 同列檢定時，擇一達標即可。"));
}

function agenda(items) {
  const all = events(items);
  const list = el("agenda");
  let last;
  for (const { day: date, kind, dept, i } of all) {
    if (last !== date) {
      const week = "日一二三四五六"[new Date(date).getUTCDay()];
      list.append(h("h4", null, h("time", { datetime: date }, day(date) + "（" + week + "）")));
      last = date;
    }
    list.append(el("event", slot(i), school(dept), h("b", null, kind)));
  }
  if (!all.length) list.append(note("目前沒有已核對的日程。"));
  for (const [label, missing] of [["繳件截止待核對", x => !x.deadline], ["分則未列甄試日", x => x.dates?.length === 0],
    ["甄試日待核對", x => !x.dates], ["二階放榜日待核對", x => !x.result]]) {
    const numbers = items.flatMap((x, i) => missing(x) ? [i + 1] : []);
    if (numbers.length) list.append(note("第 " + numbers.join("、") + " 項" + label + "。"));
  }
  return list;
}

export function initPlanner(data, outcome, notices) {
  const root = document.querySelector("[data-plan]");
  const { year, table_year: scale } = data;
  const key = planKey(year);
  const status = h("p", { class: "pn-message", role: "status" });
  const summary = el("summary"), issues = el("issues"), body = el("body"), picker = el("picker");
  const panel = el("panel"), results = el("results"), head = el("head"), tabs = el("tabs");
  const query = h("input", { type: "search", "aria-label": "搜尋志願候選", placeholder: "搜尋校名、科系或代碼", maxlength: 100 });
  const search = h("label", { class: "filter-field" }, icon("search", "ic ic-sm"), query);
  const pool = h("select", { "aria-label": "候選來源" }, h("option", { value: "pocket" }, "口袋名單"),
    h("option", { value: "all" }, "全部分則"));
  const footer = el("foot");
  let rows = new Map(), candidates = [], selected = [], mode = "order", schedule, failed = false;
  let size = 12, loading = false;
  const reload = () => selectIds(store.get(key, []), getPocket(), rows);
  function write(ids) {
    if (ids.length) store.set(key, ids);
    else store.remove(key);
    if (JSON.stringify(reload()) !== JSON.stringify(ids)) {
      status.textContent = "無法儲存志願，請確認瀏覽器允許本站儲存資料。";
      return false;
    }
    selected = ids;
    return true;
  }
  function facts(dept) {
    const code = dept.only ? dept.code : schedule?.matches[dept.uid];
    return code ? { code, ...schedule.departments[code] } : {};
  }
  function sources({ code, refs, uni, verified }) {
    if (!refs) return null;
    const [a, b, c] = refs.map(i => schedule.sources[i]);
    const names = { dates: "甄試日期", fee: "費用", deadline: "繳件截止", result: "榜示" };
    return el("sources", code, c ? external("校方公告", c) : null, uni ? external("University TW", "https://university-tw.ldkrsi.men/caac/" + code.slice(0, 3) + "/" + code) : null,
      external("南科實中", a), external("御藍教育", b + "#c" + code),
      verified ? small("校方加核 " + verified.map(f => names[f]).join("、")) : null);
  }
  function details(x) {
    if (!x.code) return note(failed ? "暫時無法載入二階資料。" : schedule ? "尚未配對今年分則，請先確認招生資訊。" : "正在載入二階資料…");
    return el("detail", el("facts", fact("繳件截止", day(x.deadline)), fact("甄試日期", datesText(x.dates)),
      fact("甄試費", money(x.fee)), fact("二階放榜", day(x.result))), sources(x));
  }
  function item({ dept, ev }) {
    if (dept.only) return { ...facts(dept), dept, notes: ["僅排二階，不列入口袋名單"], prediction: "無一階預測" };
    const result = outcome(ev, data), blank = !hasScores(), f = facts(dept);
    const notes = notices(dept).map(([text]) => text);
    if (!f.code) notes.push("當年分則待核對");
    if (f.code && dept.setting_year && dept.name !== f.name) notes.push(year + " 年分則列為" + f.name);
    if (f.dates?.length === 0) notes.push("分則未列甄試日");
    return { ...f, dept, notes, chip: blank || ev.status !== "ok" ? null : result.chip,
      prediction: blank ? "劃卡後計算" : result.odds || (ev.status === "failed" ? "檢定未過" : result.text) };
  }
  function add(dept) {
    const { id } = dept;
    if (selected.includes(id) || selected.length >= LIMIT) return;
    const fromPicker = !root.closest(".folio-page").hasAttribute("hidden");
    const before = picker.getBoundingClientRect().top;
    if (!dept.only && !getPocket().includes(id)) togglePocket(id);
    if (!dept.only && !getPocket().includes(id)) return;
    if (write([...selected, id])) {
      mode = "order";
      status.textContent = "已將" + dept.name + "排入第 " + selected.length + " 項。";
      render();
      if (fromPicker && selected.length < LIMIT) {
        window.scrollBy({ top: picker.getBoundingClientRect().top - before, behavior: "instant" });
        (results.querySelector("button:enabled") || query).focus({ preventScroll: true });
      } else if (fromPicker) root.scrollIntoView({ block: "start" });
    }
  }
  function action(dept, inline = false) {
    const index = selected.indexOf(dept.id), code = facts(dept).code;
    const duplicate = code && selected.some(id => facts(rows.get(id).dept).code === code);
    if (index >= 0 || (inline && (selected.length === LIMIT || duplicate))) {
      return h("a", { href: "#plan", class: "link-btn" }, index >= 0 ? "已排第 " + (index + 1) + " 項 · 查看" : "調整六志願", icon("arrow", "ic ic-xs"));
    }
    const disabled = !!duplicate || selected.length >= LIMIT || !schedule;
    const label = duplicate ? "同碼已選" : !schedule ? "待載入" : disabled ? "已滿六項" : inline ? "加入六志願" : "＋ 加入";
    return button(label, () => add(dept), { class: "btn btn-ghost", disabled, "data-plan-add": dept.id,
      "aria-label": label + " " + title(dept) });
  }
  function fillEntry(box, dept) {
    box.replaceChildren(el("row", h("h4", null, year + " 年二階甄試"), action(dept, true)), details(facts(dept)),
      note("加入志願會一併收藏。多日請核對個人場次，截止時間依校方公告。"));
  }
  function edit(i, delta) {
    if (!schedule) return;
    const ids = [...selected], [id] = ids.splice(i, 1);
    if (delta) ids.splice(i + delta, 0, id);
    if (!write(ids)) return;
    status.textContent = delta ? "已移到第 " + (i + delta + 1) + " 項。" :
      rows.get(id).dept.only ? "已從六志願移出。" : "已從六志願移出，仍保留在口袋名單。";
    render();
    const target = body.querySelectorAll(".pn-choice")[Math.min(i + delta, ids.length - 1)];
    (target?.querySelector('[data-step="' + delta + '"]:enabled') || target?.querySelector("a") || query).focus({ preventScroll: true });
  }
  function choice(x, i) {
    const controls = el("actions", ...[[-1, "上移", "↑"], [1, "下移", "↓"], [0, "移出", "移出"]].map(([d, label, mark]) =>
      button(mark, () => edit(i, d), { "data-step": d, title: label, "aria-label": label + "第 " + (i + 1) + " 項 " + x.dept.name,
        disabled: !schedule || i + d < 0 || i + d >= selected.length })));
    return el("choice", el("row", slot(i), school(x.dept), controls),
      el("odds", "一階", h("strong", null, x.prediction), x.chip, x.notes.map(s => small(s))),
      details(x));
  }
  function pick() {
    const all = pool.value === "all";
    const available = all ? candidates : getPocket().map(id => rows.get(id)).filter(Boolean);
    const filtered = matchDepartments(available.filter(r => !selected.includes(r.dept.id)), normalizeText(query.value), r => r.code || facts(r.dept).code || r.dept.code);
    results.replaceChildren();
    if (!filtered.length) {
      results.append(note(query.value ? "查無符合的系組。" : all ? "正在整理分則。" : "口袋名單沒有其他候選，可切換到「全部分則」尋找。"));
      return;
    }
    for (const { dept, code, ev } of filtered.slice(0, size)) {
      const f = code ? { code, ...schedule.departments[code] } : facts(dept);
      const odds = ev && hasScores() ? item(rows.get(dept.id)).prediction + " · " : "";
      results.append(el("candidate", el("row", school(dept), action(dept)),
        small(odds + (f.code ? f.code + " · " + datesText(f.dates) + " · " + money(f.fee) : "二階資料待核對")),
        dept.only ? h("details", null, h("summary", null, "僅二階分則 · 查看來源"), details(f)) : null));
    }
    if (filtered.length > size) results.append(button("再顯示 " + Math.min(12, filtered.length - size) + " 項", () => { size += 12; pick(); }, { class: "link-btn" }));
  }
  function refreshCandidates() {
    candidates = [];
    if (!schedule) return;
    const byCode = new Map();
    for (const row of rows.values()) {
      const code = schedule.matches[row.dept.uid];
      if (code) {
        if (!byCode.has(code)) byCode.set(code, []);
        byCode.get(code).push(row);
      }
    }
    for (const [code, { school, name }] of Object.entries(schedule.departments).sort(([a], [b]) => a.localeCompare(b))) {
      if (byCode.has(code)) {
        for (const row of byCode.get(code)) {
          const { dept } = row;
          if (dept.setting_year && dept.name !== name) {
            const terms = departmentTerms(data, school, name);
            for (const k of ["names", "combined"]) terms[k].push(...dept.terms[k]);
            const displayName = dept.name.startsWith("資訊科學系") ? name : dept.name;
            candidates.push({ ...row, dept: { ...dept, terms, displayName } });
          } else candidates.push(row);
        }
      } else {
        const id = year + "-stage-" + code;
        const row = { code, dept: { id, uid: code, school, name, code, only: true, terms: departmentTerms(data, school, name) } };
        candidates.push(row);
        rows.set(id, row);
      }
    }
  }
  function render() {
    const items = selected.map(id => item(rows.get(id)));
    const n = items.length, { total, priced, dated, clashes } = summarize(items);
    const flags = warnings(items, schedule);
    const missing = items.filter(x => !x.dates).length;
    summary.replaceChildren(el("row", h("h2", null, "我的六志願"), small(year + " 學年度")),
      el("metrics", el("slots", small("已選 " + n + " / " + LIMIT),
        el("marks", Array.from({ length: LIMIT }, (_, i) => h("span", { class: i < n ? "filled" : null }, i + 1)))),
      fact(n && priced < n ? "甄試費小計" : "二階甄試費", priced ? money(total) : "—"),
      fact("日期重疊", dated > 1 ? clashes.length + " 組" : "—")),
      n ? note((priced < n ? "尚有 " + (n - priced) + " 項費用未計入。" : "按全數通過一階估算，未扣減免。") +
        (dated < n ? "有 " + (n - dated) + " 項未列日期或待核對，未比對撞期。" : "僅比對甄試日期，時間依校方通知。")) :
        note("從口袋名單挑選或直接搜尋校系，不用先填級分。"));
    issues.replaceChildren();
    if (failed) issues.append(el("alert", "二階資料暫時無法讀取，僅有分則的志願暫不顯示。費用、撞期與限填規則尚未檢查。", button("重試", load, { class: "link-btn" })));
    if (flags.length) issues.append(el("alert", h("b", null, "填報前請確認"), flags.map(t => h("p", null, t))));
    if (clashes.length) {
      const lines = clashes.map(({ i, j, common, possible }) => h("p", null, h("b", null, dayList(common)),
        " · 第 " + (i + 1) + "、" + (j + 1) + " 項" + (possible ? "可能撞期" : "同日甄試")));
      issues.append(el("alert", h("b", null, "甄試日期重疊，請確認場次"), lines.slice(0, 3),
        lines.length > 3 ? h("details", null, h("summary", null, "另有 " + (lines.length - 3) + " 組重疊"), lines.slice(3)) : null));
    }
    tabs.hidden = !n;
    shortcuts.hidden = !n;
    for (const b of tabs.children) b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
    body.replaceChildren();
    if (n) {
      if (mode === "compare") body.append(compare(items, year));
      else if (mode === "dates") body.append(agenda(items));
      else body.append(...items.map(choice));
    }
    picker.hidden = mode !== "order" && n > 0;
    if (!picker.hidden) pick();
    footer.replaceChildren();
    if (n) {
      const prefix = "AdmitTraceTW-" + year;
      const exported = items.map((item, i) => {
        const overlaps = clashes.filter(c => c.i === i || c.j === i).map(c =>
          dayList(c.common) + " 與第 " + ((c.i === i ? c.j : c.i) + 1) + " 項" + (c.possible ? "可能撞期" : "同日甄試"));
        return { ...item, notes: [...item.notes, ...overlaps] };
      });
      footer.append(el("downloads",
        button("匯出志願表 CSV", () => download(csv(exported, year, flags), prefix + "-志願.csv", "text/csv"), { class: "btn btn-ink", disabled: !schedule }),
        button("匯出行事曆 ICS", () => download(calendar(items, year), prefix + "-日程.ics", "text/calendar"),
          { class: "btn btn-ghost", disabled: !events(items).length })),
        note("志願表含一階預估，請妥善保管。行事曆僅含已核對的全天提醒，多日會逐日列出候選日。" +
          (missing ? "尚有未核對的日程。" : "")));
    }
    footer.append(note("順序只供個人規劃，非正式登記。資料只存這台裝置。以 " + scale + " 年級分推估一階達標機率，不含二階。"),
      h("p", { class: "pn-note" }, "多日可能分梯或分項。甄試、繳件時間、費用減免與報名資格以各校公告為準。分則未列日期仍請查通知。",
        schedule ? external(" 查閱限填規定", schedule.rulesUrl) : null));
    for (const box of document.querySelectorAll("[data-plan-entry]")) fillEntry(box, rows.get(box.dataset.planEntry).dept);
  }
  function sync() {
    selected = reload();
    if (schedule) {
      const seen = new Set();
      selected = selected.filter(id => {
        const c = facts(rows.get(id).dept).code;
        if (!c) return true;
        if (seen.has(c)) return false;
        seen.add(c);
        return true;
      });
    }
    render();
  }
  async function load() {
    if (loading || schedule) return;
    loading = true;
    try {
      const fresh = await loadJSON("/static/data/second-stage.json");
      if (fresh.year !== year || !fresh.matches || !fresh.departments) throw new Error("二階年度不符");
      schedule = fresh;
      failed = false;
    } catch { failed = true; }
    loading = false;
    pool.lastElementChild.disabled = !schedule;
    refreshCandidates();
    if (schedule && !getPocket().some(id => rows.has(id)) && !query.value) pool.value = "all";
    sync();
  }
  for (const [k, label] of [["order", "排志願"], ["compare", "橫向比較"], ["dates", "二階日程"]]) {
    tabs.append(button(label, () => { mode = k; render(); }, { "data-mode": k }));
  }
  head.append(h("h3", null, "挑選校系"), pool);
  picker.append(head, search, results, note("加入志願會同步收藏。僅有二階分則的系組只存入六志願。"));
  for (const x of [query, pool]) x.addEventListener("input", () => { size = 12; pick(); });
  const shortcuts = el("shortcuts",
    button("回到志願 ↑", () => root.scrollIntoView(), { class: "link-btn" }),
    button("前往匯出 ↓", () => footer.scrollIntoView({ block: "center" }), { class: "link-btn" }));
  picker.append(shortcuts);
  panel.append(summary, issues, tabs, body);
  root.replaceChildren(panel, status, picker, footer);
  window.addEventListener("at:pocket", sync);
  window.addEventListener("at:plan", sync);
  window.addEventListener("storage", e => { if (e.key === key || !e.key) sync(); });
  pool.lastElementChild.disabled = true;
  const page = root.closest(".folio-page");
  const onOpen = () => { if (!page.hasAttribute("hidden")) load(); };
  new MutationObserver(onOpen).observe(page, { attributes: true, attributeFilter: ["hidden"] });
  onOpen();
  return {
    update(evaluated) {
      if (!rows.size) rows = new Map(evaluated.map(row => [row.dept.id, row]));
      else for (const { dept, ev } of evaluated) rows.get(dept.id).ev = ev;
      sync();
    },
    entry(dept) {
      load();
      const box = h("section", { class: "pn-entry", "data-plan-entry": dept.id });
      fillEntry(box, dept);
      return box;
    },
  };
}
