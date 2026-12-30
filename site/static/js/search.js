// 校系名稱可用簡稱，校系代碼按年比對，同碼不同系各列一筆。
import { h, loadJSON, normalizeText, matchPlaces, getRecent, clearRecent, STAGE_SHORT, LABELS } from "./core.js";

let indexPromise;
function loadIndex() {
  indexPromise ||= loadJSON("/static/data/search.json").then(data => {
    const depts = data.depts.map(r => {
      const [slug, si, name, , year, value, combo, stage, label, n, short, code, codes, tags] = r;
      const school = data.schools[si];
      return {
        slug, code: codes?.[year] || code || slug, codes, school, name, year, value, combo, stage, label, n, tags,
        full: normalizeText(school + name), shortN: normalizeText(short), schoolLen: normalizeText(school).length,
      };
    });
    return { depts, places: data.places || [] };
  }).catch(error => { indexPromise = null; throw error; });
  return indexPromise;
}

function fuzzy(q, t) {
  let ti = 0, score = 0;
  const pos = [];
  for (const ch of q) {
    const i = t.indexOf(ch, ti);
    if (i < 0) return null;
    score += i === ti ? 3 : 1 - Math.min(i - ti, 8) * 0.2;
    pos.push(i);
    ti = i + 1;
  }
  return { score: score - t.length * 0.02, pos };
}

function rank(entries, query) {
  const q = normalizeText(query);
  if (!q) {
    const recent = getRecent().map(slug => entries.find(e => e.slug === slug)).filter(Boolean);
    return (recent.length ? recent : entries.slice(0, 6)).map(e => ({ e, pos: [] }));
  }
  const out = [];
  if (/^\d+$/.test(q)) {
    for (const e of entries) {
      const hits = Object.entries(e.codes || {}).reverse().filter(([, code]) => code.startsWith(q));
      if (hits.length || e.code.startsWith(q)) {
        const [year, code] = hits[0] || [e.year, e.code];
        const years = hits.filter(([, c]) => c === code).map(([y]) => y).reverse();
        out.push({ e, pos: [], score: (+year || 0) + Math.log1p(e.n) * 0.1, year, code, years });
      }
    }
  } else {
    for (const e of entries) {
      const a = fuzzy(q, e.full);
      const b = fuzzy(q, e.shortN);
      if (!a && !b) continue;
      const score = Math.max(a?.score ?? -99, b ? b.score + 2 : -99) + Math.log1p(e.n) * 0.25;
      out.push({ e, pos: a?.pos || [], score });
    }
  }
  out.sort((x, y) => y.score - x.score);
  return q.length === 6 && /^\d+$/.test(q) ? out : out.slice(0, 16);
}

function highlight(text, positions, offset) {
  const set = new Set(positions);
  const frag = document.createDocumentFragment();
  for (const ch of text) {
    frag.append(set.has(offset) ? h("mark", null, ch) : ch);
    offset += normalizeText(ch).length;
  }
  return frag;
}

function resultItem({ e, pos, code, year, years }, id) {
  const selectedYear = year || e.year;
  const href = "/d/" + e.slug + "/" + (selectedYear ? "?year=" + selectedYear : "");
  const metric = year ? h("span", { class: "sr-metric" }, year + " 學年",
    years.length > 1 ? h("span", { class: "sr-sub" }, years.slice(0, -1).join("、") + " 同碼") : null)
    : e.value != null
      ? h("span", { class: "sr-metric" },
          h("span", { class: "sr-value" }, e.value),
          h("span", { class: "sr-sub" }, (STAGE_SHORT[e.stage] || "") + " " + e.combo),
          h("span", { class: "sr-sub" }, e.year + " · " + LABELS[e.label]))
      : h("span", { class: "sr-metric" }, "查看各關");
  return h("li", { role: "option", id, "aria-selected": "false" },
    h("a", { href, tabindex: -1 },
      h("span", { class: "sr-main" },
        h("span", { class: "sr-school" }, highlight(e.school, pos, 0), " · " + (code || e.code)),
        h("span", { class: "sr-name" }, highlight(e.name, pos, e.schoolLen)),
        e.tags?.[selectedYear] ? h("span", { class: "dept-tag" }, selectedYear + " 年" + e.tags[selectedYear]) : null),
      metric));
}

/** 學校或學群：直接進清單頁 */
function placeItem([kind, name, , href, count], id) {
  return h("li", { role: "option", id, "aria-selected": "false", class: "sr-place" },
    h("a", { href, tabindex: -1 },
      h("span", { class: "sr-main" },
        h("span", { class: "sr-school" }, kind),
        h("span", { class: "sr-name" }, name)),
      h("span", { class: "sr-metric" }, "全部 " + count + " 系")));
}

export function initSearch(box, index) {
  const input = box.querySelector("input");
  const list = box.querySelector(".search-results");
  let items = [], active = -1, ticket = 0;
  list.id = "results-" + index;
  list.setAttribute("aria-label", "符合的校系");
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-controls", list.id);
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-expanded", "false");
  const setActive = (i, scroll = false) => {
    items.forEach((li, j) => li.setAttribute("aria-selected", String(j === i)));
    active = i;
    if (items[i]) {
      if (scroll) items[i].scrollIntoView({ block: "nearest" });
      input.setAttribute("aria-activedescendant", items[i].id);
    } else input.removeAttribute("aria-activedescendant");
  };
  function hide() {
    ++ticket;
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    setActive(-1);
  }

  async function render() {
    const current = ++ticket;
    const q = input.value.trim();
    let entries;
    items = [];
    setActive(-1);
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    const hint = text => h("li", { class: "search-empty", role: "presentation" }, text);
    if (!indexPromise) list.replaceChildren(hint("載入校系中…"));
    try { entries = await loadIndex(); }
    catch {
      if (ticket === current) list.replaceChildren(hint("無法載入校系。請再輸入一次或檢查網路。"));
      return;
    }
    if (ticket !== current) return;
    const places = matchPlaces(q, entries.places);
    const results = rank(entries.depts, q);
    list.replaceChildren();
    if (!q) {
      const recent = getRecent().length > 0;
      list.append(h("li", { class: "search-hint", role: "presentation" }, recent ? "最近看過" : "回報較多的校系",
        recent ? h("button", { type: "button", class: "link-btn", onclick: () => { clearRecent(); input.focus(); render(); } }, "清除紀錄") : null));
    }
    if (!results.length && !places.length) list.append(hint("找不到符合的校系。試試「成大電機」或六碼校系代碼。"));
    items = [...places.map(p => id => placeItem(p, id)), ...results.map(row => id => resultItem(row, id))]
      .map((build, i) => build(list.id + "-" + i));
    list.append(...items);
    list.scrollTop = 0;
    setActive(q && items.length ? 0 : -1);
  }

  input.addEventListener("input", render);
  input.addEventListener("focus", render);
  input.addEventListener("click", () => { if (list.hidden) render(); });
  input.addEventListener("keydown", e => {
    if (e.isComposing) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (list.hidden) render();
      else if (items.length) setActive((active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length, true);
    } else if (e.key === "Enter" && !list.hidden) {
      const target = items[active >= 0 ? active : 0];
      if (target) { e.preventDefault(); location.href = target.querySelector("a").href; }
    } else if (e.key === "Escape" && !list.hidden) {
      e.preventDefault();
      input.closest("dialog")?.close();
      hide();
    } else if (e.key === "Tab" && !input.closest("dialog")) hide();
  });
  document.addEventListener("pointerdown", e => { if (!box.contains(e.target)) hide(); });
}

export function initSearchSheet() {
  const sheet = document.querySelector("[data-search-sheet]");
  const input = sheet.querySelector("input");
  function open() {
    sheet.showModal();
    document.body.style.overflow = "hidden";
    input.focus();
  }
  sheet.addEventListener("close", () => { document.body.style.overflow = ""; });
  sheet.addEventListener("click", e => { if (e.target === sheet) sheet.close(); });
  document.querySelectorAll("[data-open-search]").forEach(b => b.addEventListener("click", open));
  sheet.querySelector("[data-close-search]").addEventListener("click", () => sheet.close());
  document.addEventListener("keydown", e => {
    if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey || e.isComposing ||
      /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "")) return;
    e.preventDefault();
    const hero = document.querySelector(".home-search-box input");
    if (hero) { hero.focus(); hero.scrollIntoView({ block: "center" }); }
    else open();
  });
}
