// 管理員後台的測試：node tests/check_admin.mjs。站在攻擊者的角度，假設對方讀過全部原始碼，也看過資料庫的內容。
// 用 Node.js 產生的金鑰假裝成手機的 passkey，不連網路、不需安裝套件。
import { strict as assert } from "node:assert";
import { createHash, generateKeyPairSync, randomBytes, sign } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { answer, purge } from "../worker/src/submit.js";
import { IDLE, SESSION, checkName } from "../worker/src/admin.js";
import { openDatabase, openLimiter } from "../worker/dev.mjs";

const NOW = Date.now(), DAY = 86400000, SITE = "https://site.example.test", HOST = "site.example.test";
const RULES = { year: 116, format: "admittrace.over.v2", opens: "2026-01-01T09:00:00+08:00", keepDays: 90, imageDays: 14, boardDays: 365, hiddenDays: 14, codes: ["001012", "002022"], items: {}, mins: { "001012": [[[["國+英", 20]], 1]] } };
const b64 = data => Buffer.from(data).toString("base64url"), sha = data => createHash("sha256").update(data).digest();
const refused = (reply, status, error) => assert.deepEqual([reply.status, reply.error], [status, error]);
const JPEG = "/9j/" + "A".repeat(40);

/** 一台假裝置。change 可以竄改任何一步。 */
function device(kind = "ec", options = {}) {
  const { publicKey, privateKey } = kind === "ec" ? generateKeyPairSync("ec", { namedCurve: "P-256", ...options }) : generateKeyPairSync("rsa", { modulusLength: 2048, ...options });
  const d = { id: b64(randomBytes(32)), alg: kind === "ec" ? -7 : -257, key: b64(publicKey.export({ type: "spki", format: "der" })), privateKey, counter: 0, user: "" };
  const client = (type, challenge, change) => b64(JSON.stringify({ type, challenge: b64(challenge), origin: SITE, crossOrigin: false, ...change }));
  return Object.assign(d, {
    create: (challenge, change) => ({ id: d.id, alg: d.alg, key: d.key, client: client("webauthn.create", challenge, change) }),
    get(challenge, { client: c, host = HOST, flags = 0x1d, counter = d.counter, signature, privateKey: other, ...change } = {}) {
      const text = client("webauthn.get", challenge, c), count = Buffer.alloc(4);
      count.writeUInt32BE(counter);
      const auth = Buffer.concat([sha(host), Buffer.from([flags]), count]);
      return { id: d.id, client: text, auth: b64(auth), signature: signature ?? b64(sign("sha256", Buffer.concat([auth, sha(Buffer.from(text, "base64url"))]), other ?? privateKey)), user: d.user, ...change };
    },
  });
}

function setup(changes = {}) {
  const db = openDatabase(), store = new Map();
  const env = { DB: db, RATE: openLimiter(9999, () => NOW), WIDE_RATE: openLimiter(9999, () => NOW), ALL_RATE: openLimiter(9999, () => NOW), ORIGIN: SITE, DAILY_LIMIT: "5000", BOARD_LIMIT: "1000", TURNSTILE_SECRET: "synthetic", RATE_SALT: "s".repeat(32), ...changes };
  const cache = { match: async k => store.get(k)?.clone(), put: async (k, r) => void store.set(k, r), delete: async k => store.delete(k) };
  const sql = (text, ...values) => db.raw.prepare(text).all(...values).map(row => ({ ...row }));
  async function call(act, fields = {}, { cookie, now = NOW, headers = {}, method = "POST", raw } = {}) {
    const all = { Origin: SITE, "Content-Type": "application/json", "CF-Connecting-IP": "192.0.2.1", ...(cookie && { Cookie: cookie }), ...headers };
    for (const name of Object.keys(all)) if (all[name] === null) delete all[name];
    const response = await answer(new Request(SITE + "/api/admin", { method, headers: all, ...(method === "POST" && { body: raw ?? JSON.stringify({ format: "admittrace.admin.v1", act, ...fields }) }) }), env, RULES, { now, cache });
    assert.equal(response.headers.get("Cache-Control"), "no-store");
    assert.equal(response.headers.get("Access-Control-Allow-Origin"), null);
    return { status: response.status, cookie: response.headers.get("Set-Cookie"), ...await response.json() };
  }
  const get = async (path, now = NOW) => (await answer(new Request(SITE + path), env, RULES, { now })).json();
  /** 站長在自己的電腦上產生邀請、按下確認，和 tools/admin_desk.py 寫的內容相同 */
  function invite(role = "helper", reports = 0, admin = 0, until = NOW + DAY) {
    const token = b64(randomBytes(32));
    sql("INSERT INTO admin_invites VALUES (?, ?, ?, ?, ?)", sha(token).toString("hex"), role, reports, admin, until);
    return token;
  }
  const confirm = d => sql("UPDATE passkeys SET ready = 1 WHERE id = ?", d.id);
  async function register(token, name, d = device(), change) {
    const open = await call("invited", { invite: token });
    if (open.error) return open;
    d.user = open.handle;
    return { ...await call("register", { invite: token, name, ...d.create(open.challenge), ...change }), device: d };
  }
  const login = async (d, change, now = NOW) => call("login", d.get((await call("start", {}, { now })).challenge, change), { now });
  const cookieOf = reply => reply.cookie?.split(";")[0];
  /** 直接準備好一位登入中的管理員 */
  async function member(name, role = "helper", reports = 0, d = device()) {
    const made = await register(invite(role, reports), name, d);
    assert.equal(made.status, 200, made.error);
    confirm(d);
    const cookie = cookieOf(await login(d));
    const act = (name, fields, options) => call(name, fields, { cookie, ...options });
    return Object.assign(act, { cookie, device: d, id: sql("SELECT id FROM admins WHERE name = ?", name)[0].id });
  }
  const post = (body, parent = 0) => sql("INSERT INTO posts(parent, kind, body, owner, day, active) VALUES (?, ?, ?, ?, 'd', 'd') RETURNING id", parent, parent ? "" : "idea", body, randomBytes(32).toString("hex"))[0].id;
  return { env, db, sql, call, get, invite, confirm, register, login, cookieOf, member, post, store };
}

const EVERY = { me: {}, logout: { all: false }, threads: {}, thread: { id: 1 }, answer: { id: 1, text: "好", state: "", upto: 1 }, seen: { id: 1, upto: 1 }, hide: { id: 1 }, show: { id: 1 }, withdraw: { id: 1 },
  reports: {}, images: { dept: "001012", subjects: "國+英", value: 24 }, decide: { dept: "001012", subjects: "國+英", value: 24, state: "keep" }, team: {}, remove: { id: 1 } };

// ── 正常流程 ──
for (const kind of ["ec", "rsa"]) test(`邀請、註冊、確認、登入（${kind}）`, async () => {
  const { invite, register, login, confirm, call, cookieOf, sql } = setup();
  const token = invite("helper", 1), made = await register(token, " 小　明 ", device(kind));
  assert.deepEqual([made.status, made.name, made.role], [200, "小 明", "helper"]);
  assert.match(made.code, /^[0-9A-F]{4}-[0-9A-F]{4}$/);
  // 站長還沒確認之前不能登入
  refused(await login(made.device), 403, "waiting");
  assert.equal(sql("SELECT * FROM admin_sessions").length, 0);
  confirm(made.device);
  const reply = await login(made.device);
  assert.deepEqual([reply.status, reply.name, reply.role, reply.reports], [200, "小 明", "helper", 1]);
  assert.match(reply.cookie, /^__Host-at-admin=[0-9a-f]{96}; Path=\/; Max-Age=43200; HttpOnly; SameSite=Strict; Secure$/);
  assert.deepEqual(await call("me", {}, { cookie: cookieOf(reply) }), { status: 200, cookie: null, account: 1, name: "小 明", role: "helper", reports: 1 });
  assert.deepEqual(sql("SELECT act FROM admin_log ORDER BY id").map(r => r.act), ["register", "login"]);
});

test("替同一位管理員多加一台裝置，暱稱和權限不變", async () => {
  const { member, invite, register, confirm, login, sql } = setup();
  const ming = await member("小明"), phone = device();
  const made = await register(invite("chief", 1, ming.id), "想改名", phone);
  assert.deepEqual([made.status, made.name], [200, "小明"]);
  refused(await login(phone), 403, "waiting");
  confirm(phone);
  const reply = await login(phone);
  assert.deepEqual([reply.name, reply.role, reply.reports], ["小明", "helper", 0]);
  assert.equal(sql("SELECT * FROM admins").length, 1);
});

// ── 資料庫外流 ──
test("資料庫裡沒有任何可以拿去登入的東西", async () => {
  const { db, sql, invite, register, member } = setup();
  const waiting = invite(), used = invite(), made = await register(used, "小華"), ming = await member("小明");
  const dump = JSON.stringify(db.raw.prepare("SELECT name FROM sqlite_master WHERE type = 'table'").all().map(({ name }) => sql(`SELECT * FROM "${name}"`)));
  for (const secret of [waiting, used, ming.cookie.split("=")[1], ming.device.privateKey.export({ format: "jwk" }).d]) assert.ok(!dump.includes(secret));
  assert.ok(dump.includes(made.device.key));   // 只有公開金鑰
  // 沒有信箱、電話、IP、密碼這類欄位
  assert.deepEqual(Object.keys(sql("SELECT * FROM admins")[0]), ["id", "handle", "name", "role", "reports", "state", "day"]);
  assert.doesNotMatch(dump, /192\.0\.2/);
  // 拿資料庫裡的雜湊當憑證或邀請碼也沒有用
  const { call } = setup();
  for (const [table, column] of [["admin_sessions", "token"], ["admin_invites", "token"]]) {
    const hash = sql(`SELECT ${column} AS v FROM ${table}`)[0].v;
    refused(await call("me", {}, { cookie: "__Host-at-admin=" + hash }), 401, "login");
    refused(await call("invited", { invite: hash }), 403, "invite");
    refused(await call("invited", { invite: hash.slice(0, 43) }), 403, "invite");
  }
});

// ── 邀請碼 ──
test("邀請只能用一次，過期、亂猜、同時搶用都不行", async () => {
  const { invite, register, call, sql } = setup();
  const token = invite();
  assert.equal((await register(token, "小明")).status, 200);
  refused(await register(token, "小華"), 403, "invite");
  refused(await call("invited", { invite: invite("helper", 0, 0, NOW) }), 403, "invite");
  for (const bad of ["", "x", b64(randomBytes(32)), "' OR 1=1 --", token + "A", 5, null, [token]]) refused(await call("invited", { invite: bad }), 403, "invite");
  // 兩個人同時拿到同一個連結
  const shared = invite(), people = [device(), device()], open = await call("invited", { invite: shared });
  const replies = await Promise.all(people.map((d, i) => call("register", { invite: shared, name: "搶先" + i, ...d.create(open.challenge) })));
  assert.deepEqual(replies.map(r => r.status).sort(), [200, 403]);
  assert.equal(sql("SELECT * FROM passkeys").length, 2);
  assert.equal(sql("SELECT * FROM admins").length, 2);
});

test("註冊時竄改角色、題目或金鑰都不會成功", async () => {
  const { invite, call, sql } = setup();
  const token = invite(), other = invite(), open = await call("invited", { invite: token }), elsewhere = await call("invited", { invite: other });
  const base = { invite: token, name: "小明" }, d = device();
  refused(await call("register", { ...base, ...d.create(open.challenge), role: "chief" }), 400, "format");
  refused(await call("register", { ...base, ...d.create(elsewhere.challenge) }), 403, "passkey");   // 別張邀請的題目
  refused(await call("register", { ...base, ...d.create((await call("start")).challenge) }), 403, "passkey");
  refused(await call("register", { ...base, ...d.create(open.challenge, { origin: "https://site.example.test.evil.test" }) }), 403, "passkey");
  refused(await call("register", { ...base, ...d.create(open.challenge, { type: "webauthn.get" }) }), 403, "passkey");
  refused(await call("register", { ...base, ...d.create(open.challenge) }, { now: NOW + 6 * 60000 }), 403, "expired");
  for (const [kind, options, alg] of [["ec", { namedCurve: "P-384" }], ["ec", { namedCurve: "secp256k1" }], ["rsa", { modulusLength: 1024 }], ["ec", {}, -257], ["ec", {}, -8], ["ec", {}, "-7"], ["rsa", {}, -7]]) {
    const odd = device(kind, options);
    refused(await call("register", { ...base, ...odd.create(open.challenge), ...(alg !== undefined && { alg }) }), 400, "format");
  }
  for (const id of ["", "short", "a b", "=".repeat(30), 5, "A".repeat(1500)]) refused(await call("register", { ...base, ...d.create(open.challenge), id }), 400, "format");
  assert.deepEqual([sql("SELECT * FROM admins"), sql("SELECT * FROM passkeys")], [[], []]);
  assert.equal(sql("SELECT * FROM admin_invites").length, 2);   // 失敗不會把邀請用掉
});

test("暱稱不能冒充職稱、不能重複、不能藏看不見的字", async () => {
  const { member, invite, register } = setup();
  for (const good of ["小明", "Niansia", "a.b_c", "阿 明", "ｎｉａｎ"]) assert.equal(checkName(good), good.normalize("NFKC"));
  for (const bad of ["", " ", "🙂", "小\u200b明", "\u202e明小", "\u3164", "名".repeat(13), "-小明", "小明-站長", "<b>", "a\nb", "z\u0301\u0301\u0301", "@me"]) assert.throws(() => checkName(bad), /name/, bad);
  for (const bad of ["站長", "站 長", "管理員", "官方客服", "Admin", "ａｄｍｉｎ", "A.d.m.i.n", "系統"]) assert.throws(() => checkName(bad), /reserved/, bad);
  for (const bad of [5, null, "\ud800"]) assert.throws(() => checkName(bad), /format/);
  await member("Ming");
  refused(await register(invite(), "MING"), 422, "taken");
  assert.equal((await register(invite(), "Ming2")).status, 200);
});

// ── 登入 ──
test("偽造的登入一律擋下，也不會留下憑證", async () => {
  const { member, login, call, sql } = setup(), ming = await member("小明"), hua = await member("小華"), d = ming.device;
  const start = async () => (await call("start")).challenge, before = sql("SELECT * FROM admin_sessions").length;
  const stranger = device();
  const attacks = {
    "釣魚網站": { client: { origin: "https://site.examp1e.test" } }, "沒加密的網址": { client: { origin: "http://site.example.test" } }, "被嵌在別的網站": { client: { crossOrigin: true } },
    "被嵌在別的網站（新欄位）": { client: { topOrigin: "https://evil.test" } }, "拿註冊的簽章來登入": { client: { type: "webauthn.create" } }, "別的網站的金鑰": { host: "evil.test" },
    "沒有驗指紋或 PIN": { flags: 0x01 }, "沒有人在場": { flags: 0x04 }, "別人的私鑰": { privateKey: stranger.privateKey }, "空的簽章": { signature: "AA" }, "簽章全是零": { signature: b64(Buffer.from([0x30, 6, 2, 1, 0, 2, 1, 0])) },
    "冒用別人的編號": { id: hua.device.id }, "不存在的編號": { id: stranger.id }, "帳號代號對不上": { user: hua.device.user },
  };
  for (const [name, change] of Object.entries(attacks)) assert.deepEqual(await login(d, change), { status: 403, cookie: null, error: "passkey" }, name);
  // 簽名之後再改內容
  const signed = d.get(await start()), flip = (text, at) => { const raw = Buffer.from(text, "base64url"); raw[at] ^= 1; return b64(raw); };
  for (const change of [{ auth: flip(signed.auth, 36) }, { signature: flip(signed.signature, 40) }, { auth: signed.auth.slice(0, 40) }]) assert.equal((await call("login", { ...signed, ...change })).status, 403);
  // DER 的各種畸形寫法
  const der = Buffer.from(signed.signature, "base64url");
  for (const raw of [Buffer.concat([der, Buffer.from([0])]), der.subarray(0, -1), Buffer.concat([Buffer.from([0x31]), der.subarray(1)]), Buffer.from([0x30, 0]), Buffer.from([0x30, 4, 2, 200, 1, 1]), Buffer.alloc(64)]) {
    refused(await call("login", { ...signed, signature: b64(raw) }), 403, "passkey");
  }
  assert.equal(sql("SELECT * FROM admin_sessions").length, before);
  assert.equal((await call("login", signed)).status, 200);   // 沒動過的才會過
});

test("題目是伺服器出的，不能自己編、過期或重複使用", async () => {
  const { member, call, sql } = setup(), { device: d } = await member("小明"), issued = (await call("start")).challenge;
  const [nonce, until, mark] = issued.split(".");
  for (const forged of ["x", `${nonce}.${until}.${"0".repeat(32)}`, `${nonce}.${Number(until) + DAY}.${mark}`, `${"0".repeat(32)}.${until}.${mark}`, issued + " ", ""]) {
    assert.ok([400, 403].includes((await call("login", d.get(forged))).status), forged);
  }
  refused(await call("login", d.get(issued), { now: Number(until) + 1 }), 403, "expired");
  // 攔截到一次完整的登入，再送一次
  const captured = d.get(issued);
  assert.equal((await call("login", captured)).status, 200);
  refused(await call("login", captured), 403, "passkey");
  const again = d.get((await call("start")).challenge);
  const replies = await Promise.all([1, 2, 3].map(() => call("login", again)));
  assert.deepEqual(replies.map(r => r.status).sort(), [200, 403, 403]);
  // 換一把鹽（別的網站）出的題目
  const other = setup({ RATE_SALT: "t".repeat(32) });
  refused(await call("login", d.get((await other.call("start")).challenge)), 403, "passkey");
  // 只問題目不會寫進資料庫，塞不滿
  const rows = () => sql("SELECT * FROM admin_challenges").length, n = rows();
  for (let i = 0; i < 20; i++) await call("start");
  assert.equal(rows(), n);
});

test("會計次的金鑰被複製時會發現", async () => {
  const { member, login } = setup(), { device: d } = await member("小明");
  assert.equal((await login(d, { counter: 5 })).status, 200);
  for (const counter of [5, 4, 0]) refused(await login(d, { counter }), 403, "passkey");
  assert.equal((await login(d, { counter: 6 })).status, 200);
});

// ── 登入後 ──
test("憑證會過期，登出、移除裝置或移除管理員後立刻失效", async () => {
  const { member, call, sql, login, cookieOf } = setup();
  const ming = await member("小明"), me = (cookie, now = NOW) => call("me", {}, { cookie, now });
  // 一直有在用，最多 12 小時
  let now = NOW;
  while (now + IDLE / 2 < NOW + SESSION) assert.equal((await me(ming.cookie, now += IDLE / 2)).status, 200);
  refused(await me(ming.cookie, NOW + SESSION), 401, "login");
  // 閒置 2 小時
  const idle = cookieOf(await login(ming.device));
  refused(await me(idle, NOW + IDLE), 401, "login");
  // 登出後，偷存下來的憑證不能再用
  const out = cookieOf(await login(ming.device)), rest = cookieOf(await login(ming.device));
  const reply = await call("logout", { all: false }, { cookie: out });
  assert.match(reply.cookie, /^__Host-at-admin=; Path=\/; Max-Age=0;/);
  refused(await me(out), 401, "login");
  assert.equal((await me(rest)).status, 200);
  await call("logout", { all: true }, { cookie: rest });
  assert.equal(sql("SELECT * FROM admin_sessions").length, 0);
  // 站長撤銷裝置
  const lost = cookieOf(await login(ming.device));
  sql("UPDATE passkeys SET ready = 0 WHERE id = ?", ming.device.id);
  refused(await me(lost), 401, "login");
  // 就算憑證和裝置都還沒刪，停用的人也進不來
  sql("UPDATE passkeys SET ready = 1 WHERE id = ?", ming.device.id);
  const off = cookieOf(await login(ming.device));
  sql("UPDATE admins SET state = 'off'");
  refused(await me(off), 401, "login");
});

test("憑證的格式不對、重複或名稱不對都不算登入", async () => {
  const { member, call } = setup(), { cookie } = await member("小明"), value = cookie.split("=")[1];
  for (const bad of ["", "at-admin=" + value, "__Host-at-admin=", cookie + "0", cookie.slice(0, -1), cookie.slice(0, -32), cookie.replace(/.{32}$/, "0".repeat(32)), cookie.toUpperCase(), `${cookie}; ${cookie}`, `__Host-at-admin=${"0".repeat(64)}; ${cookie}`, "__Host-at-admin=' OR 1=1", "x__Host-at-admin=" + value]) {
    refused(await call("me", {}, { headers: { Cookie: bad } }), 401, "login");
  }
  assert.equal((await call("me", {}, { headers: { Cookie: `theme=dark; ${cookie}` } })).status, 200);
});

test("別的網站不能借用已登入的瀏覽器", async () => {
  const { member, post, sql } = setup(), chief = await member("年", "chief");
  post("留言");
  for (const headers of [{ Origin: "https://evil.test" }, { Origin: null }, { Origin: "null" }, { Origin: SITE + ".evil.test" }]) refused(await chief("hide", { id: 1 }, { headers }), 403, "origin");
  for (const type of [null, "text/plain", "application/x-www-form-urlencoded", "multipart/form-data"]) refused(await chief("hide", { id: 1 }, { headers: { "Content-Type": type } }), 415, "type");
  for (const method of ["GET", "PUT", "DELETE", "OPTIONS"]) refused(await chief("me", {}, { method }), 405, "method");
  assert.equal(sql("SELECT hidden_on FROM posts")[0].hidden_on, "");
});

// ── 權限 ──
test("沒登入什麼都不能做，權限不夠也不行，而且完全不動資料", async () => {
  const { member, call, post, sql } = setup();
  post("留言");
  const plain = await member("小明"), snapshot = () => JSON.stringify([sql("SELECT * FROM posts"), sql("SELECT * FROM admins"), sql("SELECT * FROM decisions"), sql("SELECT * FROM admin_log")]), before = snapshot();
  for (const [act, fields] of Object.entries(EVERY)) refused(await call(act, fields), 401, "login");
  for (const act of ["reports", "images", "decide", "team", "remove"]) refused(await plain(act, EVERY[act]), 403, "denied");
  assert.equal(snapshot(), before);
  const trusted = await member("小華", "helper", 1);
  assert.deepEqual((await trusted("reports")).items, []);
  for (const act of ["team", "remove"]) refused(await trusted(act, EVERY[act]), 403, "denied");
  // 站長降低權限後，下一個動作就生效，不必等重新登入
  sql("UPDATE admins SET reports = 0 WHERE name = '小華'");
  refused(await trusted("reports"), 403, "denied");
});

test("舊管理功能不會發邀請、核准裝置、升權或新增第二位站長", async () => {
  const source = readFileSync(new URL("../worker/src/admin.js", import.meta.url), "utf8");
  assert.doesNotMatch(source, /INSERT INTO admin_invites|SET ready|SET role|SET reports|role = excluded|UPDATE admin_log|DROP |UPDATE admins SET (?!state = 'off' WHERE id = \?1 AND role = 'helper')/);
  assert.equal(source.match(/INSERT INTO admins/g).length, 1);
  const { member, sql } = setup(), chief = await member("年", "chief", 1), ming = await member("小明");
  for (const [act, fields] of Object.entries(EVERY)) if (!["remove", "logout"].includes(act)) await chief(act, fields);
  assert.deepEqual(sql("SELECT name, role, reports, state FROM admins"), [{ name: "年", role: "chief", reports: 1, state: "active" }, { name: "小明", role: "helper", reports: 0, state: "active" }]);
  assert.equal(sql("SELECT * FROM admin_invites").length, 0);
  // 資料庫本身也只准有一位站長
  assert.throws(() => sql("UPDATE admins SET role = 'chief' WHERE id = ?", ming.id), /UNIQUE/);
});

test("站長可以移除管理員，對方立刻被登出，也不能移除自己", async () => {
  const { member, get, post, sql, login } = setup(), chief = await member("年", "chief"), ming = await member("小明");
  post("留言");
  await ming("answer", { id: 1, text: "我回的", state: "", upto: 1 });
  assert.deepEqual((await get("/api/board/1")).posts.map(p => [p.name, p.role]), [["", ""], ["小明", "helper"]]);
  refused(await chief("remove", { id: chief.id }), 404, "gone");
  assert.equal((await chief("remove", { id: ming.id })).status, 200);
  refused(await ming("me"), 401, "login");
  refused(await login(ming.device), 403, "passkey");
  assert.equal(sql("SELECT * FROM passkeys WHERE admin = ?", ming.id).length, 0);
  // 回覆還在，但不再公開暱稱
  assert.deepEqual((await get("/api/board/1")).posts.map(p => [p.text, p.name, p.role]), [["留言", "", ""], ["我回的", "", "helper"]]);
  const team = await chief("team");
  assert.deepEqual(team.people.map(p => [p.name, p.devices, p.sessions]), [["年", 1, 1]]);
  assert.deepEqual([team.log[0].act, team.log[0].target, team.log[0].name], ["remove-admin", String(ming.id), "年"]);
});

// ── 留言板 ──
test("回覆會公開暱稱和身分，身分由伺服器決定", async () => {
  const { member, get, post, sql } = setup(), chief = await member("Niansia", "chief"), ming = await member("小明");
  post("建議");
  post("第二則", 1);
  assert.deepEqual((await ming("threads")).threads.map(t => [t.id, t.fresh, t.flagged, t.replies]), [[1, 1, 0, 1]]);
  assert.equal((await ming("answer", { id: 1, text: "收到\u202e，在做了 '); DROP TABLE posts;--", state: "doing", upto: 2 })).status, 200);
  assert.equal((await ming("answer", { id: 1, text: "收到\u202e，在做了 '); DROP TABLE posts;--", state: "doing", upto: 2 })).status, 200);   // 重送
  await chief("answer", { id: 1, text: "上線了 https://a.example", state: "done", upto: 3 });
  const { posts } = await get("/api/board/1");
  assert.deepEqual(posts.map(p => [p.text, p.staff, p.name, p.role]), [["建議", 0, "", ""], ["第二則", 0, "", ""], ["收到，在做了 '); DROP TABLE posts;--", 1, "小明", "helper"], ["上線了 https://a.example", 1, "Niansia", "chief"]]);
  assert.equal(posts[0].state, "done");
  assert.deepEqual((await ming("threads")).threads.map(t => [t.fresh, t.replies]), [[0, 3]]);
  // 公開的內容沒有管理員編號、代號或檢舉份量
  assert.deepEqual(Object.keys(posts[2]).sort(), ["author", "day", "gone", "id", "kind", "likes", "name", "parent", "role", "staff", "state", "text"]);
  // 不能指定用誰的名字，也不能偽造多出來的欄位
  refused(await ming("answer", { id: 1, text: "x", state: "", upto: 1, name: "Niansia" }), 400, "format");
  // 收回只能收自己的，站長都可以
  refused(await ming("withdraw", { id: 4 }), 404, "gone");
  assert.equal((await chief("withdraw", { id: 3 })).status, 200);
  refused(await chief("withdraw", { id: 2 }), 404, "gone");   // 考生的留言不能用收回刪掉
  assert.deepEqual(sql("SELECT act, target FROM admin_log WHERE act NOT IN ('login', 'register') ORDER BY id").map(r => [r.act, r.target]), [["answer", "1 doing"], ["answer", "1 doing"], ["answer", "1 done"], ["withdraw", "3"]]);
});

test("隱藏、恢復都留紀錄，被檢舉的排前面", async () => {
  const { member, get, post, sql, store } = setup(), ming = await member("小明");
  for (let i = 1; i <= 3; i++) post("第" + i);
  await ming("seen", { id: 2, upto: 2 });
  await ming("seen", { id: 3, upto: 3 });
  assert.deepEqual((await ming("threads")).threads.map(t => t.id), [1, 3, 2]);
  sql("INSERT INTO board_flags(post, reason, day) VALUES (2, 'private', 'd'), (2, 'private', 'd')");
  sql("UPDATE posts SET weight = 4 WHERE id = 2");
  const { threads } = await ming("threads");
  assert.deepEqual(threads.map(t => [t.id, t.flagged, t.shown]), [[2, 1, 0], [1, 0, 1], [3, 0, 1]]);
  const [held] = (await ming("thread", { id: 2 })).posts;
  assert.deepEqual([held.held, held.hidden, held.flags], [1, 0, "private,private"]);
  assert.equal((await ming("show", { id: 2 })).status, 200);
  assert.equal((await get("/api/board/2")).posts.length, 1);
  store.set(SITE + "/api/board/2", new Response("{}"));
  assert.equal((await ming("hide", { id: 2 })).status, 200);
  assert.ok(!store.has(SITE + "/api/board/2"));   // 快取馬上丟掉，露出個資的留言不會多留 30 秒
  assert.equal((await get("/api/board/2")).error, "gone");
  refused(await ming("hide", { id: 2 }), 404, "gone");
  refused(await ming("thread", { id: 99 }), 404, "gone");
  assert.deepEqual(sql("SELECT act, target FROM admin_log WHERE act IN ('show', 'hide') ORDER BY id").map(r => [r.act, r.target]), [["show", "2"], ["hide", "2"]]);
});

// ── 檢舉與截圖 ──
test("截圖只給有權限的人，看過有紀錄，決定後刪除", async () => {
  const { member, sql, get } = setup(), hua = await member("小華", "helper", 1);
  for (const [i, [dept, value]] of [["001012", 24], ["001012", 15], ["002022", 40]].entries()) sql("INSERT INTO pending_submissions(receipt, year, dept, step, subjects, value, received_on) VALUES (?, 116, ?, 0, '國+英', ?, '2026-12-30')", String(i).repeat(32), dept, value);
  sql("INSERT INTO flags(year, dept, subjects, value, reason, day, image) VALUES (116, '001012', '國+英', 24, 'fake', 'd', ?), (116, '001012', '國+英', 24, 'note', 'd', NULL)", JPEG);
  const { items } = await hua("reports");
  assert.deepEqual(items, [{ dept: "001012", subjects: "國+英", value: 24, n: 1, state: null, flags: "fake,note", images: 1, official: [[[["國+英", 20]], 1]], none: false, others: [["國+英", 15, 1, ""]] }]);
  assert.ok(!JSON.stringify(items).includes(JPEG));   // 清單不夾帶截圖
  const target = { dept: "001012", subjects: "國+英", value: 24 };
  assert.deepEqual((await hua("images", target)).images, [{ reason: "fake", image: JPEG }]);
  assert.equal((await hua("decide", { ...target, state: "remove" })).status, 200);
  assert.deepEqual([sql("SELECT image FROM flags WHERE image IS NOT NULL"), (await hua("reports")).items], [[], []]);
  assert.deepEqual((await get("/api/live")).rows.map(r => r[2]), [40, 15]);
  refused(await hua("decide", { ...target, value: 90, state: "keep" }), 404, "gone");
  assert.deepEqual(sql("SELECT act, target FROM admin_log WHERE act NOT IN ('login', 'register') ORDER BY id").map(r => [r.act, r.target]), [["images", "001012 國+英 24"], ["remove", "001012 國+英 24"]]);
});

// ── 壞輸入 ──
test("奇怪的內容都退回，不會寫進資料庫也不會出錯", async () => {
  const { member, post, sql, env } = setup(), chief = await member("年", "chief", 1);
  post("留言");
  const before = JSON.stringify(sql("SELECT * FROM posts"));
  const odd = [["hide", { id: "1" }], ["hide", { id: "1 OR 1=1" }], ["hide", { id: 0 }], ["hide", { id: -1 }], ["hide", { id: 1.5 }], ["hide", { id: null }], ["hide", { id: [1] }], ["hide", {}], ["hide", { id: 1, more: 1 }],
    ["answer", { id: 1, text: 5, state: "", upto: 1 }], ["answer", { id: 1, text: "x", state: "done'--", upto: 1 }], ["answer", { id: 1, text: "x", state: ["done"], upto: 1 }], ["answer", { id: 1, text: "x", state: "", upto: "9" }],
    ["decide", { dept: "001012'--", subjects: "國", value: 1, state: "keep" }], ["decide", { dept: "001012", subjects: "國 OR", value: 1, state: "keep" }], ["decide", { dept: "001012", subjects: "國", value: "1", state: "keep" }], ["decide", { dept: "001012", subjects: "國", value: 1, state: "drop" }],
    ["logout", { all: 1 }], ["constructor", {}], ["__proto__", {}], ["toString", {}], ["nothing", {}]];
  for (const [act, fields] of odd) refused(await chief(act, fields), 400, "format");
  refused(await chief("answer", { id: 1, text: "字".repeat(1001), state: "", upto: 1 }), 422, "long");
  refused(await chief("answer", { id: 1, text: "字".repeat(5000), state: "", upto: 1 }), 413, "too_large");
  for (const raw of ["", "{", "[]", "null", '{"act":"me"}', '{"format":"admittrace.admin.v1", "act":"me"}', '{"format":"admittrace.admin.v1","act":"me","act":"team"}', '{"format":"admittrace.board.v1","act":"me"}']) refused(await chief("", {}, { raw }), 400, "format");
  assert.equal(JSON.stringify(sql("SELECT * FROM posts")), before);
  // 資料庫出錯時不透露原因
  env.DB = { ...env.DB, batch: async () => { throw new Error("D1_ERROR: secret detail"); } };
  assert.deepEqual(await chief("threads"), { status: 503, cookie: null, error: "storage" });
});

test("一直試會被擋，少設定時整個後台關閉", async () => {
  const tries = setup({ RATE: openLimiter(20, () => NOW) });
  for (let i = 0; i < 20; i++) assert.equal((await tries.call("start")).status, 200);
  refused(await tries.call("start"), 429, "rate");
  refused(await tries.call("invited", { invite: "x" }), 429, "rate");
  const busy = setup({ WIDE_RATE: openLimiter(3, () => NOW) });
  for (let i = 0; i < 3; i++) await busy.call("me");
  refused(await busy.call("me"), 429, "rate");
  for (const missing of [{ WIDE_RATE: undefined }, { ALL_RATE: undefined }, { RATE: undefined }, { RATE_SALT: "short" }, { ORIGIN: "" }]) refused(await setup(missing).call("start", {}, {}), 503, "unavailable");
});

// ── 紀錄與清理 ──
test("操作紀錄改不掉也刪不掉，滿一年才清", async () => {
  const { member, sql, env } = setup();
  await member("小明");
  const day = n => new Date(NOW + n * DAY + 8 * 3600000).toISOString().slice(0, 10);
  assert.throws(() => sql("UPDATE admin_log SET admin = 9"), /admin_log/);
  assert.throws(() => sql("DELETE FROM admin_log"), /admin_log/);
  sql("INSERT INTO admin_log(at, admin, act, target) VALUES (?, 1, 'hide', '1')", NOW - 366 * DAY);
  sql("INSERT INTO admin_invites VALUES (?, 'helper', 0, 0, ?)", "a".repeat(64), NOW);
  sql("INSERT INTO admins(handle, name, role, day) VALUES (?, '沒確認', 'helper', ?)", "b".repeat(32), day(-8));
  sql("INSERT INTO passkeys(id, admin, alg, key, code, day) VALUES (?, 2, -7, 'k', 'AAAA-AAAA', ?)", "c".repeat(20), day(-8));
  await purge(env.DB, RULES, NOW);
  assert.deepEqual(sql("SELECT act FROM admin_log ORDER BY id").map(r => r.act), ["register", "login"]);
  assert.deepEqual([sql("SELECT * FROM admin_invites").length, sql("SELECT name FROM admins"), sql("SELECT * FROM passkeys").length, sql("SELECT * FROM admin_sessions").length], [0, [{ name: "小明" }], 1, 1]);
  await purge(env.DB, RULES, NOW + SESSION);
  assert.equal(sql("SELECT * FROM admin_sessions").length, 0);
  await purge(env.DB, RULES, NOW + 400 * DAY);   // 時鐘不準也不會誤刪或讓整批清理失敗
  assert.equal(sql("SELECT * FROM admin_log").length, 2);
});

// 網頁邀請使用獨立的測試資料庫，沿用上面的虛擬通行金鑰。
async function issue(chief, kind = "helper", id = 0, reports = false) {
  const options = { kind, id, reports };
  const ready = await chief("authorize", options);
  assert.equal(ready.status, 200, ready.error);
  const proof = chief.device.get(ready.challenge);
  const made = await chief("issue", { ...options, proof });
  assert.equal(made.status, 200, made.error);
  assert.match(made.code, /^\d{8}$/);
  assert.equal(made.until, NOW + DAY);
  const invite = new URL(made.link).hash.slice("#join=".length);
  assert.equal(made.link, SITE + "/admin/?openExternalBrowser=1#join=" + invite);
  return { id: made.id, invite, code: made.code, proof };
}
const secretValue = () => b64(randomBytes(32));
const fields = ({ invite, code }, name = "小喬", secret = secretValue()) => ({ invite, code, name, secret });

test("網頁邀請綁定同一次站長登入和指定權限，確認只生效一次", async () => {
  const { member, call, sql, login, cookieOf } = setup();
  const chief = await member("年", "chief"), helper = await member("小喬", "helper", 1);
  const options = { kind: "helper", id: 0, reports: false };
  for (const [act, args] of [["authorize", options], ["issue", { ...options, proof: {} }], ["cancel", { id: 1 }]]) {
    refused(await call(act, args), 401, "login");
    refused(await helper(act, args), 403, "denied");
  }
  const fresh = await chief("authorize", options), proof = chief.device.get(fresh.challenge);
  const again = cookieOf(await login(chief.device));
  refused(await call("issue", { ...options, proof }, { cookie: again }), 403, "passkey");
  refused(await chief("issue", { ...options, reports: true, proof }), 403, "passkey");
  assert.equal(sql("SELECT COUNT(*) AS n FROM team_invites")[0].n, 0);
  const invitation = await issue(chief);
  refused(await chief("issue", { ...options, proof: invitation.proof }), 403, "denied");
  assert.equal((await chief("team")).invites.length, 1);
  refused(await chief("authorize", { kind: "reset", id: chief.id, reports: false }), 400, "format");
  const post = await chief("threads", {}, { headers: { "X-Admin-Account": String(helper.id) } });
  refused(post, 401, "login");
});

test("新舊邀請獨立，網頁邀請單次、到期與個別取消，啟用碼錯五次須重發", async () => {
  const { member, call, sql, env } = setup(), chief = await member("年", "chief");
  const first = await issue(chief), second = await issue(chief), last = await issue(chief, "helper", 0, true);
  refused(await call("invited", { invite: first.invite }), 403, "invite");
  refused(await call("joining", { invite: first.invite }, { now: NOW + DAY }), 403, "invite");
  assert.equal((await chief("cancel", { id: first.id })).status, 200);
  refused(await call("activate", fields(first)), 403, "invite");
  const wrong = second.code === "00000000" ? "00000001" : "00000000";
  for (let n = 0; n < 5; n++) refused(await call("activate", { ...fields(second), code: wrong }), 403, "activation");
  refused(await call("activate", fields(second)), 403, "invite");
  assert.deepEqual((await chief("team")).invites.map(i => i.id), [last.id]);
  refused(await call("activate", fields(last, "年")), 422, "taken");
  const result = await Promise.all([call("activate", fields(last)), call("activate", fields(last, "惠君"))]);
  assert.deepEqual(result.map(x => x.status).sort(), [200, 403]);
  const one = result.find(x => x.status === 200);
  assert.equal(one.reports, 1);
  assert.equal(one.role, "helper");
  assert.equal(sql("SELECT COUNT(*) AS n FROM admins")[0].n, 2);
  await purge(env.DB, RULES, NOW + 2 * DAY);
  assert.deepEqual(sql("SELECT id FROM team_invites"), []);
  assert.equal(sql("SELECT COUNT(*) AS n FROM admin_passwords")[0].n, 1);
});

test("只儲存驗證值，登入憑證有期限，密碼錯誤暫停 15 分鐘，移除同步收回權限", async () => {
  const { member, call, sql, cookieOf } = setup(), chief = await member("年", "chief");
  const invite = await issue(chief), record = fields(invite);
  const opened = await call("joining", { invite: invite.invite });
  const checkPrivacy = data => {
    for (const part of [record.invite, record.secret]) assert.ok(!JSON.stringify(data).includes(part));
    assert.ok(!JSON.stringify(data).includes(JSON.stringify(record.code)));
  };
  checkPrivacy(opened);
  checkPrivacy((await chief("team")).invites);
  checkPrivacy(sql("SELECT * FROM team_invites"));
  const joined = await call("activate", record), cookie = cookieOf(joined);
  assert.equal(joined.status, 200);
  assert.equal(joined.reports, 0);
  assert.equal((await call("me", {}, { cookie })).account, joined.account);
  const state = sql("SELECT * FROM admin_passwords");
  checkPrivacy(state);
  checkPrivacy(await chief("team"));
  checkPrivacy(sql("SELECT * FROM admin_log"));
  checkPrivacy(sql("SELECT * FROM admin_sessions"));
  assert.equal(state[0].verifier.length, 64);
  assert.equal(state[0].salt, opened.salt);
  assert.notEqual(state[0].verifier, Buffer.from(record.secret, "base64url").toString("hex"));
  assert.equal((await call("salt", { name: record.name })).salt, opened.salt);
  const valid = { name: record.name, secret: record.secret };
  refused(await call("password", { ...valid, name: "年" }), 403, "credentials");
  refused(await call("team", {}, { cookie }), 403, "denied");
  refused(await call("me", {}, { cookie, now: NOW + IDLE }), 401, "login");
  for (let i = 0; i < 5; i++) refused(await call("password", { ...valid, secret: secretValue() }), 403, "credentials");
  refused(await call("password", valid, { now: NOW + 899999 }), 403, "credentials");
  const next = await call("password", valid, { now: NOW + 900000 });
  assert.equal(next.status, 200);
  const reset = await issue(chief, "reset", joined.account);
  assert.equal((await chief("remove", { id: joined.account })).status, 200);
  refused(await call("joining", { invite: reset.invite }), 403, "invite");
  refused(await call("me", {}, { cookie: cookieOf(next), now: NOW + 900001 }), 401, "login");
  refused(await call("password", valid), 403, "credentials");
  assert.deepEqual(sql("SELECT * FROM admin_passwords"), []);
});

test("重設新連結取代舊連結，完成後只中止密碼登入，保留通行金鑰", async () => {
  const { member, call, cookieOf, sql } = setup();
  const chief = await member("年", "chief"), old = await member("惠君", "helper", 1);
  const first = await issue(chief, "reset", old.id), args = fields(first, "惠君");
  const account = await call("activate", args);
  assert.equal(account.account, old.id);
  const pending = await issue(chief, "reset", old.id), current = await issue(chief, "reset", old.id);
  refused(await call("joining", { invite: pending.invite }), 403, "invite");
  refused(await call("activate", fields(current, "新名字")), 403, "invite");
  assert.equal((await call("me", {}, { cookie: cookieOf(account) })).status, 200);
  const changed = await call("activate", fields(current, "惠君"));
  assert.equal(changed.reports, 1);
  refused(await call("me", {}, { cookie: cookieOf(account) }), 401, "login");
  refused(await call("password", { name: "惠君", secret: args.secret }), 403, "credentials");
  assert.equal((await old("me")).status, 200);
  assert.equal((await chief("me")).status, 200);
  assert.equal(sql("SELECT COUNT(*) AS n FROM passkeys")[0].n, 2);
});
