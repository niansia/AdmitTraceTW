// 直接執行 node tests/check_frontend.mjs。使用合成級分與原始預測表，不需建置網站。
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import "./check_submit.mjs";
import "./check_worker.mjs";
import "./check_cumulative.mjs";
import "./check_plan.mjs";

const script = name => readFile(new URL("../site/static/js/" + name, import.meta.url), "utf8");
const asModule = code => "data:text/javascript;base64," + Buffer.from(code).toString("base64");
const core = asModule(await script("core.js"));
const { checkMarks, evaluate, deptVerdict, matchPlaces, STAGE_NAMES, STAGE_SHORT, LABELS } = await import(core);

const ratios = [["ratio", "英+自", 24, "official"], ["ratio", "數A", 12, "official"]];
const over = ["over1", "國+英+自+數A", 51, "confirmed", 4];
const fixed = { 英: 12, 自: 12, 數A: 12 };
test("共用檢定保留各步驟與第一個失敗項，未填和 0 級分分開", () => {
  const marks = { 國: 12, 英: 9, 社: 11, 英聽: 1, APCS實作: 4 };
  const scores = { 英: 0, 社: 8 };
  const result = checkMarks(marks, scores);
  assert.deepEqual(result.missing, ["國"]);
  assert.deepEqual(result.steps, [
    { stage: "check", subj: "國", cut: 12, label: "marks", n: undefined, you: null },
    { stage: "check", subj: "英", cut: 9, label: "marks", n: undefined, you: 0 },
  ]);
  assert.equal(result.failed, result.steps[1]);
  const historical = evaluate(ratios, scores, { marks });
  assert.deepEqual(historical.steps, result.steps);
  assert.deepEqual(historical.at, result.failed);
  assert.equal(historical.verdict, "below");
  assert.equal(historical.margin, -9);
  for (const other of [undefined, {}, { 英聽: 1, APCS實作: 4, 術科: 8, 國: null }]) {
    assert.deepEqual(checkMarks(other, {}), { steps: [], missing: [], failed: null });
  }
});
test("共用檢定比較數 A、B 各自門檻，兩科皆未達時顯示較接近的一科", () => {
  const marks = { 數A: 13, 數B: 8 };
  assert.deepEqual(checkMarks(marks, {}).missing, ["數A/B"]);
  assert.deepEqual(checkMarks(marks, { 數A: 12 }).missing, ["數B"]);
  assert.deepEqual(checkMarks(marks, { 數B: 7 }).missing, ["數A"]);
  for (const scores of [{ 數A: 13 }, { 數B: 8 }, { 數A: 12, 數B: 8 }]) {
    assert.deepEqual(checkMarks(marks, scores), { steps: [], missing: [], failed: null });
  }
  const result = checkMarks(marks, { 數A: 11, 數B: 7 });
  assert.deepEqual(result.missing, []);
  assert.equal(result.failed.subj, "數B");
  assert.equal(result.failed.cut, 8);
  assert.equal(result.failed.you, 7);
  assert.equal(checkMarks({ 數A: 13 }, { 數A: 11, 數B: 15 }).failed.subj, "數A");
});
test("倍率所有項目都要達標，僅末關同分才需要超篩科目", () => {
  const chain = [...ratios, over];
  assert.equal(evaluate(chain, { ...fixed, 自: 11, 數A: 15 }).verdict, "below");
  assert.equal(evaluate(chain, { ...fixed, 數A: 13 }).verdict, "above");
  assert.deepEqual(evaluate(chain, fixed).missing, ["國"]);
  assert.equal(evaluate(chain, { ...fixed, 國: 14 }).verdict, "below");
  assert.equal(evaluate(chain, { ...fixed, 國: 15 }).verdict, "tie");
});
test("數 A、B 檢定擇一，不能用 B 抵 A 的倍率關卡", () => {
  const year = { marks: { 數A: 13, 數B: 8 } };
  assert.deepEqual(evaluate(ratios, { 英: 15, 自: 14 }, year).missing, ["數A"]);
  assert.deepEqual(evaluate(ratios, { 英: 15, 自: 14, 數B: 9 }, year).missing, ["數A"]);
  assert.equal(evaluate(ratios, { ...fixed, 數B: 9 }, year).verdict, "tie");
  assert.equal(evaluate(ratios, { ...fixed, 數A: 11, 數B: 12 }, year).verdict, "below");
  assert.equal(evaluate(ratios, { ...fixed, 數B: 6 }, year).at.stage, "check");
  assert.deepEqual(evaluate(ratios, fixed, year).missing, ["數B"]);
  assert.equal(evaluate(ratios, { ...fixed, 數A: 13 }, year).verdict, "above");
});
test("缺少前一項比序時不可直接跳下一項，除非該項已由末關確定", () => {
  const chain = [...ratios, ["over2", "英", 13, "confirmed", 3]];
  assert.equal(evaluate(chain, fixed, { over_order: [["數A"], ["英"]] }).verdict, "below");
  assert.equal(evaluate(chain, fixed, { over_order: [["自"], ["英"]] }).verdict, "tie");
  assert.equal(evaluate(chain, fixed, { over_order: [["數A"], ["國"]] }).verdict, "tie");
});
test("未核比序、未超篩或資料不足都不可拿超篩回報值當門檻", () => {
  assert.equal(evaluate([...ratios, ["over1", "英", 13, "reported"]], fixed).verdict, "tie");
  assert.equal(evaluate([...ratios, over], fixed, { over: false }).verdict, "tie");
  assert.equal(evaluate(ratios, fixed, { incomplete: true }).verdict, "nodata");
  assert.equal(evaluate([["ratio", "APCS實作", 3]], fixed).verdict, "nodata");
});
test("僅供查閱的回報不影響判定，也不要求補科目或跳到下一項", () => {
  const order = { over: true, over_order: [["國"], ["英"]] };
  for (const [label, n] of [
    ["single", 1], ["double", 2], ["reported", 5], ["single", 3], ["double", 3],
    ["confirmed", 1], ["confirmed", 2], ["confirmed", null], ["confirmed", undefined],
  ]) {
    const chain = [...ratios, ["over1", "國", 14, label, n], ["over2", "英", 13, "confirmed", 4]];
    for (const scores of [fixed, { ...fixed, 國: 13 }, { ...fixed, 國: 14 }, { ...fixed, 國: 15 }]) {
      const result = evaluate(chain, scores, order);
      assert.equal(result.verdict, "tie", label + "/" + n);
      assert.equal(result.at.stage, "ratio");
      assert.equal(result.steps.length, ratios.length);
    }
  }
  assert.equal(LABELS.single, "單筆參考");
  assert.equal(LABELS.double, "兩筆一致");
});
test("依序核對至超篩四至六，中間未核實或樣本不足時停在最後可比項", () => {
  const year = { over: true, over_order: [["國", "數A"], ["英", "自"], ["國"], ["英"], ["自"], ["社"]] };
  const chain = [...ratios, ...year.over_order.map((subjects, i) =>
    ["over" + (i + 1), subjects.join("+"), [26, 24, 14, 12, 12, 13][i], "confirmed", 3])];
  const scores = { ...fixed, 國: 14, 社: 12 };
  for (const [number, word] of [[4, "四"], [5, "五"], [6, "六"]]) {
    const key = "over" + number;
    assert.equal(STAGE_SHORT[key], "超篩" + word);
    assert.equal(STAGE_NAMES[key], "超額篩選" + word);
    const early = chain.map(item => item[0] === key ? [key, item[1], 11, "confirmed", 3] : item);
    const result = evaluate(early, scores, year);
    assert.equal(result.verdict, "above");
    assert.equal(result.at.stage, key);
  }
  assert.equal(evaluate(chain, scores, year).verdict, "below");
  assert.deepEqual(evaluate(chain, { ...fixed, 國: 14 }, year).missing, ["社"]);
  const stopped = evaluate(chain.map(item => item[0] === "over4" ? ["over4", "英", 14, "double", 2] : item), scores, year);
  assert.equal(stopped.verdict, "tie");
  assert.equal(stopped.at.stage, "over3");
});
test("指定年度無該系時不套用其他年度，0 分不是未填", () => {
  const d = { y: { 115: { c: [["ratio", "國", 0, "official"]] } } };
  assert.equal(deptVerdict(d, { 國: 0 }, 114).verdict, "nodata");
  assert.equal(deptVerdict(d, { 國: 0 }, 115).verdict, "tie");
  assert.equal(deptVerdict(d, {}, 115).verdict, "missing");
});
test("搜尋校名或學群時直達清單頁，一般系名不受干擾", () => {
  const places = [
    ["學校", "國立臺灣大學", "臺大", "/s/001/", 79], ["學校", "國立臺灣師範大學", "師大", "/s/002/", 90],
    ["學校", "國立成功大學", "成大", "/s/004/", 71], ["學校", "國立陽明交通大學", "陽明交大", "/s/013/", 75],
    ["學校", "國立臺北科技大學", "北科", "/s/100/", 10], ["學校", "高雄醫學大學", "高醫", "/s/012/", 42],
    ["學群", "資訊學群", "資訊", "/g/it/", 313],
  ];
  const names = q => matchPlaces(q, places).map(p => p[1]);
  assert.deepEqual(names("台大"), ["國立臺灣大學"]);
  assert.deepEqual(names("交大"), ["國立陽明交通大學"]);
  assert.deepEqual(names("北科大"), ["國立臺北科技大學"]);
  assert.deepEqual(names("臺灣"), ["國立臺灣大學", "國立臺灣師範大學"]);
  assert.deepEqual(names("資訊"), ["資訊學群"]);
  for (const q of ["醫學", "成大電機", "資工", "大", ""]) assert.deepEqual(names(q), []);
});

test("超篩目錄同時依可信度、年度及校系篩選，切換條件重設頁碼", async t => {
  // 目錄從首頁搬到 /over/，行為不變。沒有傳入 trail 時不寫網址，這裡只測篩選與分頁。
  const { initOver } = await import(asModule((await script("over.js"))
    .replace("./core.js", core).replace("./trail.js", asModule(await script("trail.js")))));
  // 僅模擬目錄用到的 DOM，避免為這組測試引入瀏覽器相依套件。
  class Element extends EventTarget {
    constructor(dataset = {}) {
      super();
      this.dataset = dataset;
      this.children = [];
      this.value = "";
      this.textContent = "";
    }
    setAttribute(k, v) { this[k] = String(v); }
    before(el) { this.beforeElement = el; }
    append(...nodes) { this.children.push(...nodes); }
    replaceChildren(...nodes) { this.children = nodes; }
    focus() { this.focused = true; }
    fire(event) { this.dispatchEvent(new Event(event)); }
  }
  const original = { Node: globalThis.Node, document: globalThis.document };
  t.after(() => {
    for (const [key, value] of Object.entries(original)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  });
  globalThis.Node = Element;
  globalThis.document = { createElement: () => new Element(), createTextNode: String };
  const [search, year, empty, count, next] = Array.from({ length: 5 }, () => new Element());
  const fields = { search, filter: year, empty, count, more: next };
  const tabs = ["", "confirmed", "double", "single", "reported"].map(trustFilter => new Element({ trustFilter }));
  const rows = Array.from({ length: 409 }, (_, i) => new Element({
    overYear: i < 400 ? "115" : "114", trust: tabs[1 + i % 4].dataset.trustFilter,
    keywords: i < 400 ? "國立臺灣大學 物理學系" : "國立清華大學 物理學系 011172",
  }));
  const visible = () => rows.filter(row => !row.hidden);
  initOver({
    querySelector: selector => fields[selector.match(/data-over-(\w+)/)[1]],
    querySelectorAll: selector => selector === "[data-trust-filter]" ? tabs : rows,
  });
  const pager = next.beforeElement;
  const [prev, jump] = pager.children;
  assert.equal(visible().length, 8);
  assert.equal(jump.children.length, 52);
  assert.equal(prev.disabled, true);
  jump.value = "51";
  jump.fire("change");
  assert.equal(next.disabled, true);
  assert.deepEqual(visible(), [rows[408]]);
  prev.fire("click");
  assert.equal(jump.value, "50");
  assert.equal(rows[400].focused, true);
  next.fire("click");
  assert.equal(jump.value, "51");
  tabs[3].fire("click");
  assert.equal(jump.value, "0");
  assert.equal(tabs[0]["aria-pressed"], "false");
  assert.equal(tabs[3]["aria-pressed"], "true");
  assert.ok(visible().every(row => row.dataset.trust === "single"));
  next.fire("click");
  search.value = "台大 物理";
  search.fire("input");
  assert.equal(jump.value, "0");
  assert.match(count.textContent, /100 項/);
  assert.equal(String(tabs[0].children[0].textContent), "400");
  year.value = "114";
  year.fire("change");
  assert.equal(visible().length, 0);
  assert.equal(empty.hidden, false);
  assert.equal(pager.hidden, true);
  search.value = "０１１１７２";
  search.fire("input");
  assert.deepEqual(visible(), [rows[402], rows[406]]);
  assert.equal(empty.hidden, true);
  tabs[0].fire("click");
  assert.equal(pager.hidden, false);
  assert.match(count.textContent, /9 項/);
  year.value = "111";
  year.fire("change");
  assert.match(empty.textContent, /111 學年度/);
});

// 直接驗證原始模型輸出，校系代碼用字串以保留前導 0。三系檢定依 115 年五標換算。
const forecast = JSON.parse(await readFile(new URL("../data/placement/116.json", import.meta.url), "utf8"));
const { departments, rho } = forecast;
const ee = { ...departments["001572"], marks: { 英: 13, 數A: 12, 自: 13 } };
const chinese = { ...departments["001012"], marks: { 國: 12, 英: 8, 數A: 8, 數B: 5, 社: 10 } };
const medicine = { ...departments["152012"], marks: { 英: 13, 數A: 12, 社: 12, 自: 13 } };
const { chance, combine, through, evaluatePlacement, bandIndex } = await import(asModule(
  (await script("placement.js")).replace("./core.js", core)));

function near(actual, expected) {
  assert.ok(Number.isFinite(actual) && Math.abs(actual - expected) < 0.0001, `${actual} 與 ${expected} 不符`);
}

test("116 年範例的倍率機率與模型一致，倍率計算本身不做檢定", () => {
  const eeScores = { 英: 14, 數A: 15, 自: 15 };
  const medScores = { 英: 15, 數A: 14, 社: 14, 自: 15 };
  near(chance(ee, eeScores, rho), 0.8380);
  near(chance(chinese, { 國: 15, 英: 12, 社: 13 }, rho), 0.9613);
  near(chance(medicine, medScores, rho), 0.9604);
  const result = evaluatePlacement(ee, eeScores, rho);
  assert.equal(result.status, "ok");
  near(result.probability, 0.8380);
  assert.equal(result.stages[0].you, 44);
  near(result.tie, 0.838 - 0.137);
  const med = evaluatePlacement(medicine, medScores, rho);
  near(med.probability, 0.9604);
  assert.deepEqual(med.stages.map(s => s.you), [29, 29, 58]);
  near(med.tie, 0.974 - 0.458);
});
test("臺大中文只看倍率不缺數學，但完整落點要先通過數 A 或數 B 檢定", () => {
  const base = { 國: 15, 英: 12, 社: 13 };
  const missing = evaluatePlacement(chinese, base, rho);
  assert.equal(missing.status, "missing");
  assert.deepEqual(missing.missing, ["數A/B"]);
  assert.equal(missing.probability, null);
  assert.deepEqual(evaluatePlacement(chinese, { ...base, 數A: 7 }, rho).missing, ["數B"]);
  for (const scores of [{ ...base, 數A: 8 }, { ...base, 數A: 7, 數B: 5 }]) {
    const result = evaluatePlacement(chinese, scores, rho);
    assert.equal(result.status, "ok");
    assert.deepEqual(result.missing, []);
    assert.equal(result.failed, null);
    near(result.probability, 0.9613);
    assert.deepEqual(result.stages.map(s => s.you), [13, 12, 15]);
    assert.equal(result.bottleneck, 1); // 英文機率最低，末關則是國文
    near(result.tie, 1 - 0.056);
  }
  const failed = evaluatePlacement(chinese, { ...base, 數A: 7, 數B: 3 }, rho);
  assert.equal(failed.status, "failed");
  assert.equal(failed.probability, null);
  assert.equal(failed.failed.subj, "數A");
});
test("臺大電機缺自然或未過檢定時不顯示機率，缺同一科只提示一次", () => {
  const scores = { 英: 14, 數A: 15 };
  assert.equal(chance(ee, scores, rho), null);
  assert.equal(chance(ee, { ...scores, 自: null }, rho), null);
  assert.deepEqual(evaluatePlacement(ee, { ...scores, 自: null }, rho).missing, ["自"]);
  const missing = evaluatePlacement(ee, scores, rho);
  assert.equal(missing.status, "missing");
  assert.equal(missing.probability, null);
  assert.deepEqual(missing.missing, ["自"]);
  assert.equal(missing.tie, null);
  assert.equal(missing.bottleneck, null);
  assert.equal(missing.stages[0].probability, null);
  const failed = evaluatePlacement(ee, { ...scores, 自: 12 }, rho);
  assert.equal(failed.status, "failed");
  assert.equal(failed.probability, null);
  assert.equal(failed.failed.subj, "自");
  assert.equal(failed.failed.cut, 13);
  assert.equal(failed.failed.you, 12);
  assert.equal(failed.stages[0].probability, null);
  assert.equal(failed.tie, null);
  assert.equal(failed.bottleneck, null);
  const blocked = evaluatePlacement(ee, { 英: 12 }, rho);
  assert.equal(blocked.status, "failed");
  assert.equal(blocked.failed.subj, "英");
});
test("倍率另外指定數 A 時，檢定雖能用數 B 通過，倍率仍須補數 A", () => {
  const dept = { ...ee, marks: { ...ee.marks, 數B: 8 } };
  for (const scores of [{ 英: 14, 自: 15 }, { 英: 14, 自: 15, 數B: 15 }]) {
    const result = evaluatePlacement(dept, scores, rho);
    assert.equal(result.status, "missing");
    assert.deepEqual(result.missing, ["數A"]);
    assert.equal(result.probability, null);
  }
});
test("級分表首尾、0 級分與末關同分機率", () => {
  const stage = { subjects: "國", from: 7, pass: [0.15, 0.55, 0.8], last: true };
  const dept = { stages: [stage], marks: {} };
  for (const [grade, p, tie] of [[0, 0, 0], [6, 0, 0], [7, 0.15, 0.15], [8, 0.55, 0.4], [9, 0.8, 0.25], [10, 1, 0.2], [11, 1, 0]]) {
    assert.equal(through(stage, grade), p);
    const result = evaluatePlacement(dept, { 國: grade }, rho);
    assert.equal(result.status, "ok");
    assert.equal(result.stages[0].probability, p);
    near(result.probability, p);
    near(result.tie, tie);
  }
  assert.equal(chance({ stages: [] }, {}, rho), null);
  assert.equal(chance(dept, {}, rho), null);
});
test("末關為 APCS 時僅計學測倍率，不將倒數第二關當成末關", () => {
  const apcs = departments["115:001592"];
  const scores = { 英: 13, 數A: 12, 自: 13 };
  const result = evaluatePlacement(apcs, scores, rho);
  assert.equal(result.status, "ok");
  near(result.probability, chance(apcs, scores, rho));
  assert.equal(result.tie, null);
});
test("聯合機率有納入年度相關性，獨立時才等於乘積", () => {
  near(combine([0.8, 0.6, 0.5], 0), 0.24);
  // 兩個標準常態變數都小於零時，聯合機率可用解析式獨立驗算。
  near(combine([0.5, 0.5], rho), 0.25 + Math.asin(rho) / (2 * Math.PI));
  near(combine([0.7], rho), 0.7);
  near(combine([1, 1, 1], rho), 1);
  near(combine([0, 0.8], rho), 0);
});
test("機率原值決定分級，不能先四捨五入", () => {
  for (const threshold of [0.9, 0.7, 0.4, 0.15]) {
    assert.equal(bandIndex(combine([threshold], rho)), bandIndex(threshold));
  }
  for (const [p, index] of [[1, 0], [0.90, 0], [0.89999, 1], [0.70, 1], [0.69999, 2],
    [0.40, 2], [0.39999, 3], [0.15, 3], [0.14999, 4], [0, 4]]) {
    assert.equal(bandIndex(p), index);
  }
});
