import { h, icon, getScores, hasScores, loadJSON, deptVerdict, debounce, VERDICTS, normalizeText, matches } from "./core.js";
import { initScoreCard } from "./scores.js";

export function init() {
  const out = document.querySelector("[data-home-result]");
  const schools = [...document.querySelectorAll("[data-school]")];
  const filter = document.querySelector("[data-school-filter]");
  const empty = document.querySelector("[data-school-empty]");
  filter.addEventListener("input", () => {
    const q = normalizeText(filter.value);
    schools.forEach(a => { a.hidden = !matches(q, normalizeText(a.dataset.school)); });
    empty.hidden = schools.some(a => !a.hidden);
  });
  initScoreCard(document.querySelector(".omr-score"));

  let ticket = 0;
  async function render() {
    const current = ++ticket;
    const scores = getScores();
    if (!hasScores(scores)) { out.replaceChildren(); return; }
    if (!out.children.length) out.append(h("p", { class: "loading" }, "對照中…"));
    let data;
    try {
      data = await loadJSON("/static/data/check.json");
    } catch {
      if (current === ticket) out.replaceChildren(h("button", { type: "button", class: "link-btn loading", onclick: render }, "載入失敗，重新對照"));
      return;
    }
    if (current !== ticket) return;
    const year = data.years.at(-1);
    const counts = { above: 0, tie: 0, below: 0, missing: 0 };
    for (const d of data.depts) {
      const v = deptVerdict(d, scores, year).verdict;
      if (v in counts) counts[v]++;
    }
    const tally = key => h("a", { class: "tally t-" + key, href: "/check/#" + key },
      h("b", null, counts[key]), h("span", null, icon(VERDICTS[key].icon), VERDICTS[key].text));
    out.replaceChildren(tally("above"), tally("tie"), tally("below"),
      h("p", { class: "loading" }, "另有 ", h("a", { href: "/check/#missing" }, counts.missing + " 系缺少級分"), "，補上才能比。"));
  }
  window.addEventListener("at:scores", debounce(render, 60));
  render();
}
