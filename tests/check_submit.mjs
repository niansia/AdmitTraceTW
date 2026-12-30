// 以合成資料驗證表單，無需網路、答案卡或已建置的 dist。
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

const script = name => readFile(new URL("../site/static/js/" + name, import.meta.url), "utf8");
const asModule = code => "data:text/javascript;base64," + Buffer.from(code).toString("base64");
const core = asModule(await script("core.js"));
const { makeRecord, searchRows, isOpen, timeLeft } = await import(asModule((await script("submit.js")).replace("./core.js", core)));
const data = {
  format: "admittrace.over.v2",
  year: 115,
  rows: {
    "001012": { school: "國立臺灣大學", name: "中國文學系", code: "001012", short: "臺大中文", items: [[2, "國+英+社", [37, 38, 39]]] },
    "099112": { school: "國立臺北大學", name: "會計學系", code: "099112", short: "北大會計", items: [] },
  },
};

test("超篩只比對當年可填項次，未確認前不帶同意旗標", () => {
  const record = makeRecord(data, "001012", "2", "　３８ ");
  assert.deepEqual(record, {
    year: 115, format: data.format, key: "001012", step: 2, subjects: "國+英+社", value: 38, source: "own_over_note",
  });
  for (const value of ["", " ", "0", "038", "380", "-38", "3.8e1", "38.5", "38級分", "3 8", "36", "40"]) {
    assert.throws(() => makeRecord(data, "001012", "2", value));
  }
  assert.throws(() => makeRecord(data, "001012", "1", "38"));
  assert.throws(() => makeRecord(data, "099112", "2", "38"));
  assert.throws(() => makeRecord(data, "001012-女", "2", "38"));
});

test("六碼只按前綴搜尋，校系簡稱優先，台大不會誤選北大", () => {
  const find = q => searchRows(Object.entries(data.rows), q).map(([key]) => key);
  for (const q of ["001", "００１０１２", "台大", "臺大中文", "臺灣大學 中國文學系"]) {
    assert.deepEqual(find(q), ["001012"]);
  }
  assert.deepEqual(find("北大會計"), ["099112"]);
  assert.deepEqual(find("00012"), []);
  assert.deepEqual(find(""), ["001012", "099112"]);
});

test("只在臺灣 116 一階放榜時開放，舊年永久截止", () => {
  const when = "2027-03-30T09:00:00+08:00";
  const start = Date.parse("2027-03-30T01:00:00Z");
  assert.equal(isOpen(116, when, start-1), false);
  assert.equal(isOpen(116, when, start), true);
  for (const year of [111,112,113,114,115,117]) assert.equal(isOpen(year, when, start+1), false);
  const pending = {year:116, format:"admittrace.over.v2", provisional:true, rows:{}};
  const record = makeRecord(pending,"099112","0","５０",["社","數A","國","英"]);
  assert.equal(record.subjects,"國+英+數A+社");
  assert.equal(record.step,0);
  assert.throws(() => makeRecord(pending,"099112","0","50",["社"]));
  assert.throws(() => makeRecord(pending,"099112","0","50",[]));
});

test("放榜倒數不會跳秒，歸零的那一刻就是開放的時間", () => {
  const opens = "2027-03-30T09:00:00+08:00", at = Date.parse(opens), left = ms => Object.values(timeLeft(opens, at - ms));
  assert.deepEqual(left(((2 * 24 + 3) * 60 + 4) * 60000 + 5000), [2, 3, 4, 5]);
  assert.deepEqual([left(86400000), left(86399000), left(60000), left(1)], [[1, 0, 0, 0], [0, 23, 59, 59], [0, 0, 1, 0], [0, 0, 0, 1]]);
  assert.deepEqual([left(0), left(-5000), Object.values(timeLeft("亂填", at))], [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]);
  for (const ms of [1, 999, 1000, 0]) assert.equal(isOpen(116, opens, at - ms), left(ms).every(n => n === 0));
});
