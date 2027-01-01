// 留言板：考生匿名留言、回覆、按同感、檢舉、刪除自己的留言。
// 送出後直接公開，被檢舉到一定份量先隱藏。站長和管理員的回覆由 admin.js 寫入，這裡的動作都不會產生蓋章的回覆。
import { DAY, allowRead, batch, brake, cached, dayOf, digest, parse, refuse, repeatKey, snapshot } from "./shared.js";

export const BOARD_FORMAT = "admittrace.board.v1";
/** 一則最多 500 字、15 行 */
const MAX_TEXT = 500, MAX_LINES = 15;
export const BOARD_BYTES = 4096;
const KINDS = ["idea", "bug", "talk"];
export const FLAG_WEIGHTS = { private: 2, abuse: 1, spam: 1, other: 1 };
/** 清單一次給幾則主留言 */
export const PAGE = 100;
/** 同一個網路一天最多幾則。全校共用網路時會一起計算，不能太低。 */
const PER_NETWORK = 30;
const PER_THREAD = 300;
/** 任何一分鐘內，全站最多新增幾則、同一個網路最多幾則。換很多 IP 一起洗版時靠這個擋，站長的回覆不算在內。 */
export const PER_MINUTE = 10, NETWORK_PER_MINUTE = 5;
/** 同一個網路一天最多檢舉幾則，全站一天最多收幾次同感 */
const FLAGS_PER_NETWORK = 20, LIKES_PER_DAY = 5000;
const FIELDS = {
  post: ["format", "act", "parent", "kind", "text", "key"],
  flag: ["format", "act", "id", "reason"],
  like: ["format", "act", "id"],
  delete: ["format", "act", "id", "key"],
};
/** 公開內容和放進資料庫的都要先看過是不是真人。按同感和刪除不會新增內容，刪除另外要金鑰。 */
export const needsHuman = record => ["post", "flag"].includes(record.act);

const LINK = /https?:|www\.|(?<![a-z0-9])[a-z0-9-]+\.(?:com|net|org|tw|io|me|cc|ly|gl|gg|app|dev|xyz|top|shop|site|link|info|co|cn|hk|jp|tv|vip|club|online|store|ink)(?![a-z0-9])/i;
const CONTACT = [LINK, /@[a-z0-9._-]{3,}/i, /(?:\+?886[-\s]?|0)9\d{2}[-\s]?\d{3}[-\s]?\d{3}(?!\d)/, /(?<![a-z0-9])[a-z][1289]\d{8}(?!\d)/i, /\d{8}/];

/** 整理成要公開的樣子：統一換行，拿掉看不見的控制字元、反轉文字方向的字元，以及疊成一大串的附加符號。 */
export function tidy(text) {
  return text.normalize("NFC").replace(/\r\n?/g, "\n").replace(/[\t\u2028\u2029]/g, " ")
    .replace(/(?!\n)[\p{Cc}\p{Cf}\p{Co}]/gu, char => char === "\u200d" ? char : "")
    .replace(/(?<!\p{Extended_Pictographic}[\ufe0f\u{1f3fb}-\u{1f3ff}]?)\u200d|\u200d(?!\p{Extended_Pictographic})/gu, "")
    .replace(/(\p{M}{2})\p{M}+/gu, "$1").split("\n").map(line => line.trimEnd()).join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

/** 檢查一筆動作，合格才回傳。不收網址、信箱、電話、身分證字號和應試號碼這類長數字，廣告和個資都少一條路。 */
export function checkBoard(text) {
  const act = /"act":"(post|flag|like|delete)"/.exec(text)?.[1] ?? refuse(400, "format");
  const record = parse(text, FIELDS[act]);
  if (record.format !== BOARD_FORMAT || record.act !== act) refuse(400, "format");
  const id = act === "post" ? record.parent : record.id;
  if (!Number.isSafeInteger(id) || id < (act === "post" ? 0 : 1)) refuse(400, "format");
  if ("key" in record && (typeof record.key !== "string" || !/^[0-9a-f]{32}$/.test(record.key))) refuse(400, "format");
  if (act === "flag" && !Object.hasOwn(FLAG_WEIGHTS, record.reason)) refuse(400, "format");
  if (act !== "post") return record;
  if (record.parent ? record.kind !== "" : !KINDS.includes(record.kind)) refuse(400, "format");
  if (typeof record.text !== "string" || !record.text.isWellFormed()) refuse(400, "format");
  const clean = tidy(record.text), length = [...clean].length;
  if (!/[\p{L}\p{N}\p{Extended_Pictographic}]/u.test(clean)) refuse(422, "empty");
  if (length > MAX_TEXT || clean.split("\n").length > MAX_LINES) refuse(422, "long");
  // 全形的英數字也算
  const plain = clean.normalize("NFKC");
  if (CONTACT.some(pattern => pattern.test(plain))) refuse(422, "contact");
  return { ...record, text: clean };
}

export const CHANGED = "UPDATE changes SET n = n + 1 WHERE id = 2";
/** 有新留言時下一次讀取就重算，不等 30 秒。同感比較頻繁，照平常的間隔。 */
export const RENEW = "UPDATE snapshot SET made = 0 WHERE id = 2";
// 接在會改內容的那一句後面，真的改到才算變動。沒做成的動作不會逼大家重算清單，也不會多寫資料庫。
const CHANGED_IF = CHANGED + " AND changes() > 0", RENEW_IF = RENEW + " AND changes() > 0";
const OPEN_THREAD = "SELECT 1 FROM posts t WHERE t.id = ?1 AND t.parent = 0 AND t.shown = 1 AND t.gone = 0";
const REPEATED = "SELECT id FROM posts WHERE owner = ?4 AND parent = ?1 AND body = ?3 AND staff = 0 AND gone = 0";
// 先記數再寫入，幾句都在同一筆交易。重送的、對象不存在的都不計。
// 先算這個網路的，沒超過才算進全站的，一個人用不完大家的額度。
const COUNTED = `(?1 = 0 OR EXISTS (${OPEN_THREAD})) AND NOT EXISTS (${REPEATED})`;
// 最近一分鐘的則數。每 10 秒記一格，往回看 7 格，所以任何 60 秒內都不會超過。名稱是「pace 第幾格 網路代號」，下一則送來時刪掉過期的。
const PACE = (source, from, to) => `SELECT COALESCE(SUM(n), 0) AS everyone, COALESCE(SUM(CASE WHEN substr(tag, -32) = ${source} THEN n END), 0) AS own
  FROM board_usage WHERE tag > ${from} AND tag < ${to}`;
const ROOM = (...at) => `EXISTS (SELECT 1 FROM (${PACE(...at)}) WHERE everyone < ${PER_MINUTE} AND own < ${NETWORK_PER_MINUTE})`;
const USE = `INSERT INTO board_usage(tag, day, n) SELECT ?5, ?2, 1 WHERE ${COUNTED} AND ${ROOM("?8", "?6", "?7")}
  ON CONFLICT(tag) DO UPDATE SET n = n + 1 WHERE n <= ${PER_NETWORK}`;
const USE_ALL = `INSERT INTO board_usage(tag, day, n) SELECT ?2, ?2, 1 WHERE ${COUNTED} AND ${ROOM("?9", "?7", "?8")} AND (SELECT n FROM board_usage WHERE tag = ?5) <= ${PER_NETWORK}
  ON CONFLICT(tag) DO UPDATE SET n = n + 1 WHERE n <= ?6`;
const ADD = `INSERT INTO posts(parent, kind, body, owner, author, day, active)
  SELECT ?1, ?5, ?3, ?4, EXISTS (SELECT 1 FROM posts t WHERE t.id = ?1 AND t.owner = ?4), ?2, ?2
  WHERE (?1 = 0 OR EXISTS (${OPEN_THREAD})) AND (SELECT n FROM board_usage WHERE tag = ?2) <= ?7
  AND (SELECT n FROM board_usage WHERE tag = ?6) <= ${PER_NETWORK}
  AND (?1 = 0 OR (SELECT COUNT(*) FROM posts WHERE parent = ?1) < ${PER_THREAD}) AND ${ROOM("?10", "?8", "?9")} ON CONFLICT DO NOTHING`;
const SAVED = "SELECT id, author, day, shown FROM posts WHERE owner = ?4 AND parent = ?1 AND body = ?3 AND staff = 0 AND gone = 0";
const NEW_SOURCE = "NOT EXISTS (SELECT 1 FROM seen_sources WHERE tag = ?2)";

async function add({ parent, kind, text, key }, env, now, ip) {
  const day = dayOf(now), owner = await digest(key), limit = Number(env.BOARD_LIMIT);
  if (!limit) refuse(503, "paused");
  const source = await repeatKey(ip, env.RATE_SALT, now, "board"), base = [parent, day, text, owner];
  // 每分鐘的計次另外用一個代號，跟當天的計次對不起來，也就看不出同一個人幾點留言
  const near = await repeatKey(ip, env.RATE_SALT, now, "board-pace"), tick = Math.floor(now / 10000), from = "pace " + (tick - 6), to = "pace " + (tick + 1);
  const results = await batch(env.DB, [
    [SAVED, ...base], [OPEN_THREAD, parent], [USE, ...base, source, from, to, near], [USE_ALL, ...base, source, limit, from, to, near],
    [ADD, ...base, kind, source, limit, from, to, near],
    ["INSERT INTO board_usage(tag, day, n) SELECT ?1, ?2, 1 WHERE changes() > 0 ON CONFLICT(tag) DO UPDATE SET n = n + 1", `pace ${tick} ${near}`, day], [CHANGED_IF], [RENEW_IF],
    ["UPDATE posts SET active = ?2 WHERE id = ?1 AND active < ?2 AND shown = 1 AND gone = 0", parent, day],
    [SAVED, ...base], ["SELECT n FROM board_usage WHERE tag = ?1", source],
    [PACE("?1", "?2", "?3"), near, from, to], ["DELETE FROM board_usage WHERE tag > 'pace ' AND tag < ?1", from],
  ]);
  const saved = results[9].results[0];
  if (!saved) {
    if (parent && !results[1].results.length) refuse(404, "gone");
    if (results[10].results[0]?.n > PER_NETWORK) refuse(429, "network");
    const { everyone, own } = results[11].results[0];
    if (own >= NETWORK_PER_MINUTE) refuse(429, "rate");
    refuse(503, everyone >= PER_MINUTE ? "busy" : "full");
  }
  return { post: { id: saved.id, parent, kind, text, day: saved.day, author: saved.author } };
}

async function like({ id }, env, now, ip) {
  const tag = await repeatKey(ip, env.RATE_SALT, now, "like", id), day = dayOf(now), all = "like " + day;
  const [found, seen] = await batch(env.DB, [[OPEN_THREAD, id], ["SELECT 1 FROM seen_sources WHERE tag = ?1", tag]]);
  if (!found.results.length) refuse(404, "gone");
  // 按過的只查不寫
  if (seen.results.length) return { liked: true, same: true };
  await batch(env.DB, [
    [`INSERT INTO board_usage(tag, day, n) SELECT ?1, ?3, 1 WHERE ${NEW_SOURCE} ON CONFLICT(tag) DO UPDATE SET n = n + 1 WHERE n <= ${LIKES_PER_DAY}`, all, tag, day],
    [`UPDATE posts SET likes = likes + 1 WHERE id = ?1 AND parent = 0 AND shown = 1 AND gone = 0 AND ${NEW_SOURCE}
      AND (SELECT n FROM board_usage WHERE tag = ?3) <= ${LIKES_PER_DAY}`, id, tag, all],
    [CHANGED_IF], ["INSERT INTO seen_sources(tag, day) SELECT ?1, ?2 WHERE changes() > 0 ON CONFLICT(tag) DO NOTHING", tag, day],
  ]);
  return { liked: true };
}

/** 站長的回覆不能檢舉。站長看過決定留下的，再檢舉也不記。 */
async function flag({ id, reason }, env, now, ip) {
  const day = dayOf(now), tag = await repeatKey(ip, env.RATE_SALT, now, "board-flag", id), source = await repeatKey(ip, env.RATE_SALT, now, "board-flags");
  const target = "id = ?1 AND staff = 0 AND gone = 0 AND shown = 1", few = `(SELECT n FROM board_usage WHERE tag = ?4) <= ${FLAGS_PER_NETWORK}`;
  const [found, , , , , , used] = await batch(env.DB, [
    [`SELECT 1 FROM posts WHERE ${target}`, id],
    [`INSERT INTO board_usage(tag, day, n) SELECT ?3, ?4, 1 WHERE EXISTS (SELECT 1 FROM posts WHERE ${target} AND cleared = 0) AND ${NEW_SOURCE}
      ON CONFLICT(tag) DO UPDATE SET n = n + 1 WHERE n <= ${FLAGS_PER_NETWORK}`, id, tag, source, day],
    [`INSERT INTO board_flags(post, reason, day) SELECT ?1, ?3, ?5 WHERE EXISTS (SELECT 1 FROM posts WHERE ${target} AND cleared = 0) AND ${NEW_SOURCE} AND ${few}`, id, tag, reason, source, day],
    [`UPDATE posts SET weight = weight + ?3 WHERE ${target} AND cleared = 0 AND ${NEW_SOURCE} AND ${few}`, id, tag, FLAG_WEIGHTS[reason], source],
    [CHANGED_IF], [RENEW_IF], [`SELECT n FROM board_usage WHERE tag = ?1 AND n > ${FLAGS_PER_NETWORK}`, source],
    [`INSERT INTO seen_sources(tag, day) SELECT ?2, ?3 WHERE EXISTS (SELECT 1 FROM posts WHERE id = ?1) AND COALESCE(${few}, 1) ON CONFLICT(tag) DO NOTHING`, id, tag, day, source],
  ]);
  if (!found.results.length) refuse(404, "gone");
  if (used.results.length) refuse(429, "network");
  return { flagged: true };
}

/** 刪除自己的留言。底下已經有回覆時只清空內容，別人的回覆還在。 */
async function remove({ id, key }, env) {
  const owner = await digest(key);
  // 金鑰不對的先擋下，只查不寫
  const [mine] = await batch(env.DB, [["SELECT 1 FROM posts WHERE id = ?1 AND owner = ?2", id, owner]]);
  if (!mine.results.length) refuse(404, "gone");
  const [emptied, deleted] = await batch(env.DB, [
    [`UPDATE posts SET body = '', kind = '', owner = '', state = '', likes = 0, gone = 1
      WHERE id = ?1 AND owner = ?2 AND parent = 0 AND EXISTS (SELECT 1 FROM posts r WHERE r.parent = ?1) RETURNING id`, id, owner],
    ["DELETE FROM posts WHERE id = ?1 AND owner = ?2 RETURNING id", id, owner],
    ["DELETE FROM board_flags WHERE post = ?1 AND NOT EXISTS (SELECT 1 FROM posts WHERE id = ?1 AND gone = 0)", id],
    [CHANGED], [RENEW],
  ]);
  if (!emptied.results.length && !deleted.results.length) refuse(404, "gone");
  return { deleted: true };
}

/** 寫入後把這個機房的快取丟掉，自己和附近的人立刻看到新的。 */
export const forget = (cache, request, ...paths) => Promise.all(paths.map(path => cache?.delete(new URL(path, request.url).href)));

export async function boardWrite(record, env, now, ip, cache, request) {
  if (!needsHuman(record)) await brake(env, "write");
  const result = await { post: add, like, flag, delete: remove }[record.act](record, env, now, ip);
  if (result.same) return { liked: true };
  const thread = record.parent || record.id;
  await forget(cache, request, "/api/board", ...(thread ? ["/api/board/" + thread] : []));
  return result;
}

const LIST = `SELECT p.id, p.kind, substr(p.body, 1, 200) AS text, p.day, p.state, p.likes,
    (SELECT COUNT(*) FROM posts r WHERE r.parent = p.id AND r.shown = 1) AS replies,
    EXISTS (SELECT 1 FROM posts r WHERE r.parent = p.id AND r.staff = 1) AS answered
  FROM posts p WHERE p.parent = 0 AND p.shown = 1 AND p.gone = 0 AND p.id < ?1 ORDER BY p.id DESC LIMIT ${PAGE + 1}`;
/** 蓋章的回覆是誰寫的。身分和暱稱都從管理員資料查，不是留言裡寫的。離任後只剩身分，不再顯示暱稱。 */
export const SIGNED = `CASE WHEN p.staff = 1 AND a.state = 'active' THEN a.name ELSE '' END AS name,
  CASE WHEN p.staff = 1 THEN COALESCE(a.role, 'chief') ELSE '' END AS role`;
const THREAD = `SELECT p.id, p.parent, p.kind, p.body AS text, p.day, p.state, p.likes, p.staff, p.author, p.gone, ${SIGNED}
  FROM posts p LEFT JOIN admins a ON a.id = p.admin
  WHERE (p.id = ?1 AND p.parent = 0 OR p.parent = ?1) AND p.shown = 1 ORDER BY p.id`;
const list = rows => ({ posts: rows.slice(0, PAGE), more: rows.length > PAGE });
const LAST = Number.MAX_SAFE_INTEGER;

/** /api/board 是最新的一頁，/api/board/before/12 是更早的，/api/board/12 是一則和它的回覆。 */
export async function board(request, env, path, now, cache) {
  if (request.method !== "GET") refuse(405, "method");
  if (!env.DB) refuse(503, "unavailable");
  const [, before, id] = /^\/api\/board(?:\/(before\/)?([1-9]\d{0,14}))?$/.exec(path) ?? refuse(404, "not_found");
  return await cached(cache, request, path, "no-cache", now, async () => {
    if (!id) return await snapshot(env.DB, 2, now, () => env.DB.prepare(LIST).bind(LAST), list);
    // 編號可以隨便編，每個都不在快取裡，所以要限制次數
    await allowRead(request, env, now);
    if (before) return JSON.stringify(list((await env.DB.batch([env.DB.prepare(LIST).bind(Number(id))]))[0].results));
    const posts = (await env.DB.batch([env.DB.prepare(THREAD).bind(Number(id))]))[0].results;
    // 主留言隱藏時，底下的回覆也不公開
    if (posts[0]?.parent !== 0) refuse(404, "gone");
    return JSON.stringify({ posts });
  });
}

/** 每天執行一次。很久沒有動靜的整串刪除，站長隱藏的留幾天可以反悔，之後刪除。 */
export const purgeBoard = (db, rules, now) => [
  db.prepare("DELETE FROM posts WHERE parent IN (SELECT id FROM posts WHERE parent = 0 AND active <= ?1) OR (parent = 0 AND active <= ?1)")
    .bind(dayOf(now - rules.boardDays * DAY)),
  db.prepare(`DELETE FROM posts WHERE (hidden_on <> '' AND hidden_on <= ?1)
    OR parent IN (SELECT id FROM posts WHERE parent = 0 AND hidden_on <> '' AND hidden_on <= ?1)`).bind(dayOf(now - rules.hiddenDays * DAY)),
  // 主留言已由本人刪除，回覆也都沒有了，就不必留著空殼
  db.prepare("DELETE FROM posts WHERE gone = 1 AND NOT EXISTS (SELECT 1 FROM posts r WHERE r.parent = posts.id)"),
  db.prepare("DELETE FROM board_flags WHERE NOT EXISTS (SELECT 1 FROM posts WHERE id = board_flags.post)"),
  db.prepare("DELETE FROM board_usage WHERE day < ?1").bind(dayOf(now)),
];
