// node tests/check_visits.mjs。直接執行 Pages handler 與原始 SQL，不發網路請求。
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { DatabaseSync } from "node:sqlite";
import { test } from "node:test";
import { onRequest } from "../functions/api/visits.js";

const schema = await readFile(new URL("../tools/visits/schema.sql", import.meta.url), "utf8");
const SITE = "https://admittracetw.com";
const midnight = Date.parse("2027-01-01T00:00:00+08:00");

function setup(t) {
  let now = midnight - 1;
  t.mock.method(Date, "now", () => now);
  const db = new DatabaseSync(":memory:");
  t.after(() => db.close());
  db.exec(schema);
  const env = {
    VISITS_DB: {
      prepare(sql) {
        const statement = db.prepare(sql);
        const bound = (...args) => ({ first: async () => statement.get(...args) ?? null });
        return { ...bound(), bind: bound };
      },
    },
  };
  async function call(method, { site = SITE, headers, body, status = 200 } = {}) {
    const request = new Request(site + "/api/visits", {
      method, body, headers: headers ?? (method === "POST" ? { Origin: site, "X-Visit": "1" } : {}),
    });
    const response = await onRequest({ request, env });
    assert.equal(response.status, status);
    assert.equal(response.headers.get("Cache-Control"), "no-store");
    assert.equal(response.headers.get("Strict-Transport-Security"), "max-age=31536000");
    assert.equal(response.headers.get("X-Content-Type-Options"), "nosniff");
    assert.equal(response.headers.get("Cross-Origin-Resource-Policy"), "same-origin");
    assert.equal(response.headers.get("Access-Control-Allow-Origin"), null);
    assert.equal(response.headers.get("Set-Cookie"), null);
    if (status === 405) assert.equal(response.headers.get("Allow"), "GET, POST");
    return response.json();
  }
  return { db, env, call, setTime: time => { now = time; } };
}

test("讀取不新增資料，空的 POST 每次加一，重套結構保留數字", async t => {
  const { db, call } = setup(t);
  const day = "2026-12-31";
  assert.deepEqual(await call("GET"), { day, today: 0, total: 0 });
  assert.deepEqual(db.prepare("SELECT * FROM visits").all(), []);
  assert.deepEqual(await call("POST"), { day, today: 1, total: 1 });
  assert.deepEqual(await call("POST", { site: "http://localhost:8788", body: "" }), { day, today: 2, total: 2 });
  db.exec(schema);
  assert.deepEqual(await call("GET"), { day, today: 2, total: 2 });
  const rows = db.prepare("SELECT * FROM visits").all().map(row => ({ ...row }));
  assert.deepEqual(rows, [{ id: 1, day, today: 2, total: 2 }]);
});

test("用大量 IP 灌次數時，到每天上限就不再寫入，隔天恢復", async t => {
  const { db, call, setTime } = setup(t);
  const writes = () => db.prepare("SELECT total_changes() AS n").get().n;
  await call("POST");
  db.exec("UPDATE visits SET today = 49999, total = 70000");
  const day = "2026-12-31", full = { day, today: 50000, total: 70001 };
  assert.deepEqual(await call("POST"), full);
  const before = writes();
  for (let i = 0; i < 2000; i++) {
    const headers = { Origin: SITE, "X-Visit": "1", "CF-Connecting-IP": `198.51.${i >> 8}.${i & 255}` };
    assert.deepEqual(await call("POST", { headers }), full);
  }
  assert.equal(writes(), before);
  assert.deepEqual(await call("GET"), full);
  setTime(midnight);
  assert.deepEqual(await call("POST"), { day: "2027-01-01", today: 1, total: 70002 });
});

test("臺灣午夜切日，GET 先顯示 0 且不改舊列，多筆寫入各計一次", async t => {
  const { db, call, setTime } = setup(t);
  await call("POST");
  setTime(midnight);
  assert.deepEqual(await call("GET"), { day: "2027-01-01", today: 0, total: 1 });
  assert.equal(db.prepare("SELECT day FROM visits").get().day, "2026-12-31");
  const results = await Promise.all(Array.from({ length: 10 }, () => call("POST")));
  assert.deepEqual(results.map(row => row.today).sort((a, b) => a - b), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  assert.deepEqual(await call("GET"), { day: "2027-01-01", today: 10, total: 11 });
});

test("午夜前的請求延後寫入，只增加累計，保留新日期與筆數", async t => {
  const { call, setTime } = setup(t);
  setTime(midnight);
  await call("POST");
  await call("POST");
  setTime(midnight - 1);
  assert.deepEqual(await call("POST"), { day: "2027-01-01", today: 2, total: 3 });
  setTime(midnight + 1);
  assert.deepEqual(await call("GET"), { day: "2027-01-01", today: 2, total: 3 });
});

test("寫入只接受指定網站的同源標頭和空內容，其他方法不計次", async t => {
  const { call } = setup(t);
  await call("POST", { headers: { Origin: SITE }, status: 403 });
  await call("POST", { headers: { "X-Visit": "1" }, status: 403 });
  await call("POST", { headers: { Origin: "http://localhost:8788", "X-Visit": "1" }, status: 403 });
  await call("POST", { site: "http://admittracetw.com", status: 403 });
  await call("POST", { site: "https://preview.example.test", status: 403 });
  await call("POST", { body: "1", status: 400 });
  await call("OPTIONS", { status: 405 });
  assert.deepEqual(await call("GET"), { day: "2026-12-31", today: 0, total: 0 });
});

test("未綁定或尚未建表時回報暫時不可用，不顯示錯誤計數", async t => {
  const { call, env } = setup(t);
  delete env.VISITS_DB;
  assert.deepEqual(await call("GET", { status: 503 }), { error: "unavailable" });
  const empty = new DatabaseSync(":memory:");
  t.after(() => empty.close());
  env.VISITS_DB = { prepare: sql => empty.prepare(sql) };
  assert.deepEqual(await call("POST", { status: 503 }), { error: "unavailable" });
});
