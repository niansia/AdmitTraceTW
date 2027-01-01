// 留言板收件端測試：node tests/check_board.mjs。全部用合成資料和內建 SQLite，不連網路、不需安裝套件。
import { strict as assert } from "node:assert";
import { test } from "node:test";
import { answer, purge } from "../worker/src/submit.js";
import { checkBoard, tidy } from "../worker/src/board.js";
import { openDatabase, openLimiter } from "../worker/dev.mjs";
import published from "../worker/src/rules.js";

const RULES = { year: 116, opens: "2027-03-30T09:00:00+08:00", keepDays: 90, imageDays: 14, boardDays: 365, hiddenDays: 14, codes: [] };
const NOW = Date.parse("2026-12-30T12:00:00+08:00"), DAY = 86400000, SITE = "https://site.example.test";
const key = n => n.toString(16).padStart(32, "0");
const post = fields => ({ format: "admittrace.board.v1", act: "post", parent: 0, kind: "idea", text: "希望可以比較兩個系", key: key(1), ...fields });

function setup(changes = {}) {
  const db = openDatabase(), store = new Map(), asked = [];
  const env = { DB: db, RATE: openLimiter(20, () => NOW), WIDE_RATE: openLimiter(120, () => NOW), ALL_RATE: openLimiter(600, () => NOW), ORIGIN: SITE, DAILY_LIMIT: "5000", BOARD_LIMIT: "1000", TURNSTILE_SECRET: "synthetic", RATE_SALT: "s".repeat(32), ...changes };
  const cache = { match: async k => store.get(k)?.clone(), put: async (k, r) => void store.set(k, r), delete: async k => store.delete(k) };
  const outgoing = async () => { asked.push(1); return Response.json({ success: true, hostname: "site.example.test", action: "board" }); };
  async function call(path, options = {}, now = NOW, extra = {}) {
    const response = await answer(new Request(SITE + path, options), env, RULES, { now, outgoing, ...extra });
    assert.match(response.headers.get("Content-Type"), /^application\/json/);
    assert.equal(response.headers.get("X-Content-Type-Options"), "nosniff");
    const reply = await response.json();
    // 金鑰的雜湊、檢舉份量這些內部欄位任何回應都不能有
    assert.doesNotMatch(JSON.stringify(reply), /"(owner|weight|cleared|hidden_on|handled|tag)"/);
    return { status: response.status, headers: response.headers, ...reply };
  }
  const send = (body, from = 1, { now = NOW, headers = {}, ...extra } = {}) => {
    const all = { Origin: SITE, "Content-Type": "application/json", "X-Turnstile-Token": "token", "CF-Connecting-IP": "192.0.2." + from, ...headers };
    for (const name of Object.keys(all)) if (all[name] === null) delete all[name];
    return call("/api/board", { method: "POST", headers: all, body: typeof body === "string" ? body : JSON.stringify(body) }, now, extra);
  };
  const act = (name, id, from, fields = {}, options) => send({ format: "admittrace.board.v1", act: name, id, ...fields }, from, options);
  const sql = (text, ...values) => db.raw.prepare(text).all(...values).map(row => ({ ...row }));
  return { env, db, call, send, act, sql, cache, store, asked, get: (path = "", now = NOW, extra) => call("/api/board" + path, {}, now, extra) };
}
const refused = (reply, status, error) => assert.deepEqual([reply.status, reply.error], [status, error]);
const free = () => ({ RATE: openLimiter(9999, () => NOW) });

test("留言馬上公開，全年都收，資料庫只存內容和日期", async () => {
  const { send, get, sql } = setup();
  const made = await send(post());
  assert.deepEqual([made.status, made.post], [200, { id: 1, parent: 0, kind: "idea", text: "希望可以比較兩個系", day: "2026-12-30", author: 0 }]);
  const { posts, more, headers } = await get();
  assert.deepEqual(posts, [{ id: 1, kind: "idea", text: "希望可以比較兩個系", day: "2026-12-30", state: "", likes: 0, replies: 0, answered: 0 }]);
  assert.equal(more, false);
  assert.equal(headers.get("Cache-Control"), "no-cache");
  const [row] = sql("SELECT * FROM posts");
  assert.match(row.owner, /^[0-9a-f]{64}$/);
  assert.notEqual(row.owner.slice(0, 32), key(1));   // 存的是雜湊，不是金鑰
  assert.deepEqual(Object.keys(row), ["id", "parent", "kind", "body", "owner", "staff", "author", "state", "likes", "weight", "cleared", "hidden_on", "gone", "handled", "day", "active", "shown", "admin"]);
  assert.equal(row.admin, 0);
});

test("回覆接在同一串，原留言者的回覆會標出來", async () => {
  const { send, get } = setup();
  await send(post());
  await send(post({ parent: 1, kind: "", text: "我也想要", key: key(2) }), 2);
  await send(post({ parent: 1, kind: "", text: "謝謝支持" }), 1);
  const { posts } = await get("/1");
  assert.deepEqual(posts.map(p => [p.id, p.text, p.author, p.staff]), [[1, "希望可以比較兩個系", 0, 0], [2, "我也想要", 0, 0], [3, "謝謝支持", 1, 0]]);
  assert.equal((await get("", NOW + 30000)).posts[0].replies, 2);
  // 不能回覆一則回覆，也不能回覆不存在的
  for (const parent of [2, 99]) refused(await send(post({ parent, kind: "", text: "回覆" })), 404, "gone");
});

test("網路不穩重送同一則，只留一則也只計一次", async () => {
  const { send, sql } = setup();
  const ids = [];
  for (let i = 0; i < 4; i++) ids.push((await send(post())).post.id);
  assert.deepEqual(ids, [1, 1, 1, 1]);
  assert.equal(sql("SELECT * FROM posts").length, 1);
  assert.deepEqual(sql("SELECT n FROM board_usage"), [{ n: 1 }, { n: 1 }, { n: 1 }]);   // 全站當天、這個網路當天、最近一分鐘
});

test("網址、信箱、電話、證號和長數字不收，成績和代碼可以", () => {
  const text = value => checkBoard(JSON.stringify(post({ text: value })));
  for (const bad of ["看這裡 https://a.example", "WWW.abc", "免費算落點 good-site.com/x", "ｈｔｔｐｓ：／／ａ", "ｇｏｏｄ．ｃｏｍ", "寄到 abc@mail.example", "加 @abc_123", "打 0912-345-678", "0912 345 678", "+886 912345678",
    "Ａ１２３４５６７８９ 是我", "我是a123456789", "應試號碼10012345", "１００１２３４５"]) assert.throws(() => text(bad), e => e.status === 422 && e.message === "contact", bad);
  for (const good of ["國13 英14 數A 15 自 12，共 54 級分", "001012 這個系的 115 年數字怪怪的", "111-115 年都有嗎", "倍率 3.5 跟 1:3 差在哪", "數A.B 都要考嗎？", "12 月 30 日更新", "@站長 謝謝", "A1 考場", "👍"]) assert.equal(text(good).text, good);
});

test("看不見的字元、反轉方向和疊字符都清掉，其餘原樣保留", () => {
  assert.equal(tidy("  a\u202egnp.exe\u200b\u0000\u0007 \r\n\r\n\r\n\r\nb\t c  \n"), "agnp.exe\n\nb  c");
  assert.equal(tidy("Z" + "\u0335\u0321".repeat(40)).length <= 3, true);
  assert.equal(tidy("家👨‍👩‍👧 膚👍🏽 旗🏳️‍🌈 鍵1️⃣"), "家👨‍👩‍👧 膚👍🏽 旗🏳️‍🌈 鍵1️⃣");
  assert.equal(tidy("a\u200db\u200d"), "ab");
  assert.equal(tidy("<b>粗體</b> & \"引號\" 'x'"), "<b>粗體</b> & \"引號\" 'x'");
  // 最差的內容也要很快處理完，不能拖住收件端
  for (const text of ["\u0335".repeat(1300), "a-".repeat(1900), " \n".repeat(1900), "09".repeat(1900), "👨\u200d".repeat(500)]) {
    const start = performance.now();
    try { checkBoard(JSON.stringify(post({ text }))); } catch { /* 太長或不合格 */ }
    assert.ok(performance.now() - start < 50, text.slice(0, 9));
  }
});

test("空白、太長、太多行都不收", async () => {
  const { send } = setup(free());
  for (const text of ["", "   ", "\u200b\u200b", "。。。", "\n\n"]) refused(await send(post({ text })), 422, "empty");
  for (const text of ["字".repeat(501), Array(16).fill("行").join("\n")]) refused(await send(post({ text })), 422, "long");
  assert.equal((await send(post({ text: "字".repeat(500) }))).status, 200);
  assert.equal((await send(post({ text: "😀".repeat(500), key: key(9) }))).status, 200);
  refused(await send(post({ text: "字".repeat(3000) })), 413, "too_large");
});

test("格式不對、多帶欄位、冒充站長都寫不進去", async () => {
  const { send, act, sql } = setup(free());
  await send(post());
  const bad = [post({ staff: 1 }), post({ state: "done" }), post({ kind: "staff" }), post({ kind: "" }), post({ parent: 1 }), post({ parent: "0" }), post({ parent: -1 }), post({ parent: 1.5 }),
    post({ key: "x" }), post({ key: key(1).toUpperCase().replace("0", "A") }), post({ text: 5 }), post({ text: ["a"] }), post({ format: "x" }), post({ act: "state" }), post({ act: "__proto__" }), [], null, "",
    { format: "admittrace.board.v1", act: "flag", id: 1, reason: "constructor" }, { format: "admittrace.board.v1", act: "like", id: "1" }, { format: "admittrace.board.v1", act: "like", id: 1e300 }];
  for (const body of bad) refused(await send(body), 400, "format");
  refused(await send('{"format":"admittrace.board.v1","act":"like","id":1,"id":2}'), 400, "format");
  refused(await send(JSON.stringify(post({ text: "壞\ud800字" }))), 400, "format");
  refused(await act("delete", 1, 1, { key: "' OR 1=1 --' OR 1=1 --' OR 1=1 --" }), 400, "format");
  assert.equal(sql("SELECT count(*) AS n FROM posts")[0].n, 1);
  assert.equal(sql("SELECT count(*) AS n FROM posts WHERE staff = 1 OR state <> ''")[0].n, 0);
  // 資料庫本身也擋：站長的回覆不能有金鑰，考生的留言一定要有
  const insert = (staff, owner, parent) => () => sql("INSERT INTO posts(parent, kind, body, owner, staff, day, active) VALUES (?, '', 'x', ?, ?, 'd', 'd')", parent, owner, staff);
  for (const run of [insert(1, "a".repeat(64), 1), insert(1, "", 0), insert(0, "", 1)]) assert.throws(run, /CHECK/);
});

test("程式碼和 SQL 當成普通文字存放", async () => {
  const { send, get, sql } = setup();
  const text = "'); DROP TABLE posts;-- <img src=x onerror=alert(1)> ${7*7}";
  assert.equal((await send(post({ text }))).post.text, text);
  assert.equal((await get()).posts[0].text, text);
  assert.equal(sql("SELECT count(*) AS n FROM posts")[0].n, 1);
});

test("留言和檢舉要真人驗證，按同感和刪除不用", async () => {
  const { send, act, asked, sql } = setup();
  const robot = { headers: { "X-Turnstile-Token": null } };
  refused(await send(post(), 1, robot), 403, "turnstile");
  await send(post());
  refused(await act("flag", 1, 2, { reason: "spam" }, robot), 403, "turnstile");
  const other = { outgoing: async () => Response.json({ success: true, hostname: "site.example.test", action: "submit" }) };
  refused(await send(post({ key: key(2) }), 1, other), 403, "turnstile");   // 別的表單的驗證不能拿來用
  assert.equal(sql("SELECT count(*) AS n FROM posts")[0].n, 1);
  const before = asked.length;
  assert.equal((await act("like", 1, 2, {}, robot)).liked, true);
  assert.equal((await act("delete", 1, 1, { key: key(1) }, robot)).deleted, true);
  assert.equal(asked.length, before);
});

test("別的網站、別種格式、太頻繁都擋下", async () => {
  const { send, call } = setup();
  for (const Origin of ["https://evil.example", "null", null]) refused(await send(post(), 1, { headers: { Origin } }), 403, "origin");
  refused(await send(post(), 1, { headers: { "Content-Type": "text/plain" } }), 415, "type");
  for (const method of ["PUT", "DELETE"]) refused(await call("/api/board", { method }), 405, "method");
  const codes = [];
  for (let i = 0; i < 25; i++) codes.push((await send(post({ key: key(i + 50), text: "第" + i }), 7, { now: NOW + i * 15000 })).status);
  assert.deepEqual([codes.slice(0, 20).every(c => c === 200), codes.slice(20).every(c => c === 429)], [true, true]);
});

test("同一個網路一天三十則，全站也有上限，設成 0 就暫停", async () => {
  const many = setup(free());
  for (let i = 0; i < 30; i++) assert.equal((await many.send(post({ key: key(i + 1), text: "第" + i }), 1, { now: NOW + i * 15000 })).status, 200);
  const later = { now: NOW + 30 * 15000 };
  refused(await many.send(post({ key: key(99), text: "再一則" }), 1, later), 429, "network");
  assert.equal((await many.send(post({ key: key(99), text: "再一則" }), 2, later)).status, 200);
  assert.equal((await many.send(post({ key: key(98), text: "隔天" }), 1, { now: NOW + DAY })).status, 200);
  const few = setup({ ...free(), BOARD_LIMIT: "2" });
  for (const n of [1, 2]) assert.equal((await few.send(post({ key: key(n), text: "第" + n }), n)).status, 200);
  refused(await few.send(post({ key: key(3), text: "第三則" }), 3), 503, "full");
  const closed = setup({ BOARD_LIMIT: "0" });
  refused(await closed.send(post()), 503, "paused");
  assert.equal((await closed.get()).status, 200);
  refused(await setup({ BOARD_LIMIT: "" }).send(post()), 503, "unavailable");
});

test("換幾千個 IP 一起洗版，任何一分鐘全站最多十則", async () => {
  const { send, sql, get } = setup(free()), passed = [], codes = {};
  // 三千則、三千個 IP，平均分在兩分鐘內
  for (let i = 0; i < 3000; i++) {
    const now = NOW + i * 40, reply = await send(post({ key: key(i + 1), text: "洗版" + i }), 0, { now, headers: { "CF-Connecting-IP": `10.${i >> 8}.${i & 255}.1` } });
    codes[reply.status + " " + (reply.error ?? "")] = (codes[reply.status + " " + (reply.error ?? "")] ?? 0) + 1;
    if (reply.status === 200) passed.push(now);
  }
  for (const start of passed) assert.ok(passed.filter(at => at >= start && at < start + 60000).length <= 10);
  assert.deepEqual(Object.keys(codes).sort(), ["200 ", "503 busy"]);
  assert.equal(passed.length, 20);
  assert.equal((await get("", NOW + 200000)).posts.length, 20);
  // 被擋下的不會用掉當天的額度，過了的計次也不留著
  assert.equal(sql("SELECT n FROM board_usage WHERE tag = '2026-12-30'")[0].n, 20);
  assert.ok(sql("SELECT * FROM board_usage WHERE tag LIKE 'pace %'").length <= 20);
  // 停下來一分多鐘就恢復
  assert.equal((await send(post({ key: key(9999), text: "正常留言" }), 9, { now: NOW + 200000 })).status, 200);
  assert.equal(sql("SELECT * FROM board_usage WHERE tag LIKE 'pace %'").length, 1);
});

test("一個網路每分鐘最多五則，洗版的人擋不住別人，回覆也算", async () => {
  const { send } = setup(free());
  await send(post());
  for (let i = 2; i <= 5; i++) assert.equal((await send(post({ parent: 1, kind: "", key: key(i), text: "回覆" + i }))).status, 200);
  for (let i = 6; i <= 200; i++) refused(await send(post({ key: key(i), text: "第" + i })), 429, "rate");
  assert.equal((await send(post({ key: key(900), text: "別人的留言" }), 2)).status, 200);
  // 網路不穩重送剛才那一則，照樣回成功
  assert.equal((await send(post())).status, 200);
  assert.equal((await send(post({ key: key(901), text: "一分多鐘後" }), 1, { now: NOW + 70000 })).status, 200);
});

test("一串最多三百則回覆", async () => {
  const { send, sql } = setup(free());
  await send(post());
  sql("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 300) INSERT INTO posts(parent, kind, body, owner, day, active) SELECT 1, '', 'r' || i, printf('%064d', i), 'd', 'd' FROM n");
  refused(await send(post({ parent: 1, kind: "", text: "再一則", key: key(5) })), 503, "full");
});

test("同一個網路一天只算一次同感", async () => {
  const { send, act, get } = setup(free());
  await send(post());
  await send(post({ parent: 1, kind: "", text: "回覆", key: key(2) }));
  for (let i = 0; i < 5; i++) assert.deepEqual((await act("like", 1, 3)).liked, true);
  await act("like", 1, 4);
  assert.equal((await get("/1")).posts[0].likes, 2);
  for (const id of [2, 99]) refused(await act("like", id, 5), 404, "gone");
});

test("兩個人檢舉個資或三個人檢舉其他原因就先隱藏，站長留下後不再受影響", async () => {
  const { send, act, get, sql } = setup(free());
  await send(post());
  await send(post({ text: "第二則", key: key(2) }));
  for (let i = 0; i < 4; i++) assert.equal((await act("flag", 1, 11, { reason: "private" })).flagged, true);   // 同一個網路重複按
  assert.equal((await get("/1")).status, 200);
  await act("flag", 1, 12, { reason: "private" });
  refused(await get("/1"), 404, "gone");
  assert.deepEqual((await get("", NOW)).posts.map(p => p.id), [2]);
  refused(await act("like", 1, 5), 404, "gone");
  refused(await send(post({ parent: 1, kind: "", text: "回覆", key: key(3) })), 404, "gone");
  for (const from of [11, 12]) await act("flag", 2, from, { reason: "abuse" });
  assert.equal((await get("/2")).status, 200);
  await act("flag", 2, 13, { reason: "other" });
  refused(await get("/2"), 404, "gone");
  sql("UPDATE posts SET cleared = 1");
  for (const from of [14, 15, 16]) await act("flag", 2, from, { reason: "private" });
  assert.equal((await get("/2")).status, 200);
  assert.equal(sql("SELECT count(*) AS n FROM board_flags")[0].n, 5);
});

test("站長的回覆不能檢舉，主留言隱藏時整串都看不到", async () => {
  const { send, act, get, sql } = setup(free());
  await send(post());
  sql("INSERT INTO posts(parent, kind, body, owner, staff, day, active) VALUES (1, '', '下週加上', '', 1, '2026-12-30', '2026-12-30')");
  sql("UPDATE posts SET state = 'doing' WHERE id = 1");
  refused(await act("flag", 2, 5, { reason: "abuse" }), 404, "gone");
  const { posts } = await get("/1");
  assert.deepEqual([posts[0].state, posts[1].staff, posts[1].text], ["doing", 1, "下週加上"]);
  assert.equal((await get("", NOW + 30000)).posts[0].answered, 1);
  sql("UPDATE posts SET hidden_on = '2026-12-30' WHERE id = 1");
  refused(await get("/1"), 404, "gone");
  refused(await get("/2"), 404, "gone");   // 回覆不能單獨打開
});

test("只有留言者能刪，已有回覆時留下別人的回覆", async () => {
  const { send, act, get, sql } = setup(free());
  await send(post());
  await send(post({ text: "沒人回的", key: key(2) }));
  await send(post({ parent: 1, kind: "", text: "別人的回覆", key: key(3) }), 2);
  sql("INSERT INTO posts(parent, kind, body, owner, staff, day, active) VALUES (1, '', '站長的回覆', '', 1, 'd', 'd')");
  refused(await act("delete", 1, 1, { key: key(8) }), 404, "gone");
  refused(await act("delete", 4, 1, { key: key(0) }), 404, "gone");
  await act("flag", 1, 5, { reason: "other" });
  assert.equal((await act("delete", 1, 1, { key: key(1) })).deleted, true);
  assert.equal((await act("delete", 2, 1, { key: key(2) })).deleted, true);
  const { posts } = await get("/1");
  assert.deepEqual(posts.map(p => [p.text, p.gone]), [["", 1], ["別人的回覆", 0], ["站長的回覆", 0]]);
  assert.deepEqual((await get("", NOW)).posts, []);
  assert.deepEqual(sql("SELECT id FROM posts WHERE body LIKE '%比較%' OR body LIKE '%沒人%'"), []);   // 內容真的刪掉
  assert.deepEqual(sql("SELECT * FROM board_flags"), []);
  refused(await act("delete", 1, 1, { key: key(1) }), 404, "gone");
  // 編號不重複使用，舊連結不會變成別人的留言
  assert.equal((await send(post({ text: "新的", key: key(6) }))).post.id, 5);
});

test("清單分頁，只露出開頭兩百字", async () => {
  const { send, get, sql } = setup(free());
  sql("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 230) INSERT INTO posts(parent, kind, body, owner, day, active) SELECT 0, 'talk', 'p' || i, printf('%064d', i), 'd', 'd' FROM n");
  await send(post({ text: "長".repeat(500) }));
  const first = await get(), second = await get("/before/" + first.posts.at(-1).id), third = await get("/before/" + second.posts.at(-1).id);
  assert.deepEqual([first, second, third].map(r => [r.posts.length, r.more]), [[100, true], [100, true], [31, false]]);
  assert.equal(first.posts[0].text.length, 200);
  assert.equal(new Set([first, second, third].flatMap(r => r.posts.map(p => p.id))).size, 231);
  for (const path of ["/0", "/01", "/x", "/1/2", "/before/", "/before/x", "/-1", "/1e3", "/%27", "/" + "9".repeat(16), "/before/before/1"]) refused(await get(path), 404, "not_found");
});

test("很多人看時用快取，自己剛送出的馬上看得到", async () => {
  const { send, act, get, env, cache, store } = setup(free());
  const extra = { cache };
  await send(post(), 1, extra);
  await get("", NOW, extra);
  await get("/1", NOW, extra);
  let reads = 0;
  const { batch } = env.DB;
  env.DB = { ...env.DB, batch: list => { reads++; return batch(list); } };
  for (let i = 0; i < 300; i++) assert.equal((await get(i % 2 ? "/1?x=" + i : "?" + i, NOW, extra)).status, 200);
  assert.equal(reads, 0);
  assert.equal(store.size, 2);   // 網址加參數不會多存一份
  await send(post({ parent: 1, kind: "", text: "新的回覆", key: key(4) }), 2, extra);
  assert.equal((await get("/1", NOW + 1, extra)).posts.length, 2);
  assert.equal((await get("", NOW + 1, extra)).posts[0].replies, 1);
  await act("delete", 2, 2, { key: key(4) }, extra);
  assert.equal((await get("", NOW + 2, extra)).posts[0].replies, 0);
});

test("到期自動刪除，有新回覆的整串一起延後", async () => {
  const { db, send, sql } = setup(free());
  await send(post());
  await send(post({ text: "有人接話", key: key(2) }));
  await send(post({ parent: 2, kind: "", text: "一百天後的回覆", key: key(3) }), 2, { now: NOW + 100 * DAY });
  await purge(db, RULES, NOW + 364 * DAY);
  assert.equal(sql("SELECT * FROM posts").length, 3);
  await purge(db, RULES, NOW + 365 * DAY);
  assert.deepEqual(sql("SELECT id FROM posts"), [{ id: 2 }, { id: 3 }]);
  await purge(db, RULES, NOW + 465 * DAY);
  assert.deepEqual(sql("SELECT id FROM posts"), []);
  assert.deepEqual(sql("SELECT * FROM board_usage"), []);
});

test("站長隱藏的留言十四天後刪除，檢舉紀錄一起刪", async () => {
  const { db, send, act, sql } = setup(free());
  await send(post());
  await send(post({ parent: 1, kind: "", text: "回覆", key: key(2) }));
  await act("flag", 1, 9, { reason: "abuse" });
  sql("UPDATE posts SET hidden_on = '2026-12-30' WHERE id = 1");
  await purge(db, RULES, NOW + 13 * DAY);
  assert.equal(sql("SELECT * FROM posts").length, 2);
  await purge(db, RULES, NOW + 14 * DAY);
  assert.deepEqual([sql("SELECT * FROM posts"), sql("SELECT * FROM board_flags")], [[], []]);
});

test("判斷重複用的代號和留言沒有共同欄位，隔天就換", async () => {
  const { send, act, sql } = setup(free());
  await send(post());
  await act("like", 1, 1);
  await act("flag", 1, 1, { reason: "other" });
  const tags = [...sql("SELECT tag FROM board_usage"), ...sql("SELECT tag FROM seen_sources")].map(r => r.tag);
  // 全站與這個網路的留言數、檢舉數和同感數，加上兩個重複代號和最近一分鐘的計次
  assert.equal(new Set(tags).size, 7);
  const near = tags.filter(tag => /^pace \d+ [0-9a-f]{32}$/.test(tag));
  assert.equal(near.length, 1);
  // 最近一分鐘的代號跟其他的都不同，對不出同一個人幾點留言
  assert.ok(!tags.includes(near[0].slice(-32)));
  assert.ok(!JSON.stringify(sql("SELECT * FROM posts")).includes("192.0.2"));
  assert.ok(tags.every(tag => tag === near[0] || ["2026-12-30", "like 2026-12-30"].includes(tag) || /^[0-9a-f]{32}$/.test(tag)));
});

test("資料庫壞掉時只回代碼，不留下半筆", async () => {
  const { env, send, get, sql } = setup();
  const { batch } = env.DB;
  env.DB = { ...env.DB, batch: list => batch([...list, { sql: "SELECT * FROM missing", values: [] }]) };
  refused(await send(post()), 503, "storage");
  refused(await get("/1"), 503, "storage");
  env.DB = { ...env.DB, batch };
  assert.deepEqual([sql("SELECT * FROM posts"), sql("SELECT * FROM board_usage")], [[], []]);
});

test("正式規則有留言板的保存天數", () => {
  assert.deepEqual([published.boardDays, published.hiddenDays], [365, 14]);
});
