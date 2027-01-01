// 本頁才載入匿名留言，校系頁使用按學年度整理的靜態文字。
import { h, icon, loadJSON, normalizeText } from "./core.js";
import { keepScroll, restoreScroll, returning } from "./trail.js";

const SIZE = 12;
const fmt = n => n.toLocaleString("zh-TW");

function letter({ year, school, name, text, code }) {
  const label = [school, name].filter(Boolean).join(" · ");
  const link = label && /^\d{6}(?:-\d+)*$/.test(code);
  const byline = link
    ? h("a", { href: "/d/" + code + "/?year=" + encodeURIComponent(year) },
        h("span", null, label), icon("arrow", "ic ic-sm"))
    : h("span", null, label || "未指定校系");
  return h("article", { class: "letter" },
    h("blockquote", null, text),
    h("footer", null, h("span", { class: "letter-year" }, year + " 學年"), byline));
}

export async function init() {
  const el = key => document.querySelector("[data-advice-" + key + "]");
  const list = el("list"), count = el("count"), query = el("search");
  const year = el("year"), school = el("school"), reset = el("reset");
  const pages = el("pages"), prev = el("prev"), next = el("next"), index = el("index");
  const topics = [...document.querySelectorAll("[data-topic]")];
  const url = new URL(location.href);
  const initial = history.state?.advice || {};
  const selected = url.searchParams.get("year");
  if ([...year.options].some(opt => opt.value === selected)) year.value = selected;
  if ([...school.options].some(opt => opt.value === initial.school)) school.value = initial.school;
  query.value = initial.q ?? query.value;   // 程式載入前就打好的字要留著
  const schoolAliases = new Map([...school.options].map(opt => [opt.value, opt.dataset.short]));
  const deptAliases = Object.entries(JSON.parse(list.dataset.aliases));
  let all, matches, page = initial.page || 1;
  function render(jump = false) {
    const last = Math.ceil(matches.length / SIZE);
    page = Math.max(1, Math.min(page, last));
    const start = (page - 1) * SIZE;
    list.replaceChildren(...matches.slice(start, start + SIZE).map(letter));
    if (!matches.length) list.append(h("p", { class: "empty" }, all.length
      ? "找不到符合的留言，試試其他關鍵字或學年度。" : "目前還沒有可公開的留言。"));
    count.textContent = "共 " + fmt(matches.length) + " 則留言";
    pages.hidden = last < 2;
    prev.disabled = page === 1;
    next.disabled = page === last;
    if (index.options.length !== last) {
      index.replaceChildren(...Array.from({ length: last }, (_, i) =>
        new Option("第 " + fmt(i + 1) + " / " + fmt(last) + " 頁", i + 1)));
    }
    index.value = page;
    if (year.value) url.searchParams.set("year", year.value);
    else url.searchParams.delete("year");
    // 關鍵字只放在本頁歷程，返回時恢復，避免把輸入文字放進網址。
    history.replaceState({ ...history.state, advice: { page, school: school.value, q: query.value } }, "", url);
    if (jump) {
      count.focus({ preventScroll: true });
      count.scrollIntoView({ block: "start" });
    }
  }
  function filter(first = true) {
    if (!all) return;
    if (first) page = 1;
    const terms = query.value.trim().split(/\s+/).map(normalizeText).filter(Boolean);
    matches = all.filter(item => (!year.value || year.value === String(item.year)) &&
      (!school.value || item.school === school.value) && terms.every(t => item.key.includes(t)));
    for (const topic of topics) topic.setAttribute("aria-pressed", String(query.value.trim() === topic.textContent));
    reset.hidden = !year.value && !school.value && !terms.length;
    render();
  }
  async function load() {
    list.replaceChildren(h("p", { class: "empty" }, "正在載入留言…"));
    let data;
    try {
      data = await loadJSON("/static/data/advice.json");
    } catch {
      list.replaceChildren(h("p", { class: "empty" }, "暫時無法載入留言。",
        h("button", { type: "button", class: "link-btn", onclick: load }, "重新載入")));
      return;
    }
    all = data.map(item => {
      const name = item.name || "";
      const short = deptAliases.find(([full]) => name.startsWith(full))?.[1] || name;
      const alias = schoolAliases.get(item.school) || item.school || "";
      const key = normalizeText([item.school, name, alias + short, alias + name, item.text].join("·"));
      return { ...item, key };
    });
    filter(false);
  }
  query.addEventListener("input", () => filter());
  for (const select of [school, year]) select.addEventListener("change", () => filter());
  prev.addEventListener("click", () => { page--; render(true); });
  next.addEventListener("click", () => { page++; render(true); });
  index.addEventListener("change", () => { page = Number(index.value); render(true); });
  reset.addEventListener("click", () => {
    query.value = year.value = school.value = "";
    filter();
    query.focus();
  });
  topics.forEach(button => button.addEventListener("click", () => {
    query.value = query.value.trim() === button.textContent ? "" : button.textContent;
    filter();
  }));
  await load();
  if (returning()) restoreScroll();
  keepScroll();
}
