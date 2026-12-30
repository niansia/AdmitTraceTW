// 收件端測試：node tests/check_worker.mjs。全部用合成資料和內建 SQLite，不連網路、不需安裝套件。
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { answer, check, checkFlag, fits, live, publicRows, purge, repeatKey, sourceKey } from "../worker/src/submit.js";
import { openDatabase, openLimiter, pageHeaders } from "../worker/dev.mjs";
import published from "../worker/src/rules.js";

const cases = JSON.parse(await readFile(new URL("submission_cases.json", import.meta.url), "utf8"));
const codes = Object.keys(cases.official).map(key => key.slice(0, 6));
const base = { year: 116, format: cases.base.format, opens: "2027-03-30T09:00:00+08:00", keepDays: 90, imageDays: 14, boardDays: 365, hiddenDays: 14, codes };
const RULES = { official: { ...base, items: Object.fromEntries(Object.entries(cases.official).filter(([, items]) => items.length)) }, provisional: { ...base, items: {} } };
const OPEN = Date.parse(base.opens);
const SITE = "https://site.example.test";
const text = fields => JSON.stringify({ ...cases.base, ...fields });
const verified = async () => Response.json({ success: true, hostname: "site.example.test", action: "submit" });
const flagVerified = async () => Response.json({ success: true, hostname: "site.example.test", action: "flag" });

function setup(changes = {}) {
  const db = openDatabase();
  const env = { DB: db, RATE: openLimiter(20, () => OPEN), WIDE_RATE: openLimiter(120, () => OPEN), ALL_RATE: openLimiter(600, () => OPEN), ORIGIN: SITE, DAILY_LIMIT: "5000", BOARD_LIMIT: "1000", TURNSTILE_SECRET: "synthetic", RATE_SALT: "s".repeat(32), ...changes };
  const rows = () => db.raw.prepare("SELECT * FROM pending_submissions ORDER BY id").all().map(row => ({ ...row }));
  async function post(body, { headers = {}, method = "POST", path = "/api/submit", now = OPEN, outgoing = verified, rules = RULES.official } = {}) {
    const all = { Origin: SITE, "Content-Type": "application/json", "X-Turnstile-Token": "token", "CF-Connecting-IP": "192.0.2.1", ...headers };
    for (const key of Object.keys(all)) if (all[key] === null) delete all[key];
    const request = new Request(SITE + path, { method, headers: all, body: method === "GET" ? undefined : body, duplex: "half" });
    const response = await answer(request, env, rules, { now, outgoing });
    assert.equal(response.headers.get("Cache-Control"), "no-store");
    assert.match(response.headers.get("Content-Type"), /^application\/json/);
    return { status: response.status, ...await response.json() };
  }
  return { db, env, rows, post };
}
const refused = (status, error) => ({ status, error });
/** 必須是收件端主動拒絕，程式出錯不算 */
const throws = (run, label) => assert.throws(run, error => error.status === 400 || error.status === 422, label);

test("合法回報只存必要欄位", async () => {
  const { post, rows } = setup();
  assert.deepEqual(await post(text()), { status: 200, receipt: cases.base.receipt });
  assert.deepEqual(rows(), [{ id: 1, receipt: cases.base.receipt, year: 116, dept: "001012", step: 1, subjects: "國+英+社", value: 38, received_on: "2027-03-30", counted: 1 }]);
});

test("和 tools/submission.py 共用的案例，兩種階段結果都一致", () => {
  for (const mode of ["official", "provisional"]) {
    for (const fields of cases.accept[mode]) assert.equal(check(text(fields), RULES[mode]).key, fields.key ?? "001012");
    for (const fields of cases.reject[mode]) throws(() => check(text(fields), RULES[mode]), mode + JSON.stringify(fields));
  }
  for (const raw of cases.raw) throws(() => check(raw, RULES.official), raw);
  for (const name of Object.keys(cases.base)) throws(() => check(text({ [name]: undefined }), RULES.official), name);
});

test("未到開放時間不收，差一毫秒也不行", async () => {
  const { post, rows } = setup();
  assert.deepEqual(await post(text(), { now: OPEN - 1 }), refused(403, "closed"));
  assert.equal(rows().length, 0);
  assert.equal((await post(text(), { now: OPEN })).status, 200);
});

test("偽造代碼、SQL 注入字串和重複鍵都進不了資料庫", async () => {
  const { post, rows, db } = setup({ RATE: openLimiter(99, () => OPEN) });
  assert.deepEqual(await post(text({ key: "999999", step: 0 })), refused(422, "dept"));
  for (const key of ["001012' OR '1'='1", "001012'); DROP TABLE pending_submissions;--", "__proto__", "constructor"]) {
    for (const step of [0, 1]) assert.equal((await post(text({ key, step }))).status, 422);
  }
  for (const receipt of ["'; DELETE FROM daily_count;--", "' OR 1=1 --' OR 1=1 --' OR 1=1 -"]) assert.deepEqual(await post(text({ receipt })), refused(400, "format"));
  assert.deepEqual(await post(text({ subjects: "國'--" })), refused(422, "subjects"));
  for (const raw of cases.raw) assert.deepEqual(await post(raw), refused(400, "format"), raw);
  assert.equal(rows().length, 0);
  assert.equal(db.raw.prepare("SELECT count(*) AS n FROM sqlite_master WHERE name = 'pending_submissions'").get().n, 1);
});

test("超大內容會停在上限，不論有沒有宣告長度", async () => {
  const { post, rows } = setup({ RATE: openLimiter(99, () => OPEN) });
  assert.deepEqual(await post("x".repeat(2049)), refused(413, "too_large"));
  assert.deepEqual(await post("{}", { headers: { "Content-Length": "999999" } }), refused(413, "too_large"));
  let sent = 0;
  const endless = new ReadableStream({ pull(controller) { sent += 1024; controller.enqueue(new Uint8Array(1024).fill(32)); } });
  assert.deepEqual(await post(endless), refused(413, "too_large"));
  assert.ok(sent < 10240, "沒有繼續讀下去");
  assert.deepEqual(await post(new Uint8Array([0xff, 0xfe])), refused(400, "format"));
  assert.deepEqual(await post("[".repeat(2048)), refused(400, "format"));
  assert.equal(rows().length, 0);
});

test("只接受本站網頁送來的 JSON", async () => {
  const { post, rows } = setup({ RATE: openLimiter(99, () => OPEN) });
  for (const Origin of [null, "null", "https://evil.test", SITE + ".evil.test", "http://site.example.test"]) {
    assert.deepEqual(await post(text(), { headers: { Origin } }), refused(403, "origin"));
  }
  for (const type of [null, "text/plain", "application/x-www-form-urlencoded", "application/json; charset=big5", "application/jsonx"]) {
    assert.deepEqual(await post(text(), { headers: { "Content-Type": type } }), refused(415, "type"));
  }
  for (const method of ["GET", "PUT", "DELETE", "OPTIONS"]) assert.deepEqual(await post(text(), { method }), refused(405, "method"));
  for (const path of ["/api/", "/api/submit/", "/api/admins", "/api/admin/", "/submit/"]) assert.deepEqual(await post(text(), { path }), refused(404, "not_found"));
  assert.equal(rows().length, 0);
  assert.equal((await post(text(), { headers: { "Content-Type": "application/json; charset=UTF-8" } })).status, 200);
});

test("重送同一個編號只有一筆，內容不同則拒收", async () => {
  const { post, rows, db } = setup();
  const n = () => db.raw.prepare("SELECT n FROM daily_count").all().map(row => row.n);
  for (let i = 0; i < 3; i++) assert.equal((await post(text())).status, 200);
  assert.deepEqual(await post(text({ value: 39 })), refused(409, "receipt"));
  // 隔天才重試也一樣
  assert.equal((await post(text(), { now: OPEN + 86400000 })).status, 200);
  assert.deepEqual([rows().length, rows()[0].value, n()], [1, 38, [1]]);
  // 內容相同、編號不同，是另一位考生
  assert.equal((await post(text({ receipt: "1".repeat(32) }))).status, 200);
  assert.deepEqual([rows().length, n()], [2, [2]]);
});

test("同時重送也只有一筆", async () => {
  const { post, rows } = setup();
  const all = await Promise.all(Array.from({ length: 10 }, () => post(text())));
  assert.ok(all.every(r => r.status === 200) && rows().length === 1);
});

test("真人驗證：缺少、失敗、別站或別種用途的權杖都不收", async () => {
  const { post, rows } = setup({ RATE: openLimiter(99, () => OPEN) });
  let called = 0;
  const respond = body => async () => { called++; return Response.json(body); };
  for (const token of [null, "", "x".repeat(2049)]) {
    assert.deepEqual(await post(text(), { headers: { "X-Turnstile-Token": token }, outgoing: respond({ success: true }) }), refused(403, "turnstile"));
  }
  assert.equal(called, 0);
  const good = { success: true, hostname: "site.example.test", action: "submit" };
  for (const body of [{ success: false, "error-codes": ["timeout-or-duplicate"] }, { ...good, hostname: "evil.test" }, { ...good, action: "login" }, { ...good, success: "true" },
    { success: true, hostname: "example.com", "error-codes": [] } /* 官方測試金鑰的回應 */, {}, null]) {
    assert.deepEqual(await post(text(), { outgoing: respond(body) }), refused(403, "turnstile"), JSON.stringify(body));
  }
  for (const outgoing of [async () => { throw new Error("offline"); }, async () => new Response("<html>", { status: 502 }), respond({ success: false, "error-codes": ["invalid-input-secret"] })]) {
    assert.deepEqual(await post(text(), { outgoing }), refused(503, "verify"));
  }
  assert.equal(rows().length, 0);
});

test("核對真人時只送出金鑰和權杖，不附 IP 與回報內容", async () => {
  const { post } = setup();
  let sent;
  await post(text(), { outgoing: async (url, options) => { sent = [url, JSON.parse(options.body)]; return verified(); } });
  assert.deepEqual(sent, ["https://challenges.cloudflare.com/turnstile/v0/siteverify", { secret: "synthetic", response: "token" }]);
});

test("超過頻率先擋下，不讀內容也不查驗證", async () => {
  const { post, rows, env } = setup({ RATE: openLimiter(3, () => OPEN) });
  let called = 0;
  const outgoing = async () => { called++; return verified(); };
  const statuses = [];
  for (let i = 0; i < 5; i++) statuses.push((await post(text({ receipt: String(i).repeat(32) }), { outgoing })).status);
  assert.deepEqual([statuses, called, rows().length], [[200, 200, 200, 429, 429], 3, 3]);
  assert.equal((await post(text({ receipt: "9".repeat(32) }), { headers: { "CF-Connecting-IP": "192.0.2.2" } })).status, 200);
  // 限制器只拿得到加鹽後的代號
  assert.ok([...env.RATE.keys.keys()].every(key => /^[0-9a-f]{32}$/.test(key)));
});

test("來源代號每小時更換、換鹽就不同，IPv6 以整段計算", async () => {
  const salt = "s".repeat(32), hour = 3600000;
  const key = (ip, time = OPEN, s = salt) => sourceKey(ip, s, time);
  assert.equal(await key("192.0.2.1"), await key("192.0.2.1", OPEN + hour - 1));
  assert.notEqual(await key("192.0.2.1"), await key("192.0.2.1", OPEN + hour));
  assert.notEqual(await key("192.0.2.1"), await key("192.0.2.1", OPEN, "t".repeat(32)));
  assert.notEqual(await key("192.0.2.1"), await key("192.0.2.2"));
  assert.equal(await key("2001:db8:1:2::1"), await key("2001:0DB8:1:2:aaaa:bbbb:cccc:dddd"));
  assert.equal(await key("2001:db8::1"), await key("2001:db8:0:0:9::"));
  assert.notEqual(await key("2001:db8:1:2::1"), await key("2001:db8:1:3::1"));
});

test("資料庫出錯時回覆失敗，不留下半筆資料，也不透露原因", async () => {
  const { post, rows, env, db } = setup();
  env.DB = { prepare: db.prepare, batch: async () => { throw new Error("D1_ERROR: secret detail"); } };
  assert.deepEqual(await post(text()), refused(503, "storage"));
  // 第二句才失敗時，第一句的計數也要還原
  env.DB = { prepare: db.prepare, batch: ([first]) => db.batch([first, db.prepare("INSERT INTO missing VALUES (1)")]) };
  assert.deepEqual(await post(text()), refused(503, "storage"));
  assert.equal(db.raw.prepare("SELECT count(*) AS n FROM daily_count").get().n, 0);
  env.DB = db;
  assert.equal((await post(text())).status, 200);
  assert.equal(rows().length, 1);
});

test("每日上限用完就停收，已收下的仍可重送，隔天恢復", async () => {
  const { post, rows, env } = setup({ DAILY_LIMIT: "2" });
  const send = (n, options) => post(text({ receipt: String(n).repeat(32) }), options);
  assert.deepEqual([(await send(1)).status, (await send(2)).status], [200, 200]);
  for (let i = 0; i < 3; i++) assert.deepEqual(await send(3), refused(503, "full"));
  assert.equal((await send(1)).status, 200);
  assert.equal((await send(3, { now: OPEN + 86400000 })).status, 200);
  assert.equal(rows().length, 3);
  env.DAILY_LIMIT = "0";
  assert.deepEqual(await send(4, { now: OPEN + 2 * 86400000 }), refused(503, "full"));
});

test("設定少一項就不收件，不會略過檢查", async () => {
  for (const change of [{ DB: undefined }, { RATE: undefined }, { TURNSTILE_SECRET: "" }, { RATE_SALT: undefined }, { RATE_SALT: "short" }, { ORIGIN: "" }, { ORIGIN: "http://site.example.test" }, { ORIGIN: SITE + "/" }, { DAILY_LIMIT: undefined }, { DAILY_LIMIT: "many" }]) {
    const { post } = setup(change);
    assert.deepEqual(await post(text()), refused(503, "unavailable"), JSON.stringify(change));
  }
  const { post } = setup({ RATE: { limit: async () => { throw new Error("down"); } } });
  assert.deepEqual(await post(text()), refused(500, "unavailable"));
});

test("資料表本身也擋不合格的內容", () => {
  const { db } = setup();
  const good = ["a".repeat(32), 116, "001012", 0, "國", 10, "2027-03-30"];
  const insert = values => db.raw.prepare("INSERT INTO pending_submissions(receipt,year,dept,step,subjects,value,received_on) VALUES(?,?,?,?,?,?,?)").run(...values);
  for (const [i, bad] of [[0, "A".repeat(32)], [0, "a"], [0, null], [1, 115], [2, "abc"], [2, "0".repeat(41)], [3, 21], [3, "x"], [4, ""], [4, "國".repeat(14)], [5, 91], [5, 1.5], [6, "2027-03-30 09:00"]]) {
    assert.throws(() => insert(good.with(i, bad)), String(bad));
  }
  insert(good);
  assert.deepEqual(Object.keys(db.raw.prepare("SELECT * FROM pending_submissions").get()), ["id", "receipt", "year", "dept", "step", "subjects", "value", "received_on", "counted"]);
});

test("滿保存期限就刪除", async () => {
  const { post, rows, db } = setup();
  const day = 86400000;
  await post(text());
  await post(text({ receipt: "2".repeat(32) }), { now: OPEN + 5 * day });
  await purge(db, RULES.official, OPEN + 89 * day);
  assert.equal(rows().length, 2);
  await purge(db, RULES.official, OPEN + 90 * day);
  assert.deepEqual(rows().map(row => row.receipt), ["2".repeat(32)]);
  assert.deepEqual(db.raw.prepare("SELECT day FROM daily_count").all().map(row => row.day), ["2027-04-04"]);
});

// ── 官方最低級分 ─────────────────────────────────────────

test("和 tools/minimums.py 共用的案例：低於最低級分或湊不出來的不收", async () => {
  for (const { steps, tie, fit, not } of cases.minimums) {
    for (const [subjects, value] of fit) assert.ok(fits([[steps, tie]], subjects, value), subjects + value);
    for (const [subjects, value] of not) assert.ok(!fits([[steps, tie]], subjects, value), subjects + value);
  }
  const rules = { ...RULES.provisional, mins: { "001012": [[[["社", 10], ["英", 10], ["國", 15]], 1]] }, none: ["099112"] };
  const { post, rows } = setup({ RATE: openLimiter(99, () => OPEN) });
  const send = fields => post(text({ step: 0, ...fields }), { rules });
  assert.deepEqual(await send({ value: 34 }), refused(422, "minimum"));
  assert.deepEqual(await send({ subjects: "國", value: 14 }), refused(422, "minimum"));
  assert.deepEqual(await send({ key: "099112" }), refused(422, "none"));
  assert.equal(rows().length, 0);
  assert.equal((await send({ value: 35 })).status, 200);
  // 還沒轉錄到的系組照收
  assert.equal((await send({ key: "001082", value: 3, receipt: "3".repeat(32) })).status, 200);
});

test("男女或分組共用代碼時，符合其中一列就收", () => {
  const rows = [[[["國", 12]], 1], [[["國", 9]], 1]];
  assert.ok(fits(rows, "國", 9) && fits(rows, "國", 12) && !fits(rows, "國", 10));
});

// ── 即時清單 ─────────────────────────────────────────────

const at = n => ({ "CF-Connecting-IP": "192.0.2." + n });
const id = n => String(n).padStart(32, "0");
async function get({ env }, now = OPEN, options = {}) {
  const response = await answer(new Request(SITE + (options.path ?? "/api/live"), { method: options.method ?? "GET" }), env, RULES.official, { now, cache: options.cache });
  return { status: response.status, headers: response.headers, body: await response.json() };
}
const flagText = fields => JSON.stringify({ format: "admittrace.flag.v1", year: 116, key: "001012", subjects: "國+英+社", value: 38, reason: "note", ...fields });

test("送出後就出現在清單，回報編號和日期不公開", async () => {
  const all = setup();
  await all.post(text());
  const { status, headers, body } = await get(all);
  assert.deepEqual([status, body], [200, { year: 116, made: OPEN, rows: [["001012", "國+英+社", 38, 1, 0]], held: {} }]);
  assert.equal(headers.get("Cache-Control"), "public, max-age=30");
  assert.ok(!JSON.stringify(body).includes(cases.base.receipt));
});

test("清單最快 30 秒更新一次，沒有變動就不重算", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN) });
  const { post, db, env } = all;
  await post(text());
  await get(all);
  await post(text({ receipt: id(2), value: 39 }), { headers: at(2) });
  assert.equal((await get(all, OPEN + 29999)).body.rows.length, 1);
  const later = await get(all, OPEN + 30000);
  assert.deepEqual(later.body.rows.map(row => row[2]), [39, 38]);
  // 之後沒有新回報，隔很久也不會再掃整張表
  let scans = 0;
  env.DB = { prepare: sql => { scans += /GROUP BY/.test(sql); return db.prepare(sql); }, batch: db.batch };
  assert.equal((await get(all, OPEN + 3600000)).body.made, OPEN + 30000);
  assert.equal(scans, 0);
  // 很多人同時在過期的瞬間讀取，只重算一次
  await post(text({ receipt: id(3), value: 40 }), { headers: at(3) });
  const many = await Promise.all(Array.from({ length: 50 }, () => get(all, OPEN + 7200000)));
  assert.ok(many.every(r => r.status === 200) && scans === 1, String(scans));
});

test("同一個網路同一天重複填同一系組，照收但只算一筆", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN) });
  for (let i = 1; i <= 5; i++) assert.equal((await all.post(text({ receipt: id(i) }))).status, 200);
  assert.equal(all.rows().length, 5);
  assert.deepEqual((await get(all)).body.rows, [["001012", "國+英+社", 38, 1, 0]]);
  await all.post(text({ receipt: id(6) }), { headers: at(9) });
  assert.equal((await get(all, OPEN + 60000)).body.rows[0][3], 2);
  // 換系組不受影響
  await all.post(text({ receipt: id(7), key: "001082", step: 0 }));
  assert.deepEqual((await get(all, OPEN + 120000)).body.rows[0], ["001082", "國+英+社", 38, 1, 0]);
});

test("重複代號不能互相對照，隔天就刪", async () => {
  const salt = "s".repeat(32), key = (...target) => repeatKey("192.0.2.1", salt, OPEN, ...target);
  assert.notEqual(await key("report", "001012"), await key("report", "001022"));
  assert.notEqual(await key("report", "001012"), await repeatKey("192.0.2.1", salt, OPEN + 86400000, "report", "001012"));
  const { post, db } = setup();
  await post(text());
  const left = () => db.raw.prepare("SELECT count(*) AS n FROM seen_sources").get().n;
  await purge(db, RULES.official, OPEN);
  assert.equal(left(), 1);
  await purge(db, RULES.official, OPEN + 86400000);
  assert.equal(left(), 0);
  assert.doesNotMatch(JSON.stringify(db.raw.prepare("SELECT * FROM pending_submissions").all()), /192\.0/);
});

test("開放前、寫錯方法或資料庫壞掉時都有明確回應", async () => {
  const all = setup();
  assert.equal((await get(all, OPEN - 1)).body.error, "closed");
  assert.equal((await get(all, OPEN, { method: "DELETE" })).status, 405);
  all.env.DB = { prepare: all.db.prepare, batch: async () => { throw new Error("secret detail"); } };
  const broken = await get(all);
  assert.deepEqual([broken.status, broken.body, broken.headers.get("Cache-Control")], [503, { error: "storage" }, "no-store"]);
});

test("網址加參數也用同一份快取，錯誤不進快取", async () => {
  const kept = new Map(), all = setup();
  const cache = { match: async key => kept.get(key)?.clone(), put: async (key, response) => { kept.set(key, response); } };
  await get(all, OPEN - 1, { cache });
  assert.equal(kept.size, 0);
  await get(all, OPEN, { cache });
  all.env.DB = { prepare() {}, batch: async () => { throw new Error("不該再查資料庫"); } };
  for (const path of ["/api/live?x=1", "/api/live?x=2"]) assert.equal((await get(all, OPEN, { path, cache })).status, 200);
  assert.equal(kept.size, 1);
});

// ── 檢舉 ─────────────────────────────────────────────────

test("檢舉後標記，三個不同網路檢舉才先隱藏，只留項數", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN) });
  const flag = (n, fields) => all.post(flagText(fields), { path: "/api/flag", headers: at(n), outgoing: flagVerified });
  await all.post(text());
  assert.deepEqual(await flag(1), { status: 200, flagged: true });
  for (let i = 0; i < 5; i++) await flag(1, { reason: "fake" });   // 同一個網路按很多次
  assert.deepEqual((await get(all)).body.rows, [["001012", "國+英+社", 38, 1, 1]]);
  assert.equal(all.db.raw.prepare("SELECT count(*) AS n FROM flags").get().n, 1);
  await flag(2);
  await flag(3);
  assert.deepEqual((await get(all, OPEN + 60000)).body, { year: 116, made: OPEN + 60000, rows: [], held: { "001012": 1 } });
  // 站長決定保留後恢復，之後再多檢舉也壓不掉
  all.db.raw.exec("INSERT INTO decisions VALUES (116, '001012', '國+英+社', 38, 'keep', 'owner', '2027-03-30'); UPDATE changes SET n = n + 1");
  for (const n of [4, 5, 6]) await flag(n);
  assert.deepEqual((await get(all, OPEN + 120000)).body.rows, [["001012", "國+英+社", 38, 1, 0]]);
});

test("三個人壓不掉更多人填的同一個級分", () => {
  const row = { dept: "001012", subjects: "國", value: 12, state: null };
  assert.equal(publicRows([{ ...row, n: 5, flags: 4 }]).rows.length, 1);
  assert.equal(publicRows([{ ...row, n: 5, flags: 5 }]).rows.length, 0);
  assert.equal(publicRows([{ ...row, n: 1, flags: 2 }]).rows.length, 1);
  assert.deepEqual(publicRows([{ ...row, n: 9, flags: 0, state: "remove" }]), { rows: [], held: {} });
});

test("檢舉只能指向已有的回報，格式同樣嚴格", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN) });
  const flag = (body, options) => all.post(body, { path: "/api/flag", outgoing: flagVerified, ...options });
  assert.deepEqual(await flag(flagText()), refused(404, "gone"));
  await all.post(text());
  for (const fields of [{ reason: "其他" }, { reason: "constructor" }, { reason: null }, { format: "admittrace.over.v2" }, { value: "38" }, { extra: 1 }, { reason: undefined }]) {
    assert.deepEqual(await flag(flagText(fields)), refused(400, "format"), JSON.stringify(fields));
  }
  for (const fields of [{ key: "999999" }, { key: "001012' OR 1=1" + "-".repeat(40) }, { subjects: "英+國" }, { value: 46 }, { year: 115 }]) {
    assert.equal((await flag(flagText(fields))).status, 422, JSON.stringify(fields));
  }
  assert.deepEqual(await flag(flagText({ key: "001012'; DROP TABLE flags;--" })), refused(404, "gone"));
  // 填寫用的權杖不能拿來檢舉，反過來也不行
  assert.deepEqual(await flag(flagText(), { outgoing: verified }), refused(403, "turnstile"));
  assert.deepEqual(await all.post(text({ receipt: id(2) }), { outgoing: flagVerified }), refused(403, "turnstile"));
  assert.deepEqual(await flag(flagText(), { now: OPEN - 1 }), refused(403, "closed"));
  assert.deepEqual(await flag(flagText(), { headers: { Origin: "https://evil.test" } }), refused(403, "origin"));
  assert.equal(all.db.raw.prepare("SELECT count(*) AS n FROM flags").get().n, 0);
  assert.equal(checkFlag(flagText(), RULES.official).reason, "note");
});

const jpeg = (n = 40) => "/9j/" + "A".repeat(n);
const kept = db => db.raw.prepare("SELECT dept, image FROM flags WHERE image IS NOT NULL ORDER BY id").all().map(row => row.image.length);

test("檢舉可以附截圖，只收大小合理的 JPEG，公開清單看不到", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN) });
  const flag = (n, fields, options) => all.post(flagText(fields), { path: "/api/flag", headers: at(n), outgoing: flagVerified, ...options });
  await all.post(text());
  for (const image of ["", null, 5, ["/9j/AAAA"], "data:image/jpeg;base64,/9j/AAAA", "iVBORw0KGgoAAAAN", "PHN2ZyBvbmxvYWQ9", "/9j/AAA", "/9j/<img src=x onerror=1>AAA", "/9j/AA==AAAA"]) {
    assert.deepEqual(await flag(1, { image }), refused(400, "image"), String(image));
  }
  assert.deepEqual(await flag(1, { image: jpeg(400000) }), refused(400, "image"));
  assert.deepEqual(await flag(1, { image: jpeg(500000) }), refused(413, "too_large"));
  assert.deepEqual(await flag(1, { images: jpeg() }), refused(400, "format"));
  // 填寫頁的上限不變，也不能夾帶圖片
  assert.deepEqual(await all.post(text({ receipt: id(5), image: jpeg() })), refused(400, "format"));
  assert.deepEqual(await all.post(text({ receipt: id(5), image: jpeg(4000) })), refused(413, "too_large"));
  assert.deepEqual(kept(all.db), []);
  assert.deepEqual(await flag(1, { image: jpeg(399996) }), { status: 200, flagged: true, image: true });
  assert.deepEqual(await flag(1, { image: jpeg() }), { status: 200, flagged: true, image: false });   // 同一個人再送一次不留第二張
  assert.deepEqual(await flag(2), { status: 200, flagged: true });
  assert.deepEqual(kept(all.db), [400000]);
  assert.ok((await get(all, OPEN + 60000)).body.rows.length && !JSON.stringify((await get(all, OPEN + 60000)).body).includes("/9j/"));
});

test("截圖 14 天後清空，檢舉紀錄留著；站長決定過或暫存已滿就不留", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN) }), day = 86400000;
  const flag = (n, now = OPEN) => all.post(flagText({ image: jpeg() }), { path: "/api/flag", headers: at(n), outgoing: flagVerified, now });
  await all.post(text());
  await flag(1);
  await flag(2, OPEN + 3 * day);
  await purge(all.db, RULES.official, OPEN + 13 * day);
  assert.equal(kept(all.db).length, 2);
  await purge(all.db, RULES.official, OPEN + 14 * day);
  assert.equal(kept(all.db).length, 1);
  assert.equal(all.db.raw.prepare("SELECT count(*) AS n FROM flags").get().n, 2);
  all.db.raw.exec("WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM c WHERE n < 800) INSERT INTO flags(year, dept, subjects, value, reason, day, image) SELECT 116, '001022', '國', 1, 'note', '2027-04-01', '/9j/' FROM c");
  assert.equal((await flag(3)).image, false);
  all.db.raw.exec("DELETE FROM flags WHERE dept = '001022'; INSERT INTO decisions VALUES (116, '001012', '國+英+社', 38, 'keep', 'owner', '2027-03-30')");
  assert.equal((await flag(4)).image, false);
});

test("檢舉也有每日上限，並隨保存期限刪除", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN), DAILY_LIMIT: "2" });
  await all.post(text());
  for (let n = 1; n <= 4; n++) await all.post(flagText(), { path: "/api/flag", headers: at(n), outgoing: flagVerified });
  const count = table => all.db.raw.prepare(`SELECT count(*) AS n FROM ${table}`).get().n;
  assert.equal(count("flags"), 2);
  await purge(all.db, RULES.official, OPEN + 90 * 86400000);
  assert.deepEqual(["flags", "flag_count", "pending_submissions", "seen_sources"].map(count), [0, 0, 0, 0]);
  assert.deepEqual(JSON.parse(await live(all.db, RULES.official, OPEN + 90 * 86400000)).rows, []);
});

test("移除過的回報，同一項還有較晚的回報時不會因到期而再出現", async () => {
  const all = setup({ RATE: openLimiter(99, () => OPEN) }), day = 86400000;
  await all.post(text());
  await all.post(text({ receipt: id(2) }), { now: OPEN + 5 * day });
  all.db.raw.exec("INSERT INTO decisions VALUES (116, '001012', '國+英+社', 38, 'remove', 'owner', '2027-03-30')");
  await purge(all.db, RULES.official, OPEN + 91 * day);
  assert.equal(all.rows().length, 1);
  assert.deepEqual((await get(all, OPEN + 91 * day)).body.rows, []);
  await purge(all.db, RULES.official, OPEN + 96 * day);
  assert.equal(all.db.raw.prepare("SELECT count(*) AS n FROM decisions").get().n, 0);
});

test("數百筆同時送出、上千人同時讀取，筆數不多不少", async () => {
  const all = setup({ RATE: openLimiter(20, () => OPEN) });
  const people = Array.from({ length: 400 }, (_, i) => all.post(text({ receipt: id(i), value: 35 + i % 6 }), { headers: { "CF-Connecting-IP": `198.51.${i >> 8}.${i & 255}` } }));
  const readers = Array.from({ length: 1500 }, (_, i) => get(all, OPEN + i * 100));
  assert.ok((await Promise.all(people)).every(r => r.status === 200));
  assert.ok((await Promise.all(readers)).every(r => r.status === 200));
  const { rows } = (await get(all, OPEN + 3600000)).body;
  assert.equal(all.rows().length, 400);
  assert.equal(rows.reduce((sum, row) => sum + row[3], 0), 400);
});

test("部署設定：不留執行紀錄，不開旁路網址，檔案裡沒有金鑰", async () => {
  const toml = await readFile(new URL("../worker/wrangler.toml", import.meta.url), "utf8");
  assert.match(toml, /^workers_dev = false$/m);
  assert.match(toml, /^preview_urls = false$/m);
  assert.match(toml, /\[observability\]\nenabled = false/);
  assert.match(toml, /^required = \["TURNSTILE_SECRET", "RATE_SALT"\]$/m);
  assert.doesNotMatch(toml, /^\s*(TURNSTILE_SECRET|RATE_SALT)\s*=/m);
  const source = await readFile(new URL("../worker/src/submit.js", import.meta.url), "utf8");
  assert.doesNotMatch(source, /console\.|remoteip/);
  assert.equal(published.year, 116);
  assert.ok(published.codes.length > 2000 && published.codes.every(code => /^\d{6}$/.test(code)));
});

test("Pages 標頭：後面的規則要先移除，才不會兩份政策同時生效", () => {
  const rules = "/*\n  A: 1\n  B: x; y: z\n/submit/*\n  ! A\n  A: 2\n";
  assert.deepEqual(Object.fromEntries(pageHeaders(rules, "/")), { a: "1", b: "x; y: z" });
  assert.deepEqual(Object.fromEntries(pageHeaders(rules, "/submit/")), { a: "2", b: "x; y: z" });
});
