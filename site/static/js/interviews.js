// 索引只含題本名稱與統計。進到單一題本後，直接使用頁面上的題目，不再發出請求。
import { normalizeText } from "./core.js";
import { save, params, memo, recall, keepScroll, restoreScroll, returning } from "./trail.js";

const $ = s => document.querySelector(s);
const all = s => [...document.querySelectorAll(s)];
const size = 12;
const count = n => n.toLocaleString("zh-TW");
const practice = b => b.scope === "mock" || b.scope === "common";

function entry(b, kind) {
  const link = document.createElement("a");
  // 只連到本站的題本頁
  link.href = "/interviews/" + encodeURIComponent(b.url.split("/")[2]) + "/" + (kind && Object.keys(b.counts).length > 1 ? "?kind=" + encodeURIComponent(kind) : "");
  const school = document.createElement("span");
  school.textContent = b.scope === "mock" ? "自編模擬題" : b.s;
  const dept = document.createElement("strong");
  dept.textContent = b.d;
  const note = document.createElement("small");
  note.textContent = [b.g && b.g + "學群", b.scope === "mock" ? "" : b.tag].filter(Boolean).join(" · ");
  const amount = document.createElement("b");
  amount.textContent = (b.counts[kind] || b.n) + " 題";
  link.append(school, dept, note, amount);
  return link;
}

function directory(source) {
  const rows = JSON.parse(source.textContent);
  for (const b of rows) {
    const short = b.abbr || b.s.replace(/^國立/, "").replace(/大學$/, "");
    const current = b.related;
    const names = current ? current.names.flatMap(n => [n, current.school + n, current.short + n, current.short + n.replace(/學系$/, "系")]) : [];
    b.search = normalizeText([b.s, b.d, b.short, b.g, short + b.d, b.s + b.d, short, ...names, ...b.aliases.map(a => short + a),
      ...b.aliases.map(a => b.s + a), ...b.aliases.map(a => short + a + "系"),
      b.d.replace(/學系$/, "系"), b.scope === "mock" ? "模擬題" : b.tag].join("|"));
  }
  const search = $("[data-find]"), group = $("[data-group]"), school = $("[data-school]");
  const kind = $("[data-kind]"), order = $("[data-order]"), list = $("[data-list]");
  const bar = $(".list-bar"), tabs = all("[data-set]"), lead = $("[data-lead]");
  const schoolLead = lead.textContent;
  let isPractice, page;
  function changeSet(value) {
    isPractice = value === "practice";
    lead.textContent = isPractice ? "跨校練習依主題整理，模擬題由本站自編。" : schoolLead;
    for (const button of tabs) button.setAttribute("aria-pressed", String((button.dataset.set === "practice") === isPractice));
    school.hidden = isPractice;
    school.value = "";
    const kinds = isPractice ? ["跨校練習", "模擬題"] : ["面試", "筆試", "術科", "參考題"];
    kind.replaceChildren(new Option("全部題型", ""), ...kinds.map(k => new Option(k, k)));
    search.placeholder = isPractice ? "搜尋學群或科系，如「工程」" : "試試「台大國企」或「物治」";
    order.hidden = isPractice;
    order.value = "";
  }
  function draw() {
    const terms = search.value.trim().split(/\s+/).map(normalizeText);
    const found = rows.filter(b => practice(b) === isPractice &&
      (!group.value || b.g === group.value || b.related?.groups.includes(group.value)) &&
      (!school.value || b.s === school.value || b.related?.school === school.value) &&
      (!kind.value || b.counts[kind.value]) && terms.every(t => b.search.includes(t)));
    if (kind.value) found.sort((a, b) => b.counts[kind.value] - a.counts[kind.value]);
    if (order.value === "recent") found.sort((a, b) => b.year - a.year);
    if (order.value === "school") found.sort((a, b) => a.s.localeCompare(b.s, "zh-TW") || b.n - a.n);
    const pages = Math.ceil(found.length / size);
    page = Math.min(pages || 1, Math.max(1, page));
    const offset = (page - 1) * size;
    list.replaceChildren(...found.slice(offset, offset + size).map(b => entry(b, kind.value)));
    list.hidden = !found.length;
    $("[data-empty]").hidden = !!found.length;
    $("[data-total]").textContent = count(found.length) + " 份題本" + (pages > 1 ? " · 第 " + page + " 頁" : "");
    $(".iv-pager").hidden = pages < 2;
    $("[data-page-no]").textContent = page + " / " + pages;
    $("[data-prev]").disabled = page <= 1;
    $("[data-next]").disabled = page >= pages;
  }
  function update(push = false, next = 1) {
    page = next;
    draw();
    save({ q: search.value }, { set: isPractice ? "practice" : "", group: group.value,
      school: school.value, kind: kind.value, order: order.value, page: page > 1 ? page : "" }, { push });
  }
  function read() {
    const p = params();
    changeSet(p.get("set"));
    search.value = memo().q || "";
    for (const [key, field] of Object.entries({ group, school, kind, order })) {
      if (!field.hidden) field.value = p.get(key) || "";
      if (field.selectedIndex < 0) field.selectedIndex = 0;
    }
    page = Number.parseInt(p.get("page"), 10) || 1;
    draw();
    if (returning() || memo().y) restoreScroll();
  }
  search.addEventListener("input", () => update());
  for (const field of [group, school, kind, order]) field.addEventListener("change", () => update());
  tabs.forEach(btn => btn.addEventListener("click", () => {
    if (btn.getAttribute("aria-pressed") === "true") return;
    changeSet(btn.dataset.set);
    search.value = "";
    update(true);
  }));
  $("[data-clear]").addEventListener("click", () => {
    for (const field of [group, school, kind, order, search]) field.value = "";
    update();
    search.focus();
  });
  function turn(step) {
    update(true, page + step);
    bar.scrollIntoView({ block: "start" });
    list.firstElementChild?.focus({ preventScroll: true });
  }
  $("[data-prev]").onclick = () => turn(-1);
  $("[data-next]").onclick = () => turn(1);
  recall(search);
  read();
  keepScroll();
  addEventListener("popstate", read);
}

function book() {
  const blocks = all("[data-block]"), items = [];
  const kind = $("select[data-kind]"), year = $("select[data-year]");
  const next = $("[data-next]"), prev = $("[data-prev]"), mix = $("[data-shuffle]");
  const card = $(".iv-card");
  let current = 0;
  function show(i) {
    current = i;
    const { label, li } = items[i];
    $("[data-label]").textContent = label;
    $("[data-position]").textContent = (i + 1) + " / " + items.length;
    $("[data-question]").textContent = li.textContent;
    $("progress").value = i + 1;
    prev.disabled = i === 0;
    next.disabled = i + 1 === items.length;
    save({ question: i, kind: kind?.value, year: year?.value });
  }
  function choose(changed) {
    // 同時有筆試與口試時，僅列出所選題型有的年度。
    if (year && kind) {
      for (const option of year.options) {
        option.disabled = !!(option.value && kind.value && !blocks.some(
          b => b.dataset.kind === kind.value && b.dataset.year === option.value));
      }
      if (year.selectedOptions[0]?.disabled) year.value = "";
    }
    items.length = 0;
    for (const block of blocks) {
      const data = block.dataset;
      block.hidden = !!((kind?.value && data.kind !== kind.value) || (year?.value && data.year !== year.value));
      block.open = false;
      if (block.hidden) continue;
      const label = data.labelText;
      for (const li of block.querySelectorAll("li")) items.push({ label, li });
    }
    $("progress").max = items.length;
    $(".iv-turn").hidden = mix.hidden = items.length < 2;
    $(".iv-tools").hidden = !kind && !year && mix.hidden;
    $(".iv-outline").hidden = items.length === 1;
    $("[data-count]").textContent = "共 " + items.length + " 題";
    show(changed ? 0 : Math.min(items.length - 1, memo().question || 0));
  }
  for (const field of [kind, year]) {
    if (!field) continue;
    field.value = field === kind ? (memo().kind ?? params().get("kind") ?? "") : (memo().year || "");
    if (field.selectedIndex < 0) field.selectedIndex = 0;
    field.onchange = () => choose(true);
  }
  prev.onclick = () => show(current - 1);
  next.onclick = () => show(current + 1);
  mix.onclick = () => show((current + 1 + Math.floor(Math.random() * (items.length - 1))) % items.length);
  for (const li of all("[data-block] li")) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = li.textContent;
    li.replaceChildren(button);
    button.onclick = () => {
      show(items.findIndex(item => item.li === li));
      card.tabIndex = -1;
      card.focus({ preventScroll: true });
      card.scrollIntoView({ block: "nearest" });
    };
  }
  choose(false);
  card.hidden = false;
}

export function init() {
  const source = $("#iv-index");
  if (source) directory(source);
  else book();
}
