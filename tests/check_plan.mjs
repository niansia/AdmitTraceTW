import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
const file = await readFile(new URL("../site/static/js/plan-logic.js", import.meta.url));
const { selectIds, summarize, dayList, csv, calendar, events, warnings } =
  await import("data:text/javascript;base64," + file.toString("base64"));

test("六志願只留現有書籤，獨立保留只有分則的選項", () => {
  const ids = ["a", "b", "c", "d", "e", "f", "g"];
  const rows = new Map(ids.map(i => [i, {}]));
  rows.set("only", { dept: { only: true } });
  assert.deepEqual(selectIds(["x", "a", "b", "only", "b"], ["b", "x"], rows), ["b", "only"]);
  assert.deepEqual(selectIds(ids, ids, rows), ids.slice(0, 6));
  assert.deepEqual(selectIds({}, ids, rows), []);
});

test("同日與多日分開提示，無日期和免收費互不推論", () => {
  const a = "2027-05-14", b = "2027-05-15", c = "2027-05-17";
  const s = summarize([{ dates: [a, b, c], fee: 0 }, { dates: [b], fee: 900 }, { dates: [b] }, { dates: [], fee: 750 }, {}]);
  assert.equal(s.dated, 3);
  assert.equal(s.priced, 3);
  assert.equal(s.total, 1650);
  assert.deepEqual(s.clashes.map(x => x.possible), [true, true, false]);
  assert.equal(dayList([a, b, c]), "5/14–5/15、5/17");
  assert.equal(summarize([{ dates: [a, c] }, { dates: [b] }]).clashes.length, 0);
});

test("同校上限、互斥、特殊限制各自判定，保留原選項", () => {
  const rules = { limits: { "099": 1 }, exclusive: [["099282", "099292"]], special: { "099292": "限審定" } };
  const items = ["099282", "099292"].map(code => ({ code, dept: { school: "測試大學" } }));
  assert.deepEqual(warnings(items, rules), ["測試大學 最多選填 1 個系組，超過將取消該校全部申請。", "第 2 項限審定。", "第 1、2 項限擇一組。"]);
  assert.equal(items.length, 2);
});

test("志願表同時保留當年分則名稱與一階分列系組，只有分則時不填預估系組", () => {
  const base = { name: "音樂學系", notes: [], code: "123456" };
  const [header, split, only] = csv([
    { ...base, dept: { id: "123456-鋼琴", school: "測試大學", name: "音樂學系（鋼琴）" } },
    { ...base, dept: { only: true, school: "測試大學", name: "音樂學系" } },
  ], 116).split("\r\n");
  assert.ok(header.endsWith(',"一階預估系組"'));
  assert.ok(split.includes('"測試大學","音樂學系",'));
  assert.ok(split.endsWith(',"音樂學系（鋼琴）"'));
  assert.ok(only.endsWith(',""'));
});

test("匯出保留當年代碼與跨年頁面，正確處理公式、換日和中文字元折行", () => {
  const item = { code: "002212", dept: { id: "002202", uid: "002212", school: "=學校", name: '「系」,甲;乙"組'.repeat(5) },
    deadline: "2027-05-04", dates: ["2027-05-15"], result: "2027-05-31", fee: 0, notes: [], prediction: "四成" };
  const text = csv([item], 116);
  assert.ok(text.startsWith("\ufeff"));
  assert.match(text, /"116-002212","'=學校"/);
  assert.match(text, /dept=002202/);
  assert.match(text, /""組/);
  assert.equal(events([item]).length, 3);
  const ics = calendar([item], 116);
  assert.ok(ics.split("\r\n").every(line => Buffer.byteLength(line) <= 75));
  assert.match(ics, /DTEND;VALUE=DATE:20270601/);
  assert.match(ics.replaceAll("\r\n ", ""), /\\,甲\\;乙/);
  assert.ok(!ics.includes("四成"));
});
