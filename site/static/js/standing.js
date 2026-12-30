// 「科目組合位置」：點選幾科，看合計級分排在全國第幾名到第幾名。一次只看一種組合。
import { h, s, getScores, sumFor, attachTip, SUBJECTS, SUBJECT_NAMES } from "./core.js";
import { responsive, tip, keyBox, barPath } from "./charts.js";
import { comboKey, rankTable, standing, convert, share, people, places } from "./cumulative.js";
import { memo, save } from "./trail.js";

const MOST = 4;        // 大考中心只公布 2 至 4 科的組合
const COMMON = 6;      // 先列幾種最常被採計的組合
const label = key => key.replaceAll("+", "");
const chips = key => key.split("+").map(k => h("span", { class: "subj" }, k));

/** 每個級分一根柱子：黑色在你前面，紅色和你同級分，淺色在你後面。 */
function chart(box, key, t, you) {
  const most = Math.max(...t.count);
  responsive(box, W => {
    const H = 138, m = { l: 2, r: 2, t: 26, b: 22 };
    const band = (W - m.l - m.r) / t.count.length, gap = band >= 8 ? 2 : 1, bw = Math.min(24, band - gap);
    const x = g => m.l + (g + 0.5) * band, y = n => m.t + (H - m.t - m.b) * (1 - n / most);
    const svg = s("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img",
      "aria-label": label(key) + " 各級分的人數。你 " + you + " 級分，前面 " + people(t.above[you + 1]) + " 人，後面 " + people(t.total - t.above[you]) + " 人" });
    svg.append(s("line", { class: "base-line", x1: 0, x2: W, y1: y(0), y2: y(0) }));
    t.count.forEach((n, g) => svg.append(s("path", { class: g === you ? "rk-same" : g > you ? "rk-ahead" : "rk-behind",
      d: barPath(x(g) - bw / 2, y(n), bw, y(0) - y(n)) })));
    for (let g = 0; g <= t.top; g += t.top === 15 ? 5 : 15) svg.append(
      s("text", { class: "axis-text", x: x(g), y: H - 5, "text-anchor": g === 0 ? "start" : g === t.top ? "end" : "middle" }, g));
    svg.append(s("line", { class: "you-line", x1: x(you), x2: x(you), y1: 17, y2: y(t.count[you]) }),
      s("text", { class: "you-label", x: Math.min(W - 22, Math.max(22, x(you))), y: 12, "text-anchor": "middle" }, "你 " + you));
    t.count.forEach((n, g) => {
      const hit = s("rect", { class: "hit", x: m.l + g * band, y: 0, width: band, height: H - m.b });
      attachTip(hit, () => tip(label(key) + " " + g + " 級分", [
        [keyBox(g === you ? "--series-2" : g > you ? "--series-1" : "--series-muted"), people(n), "人"]],
        g + " 級分以上共 " + people(t.above[g]) + " 人，前 " + share(t.above[g] / t.total)));
      svg.append(hit);
    });
    box.replaceChildren(svg);
  });
}

/** 官方表：每個級分的人數與累計人數。打開才產生。 */
function fullTable(key, t, you) {
  const box = h("div", { class: "rk-scroll", tabindex: 0, role: "region", "aria-label": label(key) + " 每個級分的累計人數" });
  return h("details", { class: "fold", ontoggle: event => {
    if (!event.target.open || box.firstChild) return;
    const rows = Array.from({ length: t.top + 1 }, (_, i) => t.top - i).map(g => h("tr", { class: g === you ? "is-you" : null },
      h("th", { scope: "row" }, g, g === you ? h("span", null, " 你") : null), h("td", null, people(t.count[g])),
      h("td", null, people(t.above[g])), h("td", null, share(t.above[g] / t.total))));
    box.append(h("table", null, h("thead", null, h("tr", null, ["級分", "人數", "累計人數", "前"].map(x => h("th", { scope: "col" }, x)))),
      h("tbody", null, rows)));
    const mine = rows[t.top - you];
    box.scrollTop = mine.offsetTop - box.clientHeight / 2;
  } }, h("summary", null, "每個級分的累計人數"), box);
}

/**
 * @param root  放內容的容器
 * @param data  static/data/ceec.json；載入失敗時為 null
 * @param year  級分用哪一年的刻度
 * @param usage Map：組合 → 有幾個系組採計
 * @returns 指定要看的組合，例如 show("國+英+數A+自")
 */
export function initStanding(root, data, { year, usage }) {
  if (!data?.years.includes(year)) {
    root.replaceChildren(h("p", { class: "sheet empty-state" }, "累計人數暫時無法載入，請重新整理。校系落點不受影響。"));
    return () => {};
  }
  let picked = memo().combo?.split("+").filter(k => SUBJECTS.includes(k)) || [], all = false;

  const hint = h("p", { class: "rk-hint", role: "status" });
  const cells = new Map(SUBJECTS.map(k => {
    const value = h("b"), top = h("small");
    return [k, { value, top, cell: h("button", { type: "button", class: "ss-cell", onclick: () => pick(k) }, h("i", null, k), value, top) }];
  }));
  const now = h("div", { class: "sheet rk-now" });
  const more = h("section", { class: "rk-more" });
  const body = h("div", null, hint, h("div", { class: "score-strip rk-pick", role: "group", "aria-label": "選擇科目" },
    [...cells.values()].map(c => c.cell)), now, more);
  const empty = h("div", { class: "sheet empty-state" }, h("p", null, "先劃級分，就能看各科和科目組合排在全國第幾名。"),
    h("a", { class: "btn btn-ghost", href: "#scores" }, "去劃卡"));

  const key = () => comboKey(picked);
  const known = (scores, combo) => sumFor(scores, combo) != null;
  /** 有級分的組合裡，科目最多、最多系組採計的一種。 */
  function usual(scores) {
    const size = k => k.split("+").length;
    const best = Object.keys(data.counts).filter(k => known(scores, k))
      .sort((a, b) => !!usage.get(b) - !!usage.get(a) || size(b) - size(a) || (usage.get(b) || 0) - (usage.get(a) || 0))[0];
    return best?.split("+") || [];
  }
  function pick(k) {
    if (picked.includes(k)) {
      if (picked.length === 1) return;
      picked = picked.filter(x => x !== k);
    } else if (picked.length === MOST) {
      hint.textContent = "大考中心只公布到 " + MOST + " 科的組合，請先取消一科。";
      return;
    } else picked = [...picked, k];
    save({ combo: key() });
    paint();
  }
  function show(combo) {
    picked = combo.split("+");
    save({ combo });
    paint();
  }

  function paintNow(scores) {
    const combo = key(), you = sumFor(scores, combo), t = rankTable(data, year, combo), r = standing(data, year, combo, you);
    const box = h("div", { class: "chart" });
    now.replaceChildren(
      h("p", { class: "rk-name" }, chips(combo), h("span", null, h("b", null, you), " 級分")),
      h("p", { class: "rk-rank" }, h("small", null, "全國第"), " ", h("b", null, places(r)), r.same ? h("small", null, " 名") : null),
      h("p", { class: "rk-share" }, "前 ", h("b", null, !r.ahead || share(r.from) === share(r.to) ? share(r.to) : share(r.from) + "–" + share(r.to)),
        "，共 " + people(r.total) + " 人"),
      h("div", { class: "legend" }, h("span", null, keyBox("--series-1"), "前面 " + people(r.ahead) + " 人"),
        h("span", null, keyBox("--series-2"), "同級分 " + people(r.same) + " 人"),
        h("span", null, keyBox("--series-muted"), "後面 " + people(r.behind) + " 人")),
      box,
      h("div", { class: "rk-years" }, h("p", null, "累計人數相同時，在其他年大約是"),
        h("div", { class: "score-strip" }, data.years.filter(y => y !== year).reverse().map(y =>
          h("span", { class: "ss-cell" }, h("i", null, y + " 年"), h("b", null, convert(data, combo, you, year, y)))))),
      fullTable(combo, t, you));
    chart(box, combo, t, you);
  }
  function paintMore(scores) {
    const common = [...usage].filter(([k]) => k.includes("+") && known(scores, k)).sort((a, b) => b[1] - a[1]);
    const rows = common.slice(0, all ? undefined : COMMON).map(([k, n]) => ({ k, n, r: standing(data, year, k, sumFor(scores, k)) }))
      .sort((a, b) => a.r.to - b.r.to);
    more.hidden = common.length < 2;
    more.replaceChildren(h("h3", null, all ? "全部採計組合" : "常見採計組合"),
      h("p", { class: "note" }, "依全國前幾 % 排列。各組合的報考人數不同，排前面不代表比較容易上。"),
      h("div", { class: "sheet flush rk-list" }, rows.map(({ k, n, r }) => h("button", { type: "button", "data-combo": k,
        "aria-pressed": String(k === key()), onclick: () => { show(k); now.scrollIntoView({ block: "start" }); } },
        h("b", null, label(k)), h("span", null, sumFor(scores, k) + " 級分"), h("span", { class: "rk-wide" }, "第 " + places(r) + (r.same ? " 名" : "")),
        h("small", { class: "rk-wide" }, n + " 個系組採計"), h("span", null, "前 ", h("strong", null, share(r.to)))))),
      common.length > COMMON ? h("button", { type: "button", class: "btn btn-ghost", onclick: () => {
        all = !all;
        paintMore(getScores());
        more.querySelector(".btn").focus({ preventScroll: true });
      } }, all ? "只看常見組合" : "看全部 " + common.length + " 種組合") : null);
  }
  function paint(fresh = false) {
    const scores = getScores();
    if (!SUBJECTS.some(k => k in scores)) { root.replaceChildren(empty); return; }
    picked = picked.filter(k => k in scores);
    if (!picked.length) picked = usual(scores);
    for (const [k, { cell, value, top }] of cells) {
      const r = k in scores ? standing(data, year, k, scores[k]) : null;
      value.textContent = scores[k] ?? "—";
      top.replaceChildren(...(r ? [h("span", null, "前"), share(r.to)] : []));
      cell.disabled = !r;
      cell.classList.toggle("is-empty", !r);
      cell.setAttribute("aria-pressed", String(picked.includes(k)));
      cell.setAttribute("aria-label", SUBJECT_NAMES[k] + (r ? " " + scores[k] + " 級分，全國前 " + share(r.to) : " 還沒劃"));
    }
    hint.textContent = "點選 1 到 " + MOST + " 科，看合計排在全國第幾名。格子裡的 % 是單科的全國前幾 %。";
    paintNow(scores);
    if (fresh || !more.firstChild) paintMore(scores);
    more.querySelectorAll("[data-combo]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.combo === key())));
    if (body.parentNode !== root) root.replaceChildren(body);
  }
  window.addEventListener("at:scores", () => paint(true));
  paint(true);
  return show;
}
