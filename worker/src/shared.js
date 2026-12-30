// 收件端共用的檢查：大小上限、格式、來源代號、真人驗證與回應標頭。

const SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify";
export const MAX_BYTES = 2048;
const HOUR = 3600000;
export const DAY = 24 * HOUR;
/** 公開清單最快每 30 秒重算一次。資料庫忙不過來時，最多先給 10 分鐘前的。 */
export const LIVE_SECONDS = 30;
const STALE_SECONDS = 600;
export const HEADERS = {
  "Content-Type": "application/json; charset=utf-8",
  "Cache-Control": "no-store",
  "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "same-origin",
  "Strict-Transport-Security": "max-age=31536000",
};

export class Refused extends Error {
  constructor(status, code) {
    super(code);
    this.status = status;
  }
}
export const refuse = (status, code) => { throw new Refused(status, code); };
export const encode = text => new TextEncoder().encode(text);
/** 臺灣日期 */
export const dayOf = time => new Date(time + 8 * HOUR).toISOString().slice(0, 10);

export function reply(status, body) {
  const headers = new Headers(HEADERS);
  if (status === 405) headers.set("Allow", "POST");
  if (status === 429) headers.set("Retry-After", "60");
  return new Response(JSON.stringify(body), { status, headers });
}

/** IPv6 一戶通常分到一整段 /64，只看前半，換位址才繞不過去。 */
function network(ip) {
  if (!ip.includes(":")) return ip;
  const [head, tail] = ip.toLowerCase().split("::").map(part => part ? part.split(":") : []);
  const groups = tail ? [...head, ...Array(Math.max(0, 8 - head.length - tail.length)).fill("0"), ...tail] : head;
  return groups.slice(0, 4).map(group => group.replace(/^0+(?=.)/, "")).join(":");
}

export const hex = buffer => Array.from(new Uint8Array(buffer), n => n.toString(16).padStart(2, "0")).join("");
/** 隨機產生的金鑰只存這個，看到雜湊也推不回原本的金鑰 */
export const digest = async text => hex(await crypto.subtle.digest("SHA-256", encode(text)));

export async function hash(salt, text) {
  const key = await crypto.subtle.importKey("raw", encode(salt), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = await crypto.subtle.sign("HMAC", key, encode(text));
  return hex(mac.slice(0, 16));
}

/** 頻率限制用的來源代號：加鹽雜湊，每小時換一次。只交給頻率限制器，不寫進資料庫或紀錄。 */
export const sourceKey = (ip, salt, now) => hash(salt, Math.floor(now / HOUR) + "|" + network(ip));

/** 判斷重複用的代號。混進日期和對象，所以不同系組的代號對不起來，看不出同一個人填了哪些系。 */
export const repeatKey = (ip, salt, now, ...target) => hash(salt, ["repeat", dayOf(now), network(ip), ...target].join("|"));

/** 少設一項就不收件，不能默默略過那一項檢查。 */
const ready = env => env.DB && env.RATE && env.WIDE_RATE && env.ALL_RATE && env.TURNSTILE_SECRET && env.RATE_SALT?.length >= 32 &&
  /^(https:\/\/[^/]+|http:\/\/(127\.0\.0\.1|localhost):\d+)$/.test(env.ORIGIN) && /^\d{1,6}$/.test(env.DAILY_LIMIT) && /^\d{1,6}$/.test(env.BOARD_LIMIT);

/** 一個機房每分鐘最多放行幾次。給不必驗證真人、又會查資料庫的動作用。
 *  資料庫一次只能處理一句，用很多 IP 灌這些動作時先在這裡停下，收回報才不會跟著塞住。 */
export async function brake(env, name) {
  if (!(await env.ALL_RATE.limit({ key: name })).success) refuse(503, "busy");
}

/** 讀取沒有快取的內容。看快取裡的不算次數。 */
export async function allowRead(request, env, now) {
  if (!ready(env)) refuse(503, "unavailable");
  const source = await sourceKey(request.headers.get("CF-Connecting-IP") ?? "", env.RATE_SALT, now);
  if (!(await env.WIDE_RATE.limit({ key: "read|" + source })).success) refuse(429, "rate");
  await brake(env, "read");
}

/** 只收從本站頁面送出的 JSON。別的網站就算騙人按下按鈕，也帶不出正確的來源。 */
export function fromSite(request, env) {
  if (request.method !== "POST") refuse(405, "method");
  if (!ready(env)) refuse(503, "unavailable");
  if (request.headers.get("Origin") !== env.ORIGIN) refuse(403, "origin");
  if (!/^application\/json(;\s*charset=utf-8)?$/i.test(request.headers.get("Content-Type") ?? "")) refuse(415, "type");
}

/** 幾句 SQL 放在同一筆交易，任何一句失敗就全部不算 */
export async function batch(db, list) {
  try {
    return await db.batch(list.map(([sql, ...values]) => db.prepare(sql).bind(...values)));
  } catch {
    return refuse(503, "storage");
  }
}

/** Content-Length 可以造假，所以邊讀邊數，超過就停。 */
export async function read(request, max) {
  if (Number(request.headers.get("Content-Length")) > max) refuse(413, "too_large");
  if (!request.body) refuse(400, "format");
  const reader = request.body.getReader(), bytes = new Uint8Array(max);
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    if (size + value.byteLength > max) {
      reader.cancel().catch(() => {});
      refuse(413, "too_large");
    }
    bytes.set(value, size);
    size += value.byteLength;
  }
  try {
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes.subarray(0, size));
  } catch {
    return refuse(400, "format");
  }
}

export function parse(text, fields) {
  let record;
  try {
    record = JSON.parse(text);
  } catch {
    refuse(400, "format");
  }
  // 重新輸出後必須和原文一字不差。重複鍵、38.0 這類寫法和夾帶的空白都會對不上。
  if (record === null || typeof record !== "object" || JSON.stringify(record) !== text) refuse(400, "format");
  if (Object.keys(record).length !== fields.length || !fields.every(name => Object.hasOwn(record, name))) refuse(400, "format");
  return record;
}

/** 向 Cloudflare 核對真人驗證。不附上考生的 IP。 */
export async function human(token, env, request, action) {
  if (!token || token.length > MAX_BYTES) refuse(403, "turnstile");
  let result;
  try {
    const response = await request(SITEVERIFY, {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(8000),
      body: JSON.stringify({ secret: env.TURNSTILE_SECRET, response: token }),
    });
    result = await response.json();
  } catch {
    refuse(503, "verify");
  }
  // 金鑰設錯或 Cloudflare 內部出錯時，考生重做驗證也沒有用
  if (result?.["error-codes"]?.some(code => /secret|internal/.test(code))) refuse(503, "verify");
  // 別的網站或別的表單取得的權杖不能拿來用，官方測試金鑰也會在這裡被擋下
  if (result?.success !== true || result.action !== action || result.hostname !== new URL(env.ORIGIN).hostname) refuse(403, "turnstile");
}

/** 公開清單的快照。平常直接給上次整理好的，內容有變動又超過 30 秒時，只讓一個請求去重算，其他人先看舊的。 */
export async function snapshot(db, id, now, query, build) {
  const current = db.prepare("SELECT s.n, s.made, s.body, c.n AS latest FROM snapshot s, changes c WHERE s.id = ?1 AND c.id = ?1").bind(id);
  const old = (await db.batch([current]))[0].results[0];
  if (old.body && (old.n === old.latest || now - old.made < LIVE_SECONDS * 1000)) return old.body;
  const [claim] = await db.batch([db.prepare("UPDATE snapshot SET made = ?1 WHERE id = ?3 AND made = ?2 RETURNING id").bind(now, old.made, id)]);
  if (!claim.results.length && old.body) return old.body;
  const [found, latest] = await db.batch([query(), db.prepare("SELECT n FROM changes WHERE id = ?1").bind(id)]);
  const body = JSON.stringify({ ...build(found.results), made: now });
  await db.batch([db.prepare("UPDATE snapshot SET n = ?1, made = ?2, body = ?3 WHERE id = ?4").bind(latest.results[0].n, now, body, id)]);
  return body;
}

/** 公開內容在 Cloudflare 放 30 秒。path 由程式決定，網址後面加任何參數都用同一份，避免有人靠改網址繞過快取。
 *  回給瀏覽器的 Cache-Control 另外指定，自己剛送出的內容重新整理就看得到。 */
export async function cached(cache, request, path, browser, now, make) {
  const key = new URL(path, request.url).href, kept = await cache?.match(key);
  const old = kept && await kept.text(), made = Number(kept?.headers.get("X-Made"));
  const show = body => new Response(body, { headers: { ...HEADERS, "Cache-Control": browser } });
  const keep = (body, time) => cache?.put(key, new Response(body, { headers: { ...HEADERS, "Cache-Control": `public, max-age=${STALE_SECONDS}`, "X-Made": String(time) } }));
  if (old && now - made < LIVE_SECONDS * 1000) return show(old);
  // 過期的瞬間有很多人在看時，讓一個人去重算，其他人先看舊的 5 秒
  if (old) await keep(old, now - (LIVE_SECONDS - 5) * 1000);
  let body;
  try {
    body = await make();
  } catch (error) {
    // 已經刪除或隱藏的不能再給舊的
    if (error instanceof Refused && error.status === 404) {
      await cache?.delete(key);
      throw error;
    }
    if (old) return show(old);
    if (error instanceof Refused) throw error;
    refuse(503, "storage");
  }
  await keep(body, now);
  return show(body);
}
