// 全國名次換算。由 check_frontend.mjs 載入，也可以單獨執行。
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { test } from "node:test";

const code = await readFile(new URL("../site/static/js/cumulative.js", import.meta.url), "utf8");
const { comboKey, rankTable, standing, convert, share, places } =
  await import("data:text/javascript;base64," + Buffer.from(code).toString("base64"));

// 合成資料：滿級分 3，由低到高的人數。115 年比 114 年難，0 級分沒有人。
const data = { years: [114, 115], counts: { "國+英": [[0, 10, 20, 10], [0, 25, 10, 5]] } };

test("名次是一段區間：前面的人數加一，到同級分以上的人數", () => {
  assert.deepEqual(standing(data, 115, "國+英", 2),
    { ahead: 5, first: 6, last: 15, same: 10, behind: 25, total: 40, from: 5 / 40, to: 15 / 40 });
  assert.equal(places(standing(data, 115, "國+英", 2)), "6–15");
  assert.equal(standing(data, 115, "國+英", 3).ahead, 0);
  assert.equal(places(standing(data, 115, "國+英", 0)), "40 名之後");   // 沒有人剛好是這個級分
});

test("查不到的年度、組合或級分回傳 null，不拿別的資料代替", () => {
  for (const args of [[116, "國+英", 2], [115, "英+國", 2], [115, "國", 2], [115, "國+英", 4], [115, "國+英", -1],
    [115, "國+英", null], [115, "國+英", undefined]]) assert.equal(standing(data, ...args), null);
  assert.equal(standing(null, 115, "國+英", 2), null);
  assert.equal(rankTable(null, 115, "國+英"), null);
  assert.equal(convert(data, "國+英", 2, 115, 116), null);
  assert.equal(convert(data, "國+英", null, 115, 114), null);
});

test("換算取累計人數相同的位置，同一年換回自己", () => {
  assert.equal(convert(data, "國+英", 2, 115, 114), 3);
  assert.equal(convert(data, "國+英", 1, 115, 114), 2);
  for (const g of [1, 2, 3]) assert.equal(convert(data, "國+英", g, 115, 115), g);
});

test("組合依官方順序排列，極小的比例不寫成 0.0%", () => {
  assert.equal(comboKey(["自", "社", "數A", "國"]), "國+數A+社+自");
  assert.equal(share(0.12336), "12.3%");
  assert.equal(share(0.0004), "<0.1%");
  assert.equal(share(1), "100.0%");
});
