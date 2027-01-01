// 灌水與爆破測試：node tests/check_flood.mjs。從攻擊者的角度確認一個人打不垮、也用不完大家的額度。
// 全部用合成資料和內建 SQLite，不連網路。Cloudflare 在前面擋掉的大量流量不在這裡測，見 worker/README.md。
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { answer, live } from "../worker/src/submit.js";
import { tidy } from "../worker/src/board.js";
import { openDatabase, openLimiter } from "../worker/dev.mjs";
import rules from "../worker/src/rules.js";

const SITE = "https://site.example.test", OPEN = Date.parse(rules.opens) + 1000, MINUTE = 60000;
const key = n => n.toString(16).padStart(32, "0"), codes = rules.codes.filter(code => !rules.none?.includes(code) && !rules.mins?.[code]);
const report = (n, dept = codes[n % codes.length], value = n % 31) =>
  ({ format: rules.format, year: rules.year, key: dept, step: 0, subjects: "國+英", value, source: "own_over_note", consent: true, receipt: key(n + 1) });
const note = (n, fields) => ({ format: "admittrace.board.v1", act: "post", parent: 0, kind: "idea", text: "第" + n + "則", key: key(n + 1), ...fields });
const act = (name, id, fields) => ({ format: "admittrace.board.v1", act: name, id, ...fields });

/** 假的收件端，記下資料庫被叫了幾次、寫了幾列 */
function setup() {
  const db = openDatabase(), store = new Map(), count = { calls: 0, rows: 0 }, clock = { now: OPEN };
  const total = () => db.raw.prepare("SELECT total_changes() AS n").get().n;
  const DB = { prepare: db.prepare, async batch(list) {
    count.calls++;
    const before = total(), results = await db.batch(list);
    count.rows += total() - before;
    return results;
  } };
  const limiter = n => openLimiter(n, () => clock.now);
  const env = { DB, RATE: limiter(20), WIDE_RATE: limiter(120), ALL_RATE: limiter(600), ORIGIN: SITE, DAILY_LIMIT: "5000", BOARD_LIMIT: "1000", TURNSTILE_SECRET: "synthetic", RATE_SALT: "s".repeat(32) };
  const cache = { match: async k => store.get(k)?.clone(), put: async (k, r) => void store.set(k, r), delete: async k => store.delete(k) };
  async function call(path, body, { ip = "192.0.2.1", headers } = {}) {
    const action = path.split("/")[2], outgoing = async () => Response.json({ success: true, hostname: "site.example.test", action });
    const options = body ? { method: "POST", headers: { Origin: SITE, "Content-Type": "application/json", "X-Turnstile-Token": "token", "CF-Connecting-IP": ip, ...headers }, body: JSON.stringify(body) } : { headers: { "CF-Connecting-IP": ip } };
    const response = await answer(new Request(SITE + path, options), env, rules, { now: clock.now, outgoing, cache });
    return { status: response.status, ...await response.json() };
  }
  const reset = () => { count.calls = count.rows = 0; };
  return { db, env, store, count, clock, call, reset, sql: (text, ...values) => db.raw.prepare(text).all(...values).map(row => ({ ...row })) };
}
/** 每分鐘 20 次，用同一個網路一直送 */
async function flood({ call, clock }, times, path, body) {
  const seen = {};
  for (let i = 0; i < times; i++) {
    if (i % 20 === 0) clock.now += MINUTE;
    const { status, error } = await call(path, body(i));
    seen[error ?? status] = (seen[error ?? status] ?? 0) + 1;
  }
  return seen;
}

test("一個人用不完全站的回報額度", async () => {
  const all = setup();
  assert.deepEqual(await flood(all, 1000, "/api/submit", i => report(i)), { 200: 200, network: 800 });
  assert.equal(all.sql("SELECT n FROM daily_count")[0].n, 200);
  assert.equal((await all.call("/api/submit", report(5000), { ip: "198.51.100.7" })).status, 200);
  // 已經收下的重送還是成功，隔天也恢復
  all.clock.now += MINUTE;
  assert.equal((await all.call("/api/submit", report(0))).status, 200);
  all.clock.now += 24 * 60 * MINUTE;
  assert.equal((await all.call("/api/submit", report(5001))).status, 200);
});

test("一個人鎖不死全站的留言", async () => {
  const all = setup();
  // 每分鐘最多五則，所以先被每分鐘的上限擋，滿三十則後整天都擋
  assert.deepEqual(await flood(all, 1100, "/api/board", i => note(i)), { 200: 30, rate: 210, network: 860 });
  assert.equal((await all.call("/api/board", note(5000), { ip: "198.51.100.7" })).status, 200);
  assert.equal(all.sql("SELECT n FROM board_usage WHERE length(tag) = 10")[0].n, 31);
});

test("一個人檢舉不完所有回報和留言", async () => {
  const all = setup();
  for (let i = 0; i < 60; i++) await all.call("/api/submit", report(i), { ip: "198.51.100." + i });
  const flag = i => ({ format: "admittrace.flag.v1", year: rules.year, key: codes[i % codes.length], subjects: "國+英", value: i % 31, reason: "fake" });
  assert.deepEqual(await flood(all, 60, "/api/flag", flag), { 200: 30, network: 30 });
  assert.deepEqual([all.sql("SELECT count(*) AS n FROM flags")[0].n, all.sql("SELECT n FROM flag_count")[0].n], [30, 30]);
  assert.equal((await all.call("/api/flag", flag(59), { ip: "198.51.100.7" })).status, 200);
  for (let i = 0; i < 40; i++) {
    all.clock.now += 10000;   // 全站每分鐘最多十則
    assert.equal((await all.call("/api/board", note(i), { ip: "198.51.100." + i })).status, 200);
  }
  assert.deepEqual(await flood(all, 40, "/api/board", i => act("flag", i + 1, { reason: "spam" })), { 200: 20, network: 20 });
  assert.equal(all.sql("SELECT count(*) AS n FROM board_flags")[0].n, 20);
});

test("亂編網址碰不到資料庫幾次，也不影響清單和收回報", async () => {
  const all = setup();
  await all.call("/api/board", note(0));
  all.reset();
  const seen = {};
  for (let i = 0; i < 1000; i++) {
    const { status } = await all.call(`/api/board/${i % 2 ? "before/" : ""}${1e9 + i}`);
    seen[status] = (seen[status] ?? 0) + 1;
  }
  assert.deepEqual([seen[429], all.count.calls, all.count.rows], [880, 120, 0]);
  // 很多 IP 一起來，一個機房合計也有上限
  all.reset();
  for (let i = 0; i < 1000; i++) await all.call("/api/board/" + (2e9 + i), null, { ip: "203.0.113." + i % 250 });
  assert.ok(all.count.calls <= 600);
  assert.deepEqual(await all.call("/api/board/" + 3e9, null, { ip: "203.0.113.251" }), { status: 503, error: "busy" });
  assert.equal((await all.call("/api/board")).posts.length, 1);
  assert.equal((await all.call("/api/live")).status, 200);
  assert.equal((await all.call("/api/submit", report(1), { ip: "203.0.113.252" })).status, 200);
});

test("假金鑰、重複同感和不存在的對象都不寫資料庫，也不逼大家重算", async () => {
  const all = setup();
  await all.call("/api/board", note(0));
  await all.call("/api/board", act("like", 1));
  await all.call("/api/board");
  all.clock.now += MINUTE;
  const before = all.sql("SELECT * FROM changes");
  all.reset();
  for (let i = 0; i < 19; i++) {
    assert.equal((await all.call("/api/board", act("delete", 1, { key: key(900 + i) }), { ip: "203.0.113." + i })).status, 404);
    assert.equal((await all.call("/api/board", act("like", 1))).liked, true);
    assert.equal((await all.call("/api/board", act("like", 999), { ip: "203.0.113." + i })).status, 404);
  }
  assert.equal(all.count.rows, 0);
  assert.deepEqual(all.sql("SELECT * FROM changes"), before);
  assert.equal(all.sql("SELECT likes FROM posts")[0].likes, 1);
});

test("同感和刪除不必驗證真人，所以一個機房合計有上限", async () => {
  const all = setup();
  await all.call("/api/board", note(0));
  const seen = {};
  for (let i = 0; i < 700; i++) {
    const { status } = await all.call("/api/board", act("like", 1), { ip: `198.51.${i >> 8}.${i & 255}` });
    seen[status] = (seen[status] ?? 0) + 1;
  }
  assert.deepEqual(seen, { 200: 600, 503: 100 });
  assert.equal(all.sql("SELECT likes FROM posts")[0].likes, 600);
  // 要驗證真人的不受影響
  assert.equal((await all.call("/api/board", note(1), { ip: "198.51.100.200" })).status, 200);
});

test("全站一天的同感有上限，重複代號不會無限增加", async () => {
  const all = setup();
  await all.call("/api/board", note(0));
  all.sql("INSERT INTO board_usage(tag, day, n) VALUES ('like 2027-03-30', '2027-03-30', 4999)");
  for (let i = 0; i < 5; i++) await all.call("/api/board", act("like", 1), { ip: "198.51.100." + i });
  assert.deepEqual([all.sql("SELECT likes FROM posts")[0].likes, all.sql("SELECT count(*) AS n FROM seen_sources")[0].n], [1, 1]);
});

test("猜後台的登入憑證或拿假題目來登入，完全碰不到資料庫", async () => {
  const all = setup(), admin = (name, fields, cookie) => all.call("/api/admin", { format: "admittrace.admin.v1", act: name, ...fields }, { headers: cookie && { Cookie: "__Host-at-admin=" + cookie } });
  for (let i = 0; i < 40; i++) assert.equal((await admin("me", {}, key(i) + key(i) + key(i))).status, 401);
  const client = challenge => Buffer.from(JSON.stringify({ type: "webauthn.get", challenge: Buffer.from(challenge).toString("base64url"), origin: SITE, crossOrigin: false })).toString("base64url");
  for (let i = 0; i < 10; i++) assert.equal((await admin("login", { id: "a".repeat(43), client: client(`${key(i)}.${OPEN + MINUTE}.${key(i)}`), auth: "AAAA", signature: "AAAA", user: "" })).status, 403);
  assert.equal(all.count.calls, 0);
});

test("資料庫被打到不能用時，清單先給十分鐘內的，之後才說讀不到", async () => {
  const all = setup();
  await all.call("/api/submit", report(0));
  assert.equal((await all.call("/api/live")).rows.length, 1);
  const { batch } = all.env.DB;
  all.env.DB.batch = async () => { throw new Error("overloaded"); };
  all.clock.now += 5 * MINUTE;
  assert.equal((await all.call("/api/live")).rows.length, 1);
  all.env.DB.batch = batch;
  all.clock.now += MINUTE;
  await all.call("/api/submit", report(1), { ip: "198.51.100.7" });
  assert.equal((await all.call("/api/live")).rows.length, 2);
});

test("隱藏或刪除的留言，不會因為先給舊的而又出現", async () => {
  const all = setup();
  await all.call("/api/board", note(0));
  assert.equal((await all.call("/api/board/1")).posts.length, 1);
  all.sql("UPDATE posts SET hidden_on = '2027-03-30'");
  all.clock.now += MINUTE;
  assert.equal((await all.call("/api/board/1")).status, 404);
  all.env.DB.batch = async () => { throw new Error("overloaded"); };
  assert.equal((await all.call("/api/board/1")).status, 503);
});

test("清單過期的瞬間很多人在看，只有少數人去問資料庫", async () => {
  const all = setup();
  await all.call("/api/submit", report(0));
  await all.call("/api/live");
  all.clock.now += MINUTE;
  all.reset();
  const replies = await Promise.all(Array.from({ length: 1000 }, (_, i) => new Promise(done => setTimeout(done, i / 50)).then(() => all.call("/api/live"))));
  assert.ok(replies.every(r => r.rows.length === 1));
  assert.ok(all.count.calls < 100, String(all.count.calls));
});

test("灌進五萬項假回報，清單仍存得進資料庫，兩筆以上一致的留在上面", async () => {
  const { db, env, sql } = setup();
  const add = db.raw.prepare("INSERT INTO pending_submissions(receipt, year, dept, step, subjects, value, received_on) VALUES (?, ?, ?, 0, ?, ?, '2027-03-30')");
  db.raw.exec("BEGIN");
  for (const n of [1, 2]) add.run(key(n), rules.year, codes[0], "國", 15);
  for (let i = 3; i < 50000; i++) add.run(key(i), rules.year, codes[i % codes.length], ["國+英+數A+自", "國+英+數A+社", "英+數A+自+社"][i % 3], i % 61);
  db.raw.exec("COMMIT");
  sql("UPDATE changes SET n = n + 1");
  const body = await live(env.DB, rules, OPEN), { rows } = JSON.parse(body);
  assert.ok(Buffer.byteLength(body) < 1e6 && rows.length === 10000);
  assert.ok(rows.some(row => row[0] === codes[0] && row[1] === "國" && row[3] === 2));
});

test("故意寫得很難處理的文字，整理起來一樣快", () => {
  for (const text of [" ".repeat(4000) + "x", " \n".repeat(2000) + "x", "\u0301".repeat(2000), "👨\u200d".repeat(570), "\u200d".repeat(1300)]) {
    const start = performance.now();
    for (let i = 0; i < 20; i++) tidy(text);
    assert.ok((performance.now() - start) / 20 < 5, JSON.stringify(text.slice(0, 3)));
  }
  assert.equal(tidy("一 \t \n二\u3000\n\n\n三  "), "一\n二\n\n三");
});

test("收件端只接自己的路徑，不會攔走造訪計數", async () => {
  const [toml, source] = await Promise.all(["wrangler.toml", "src/submit.js"].map(name => readFile(new URL("../worker/" + name, import.meta.url), "utf8")));
  const routes = [...toml.matchAll(/^pattern = "admittracetw\.com(\/api\/\w+)\*"$/gm)].map(m => m[1]).sort();
  assert.deepEqual(routes, ["/api/admin", "/api/board", "/api/flag", "/api/live", "/api/submit"]);
  assert.equal(toml.match(/^pattern = /gm).length, routes.length);
  for (const path of routes) assert.ok(source.includes(path.split("/")[2]), path);
  assert.ok(!routes.some(path => "/api/visits".startsWith(path)));
});

test("部署設定裡三種次數上限都在", async () => {
  const toml = await readFile(new URL("../worker/wrangler.toml", import.meta.url), "utf8");
  const found = [...toml.matchAll(/name = "(\w*RATE)"\nnamespace_id = "(\d+)"\n\n\[ratelimits\.simple\]\nlimit = (\d+)\nperiod = 60/g)].map(m => m.slice(1));
  assert.deepEqual(found.map(([name, , limit]) => [name, limit]), [["RATE", "20"], ["WIDE_RATE", "120"], ["ALL_RATE", "600"]]);
  assert.equal(new Set(found.map(row => row[1])).size, 3);
});
