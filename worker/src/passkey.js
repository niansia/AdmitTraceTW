// passkey（WebAuthn）的驗證。網站只保存通行金鑰的公開部分。管理員密碼另由 team.js 處理。
// 只驗兩種演算法、不採信裝置自稱的廠牌。步驟照 W3C WebAuthn 第三級的 7.1 與 7.2 節。
import { encode, hash, refuse } from "./shared.js";

/** 題目的有效時間 */
const LIFE = 5 * 60000;
/** ES256 與 RS256。舊款 Windows Hello 只有後者。 */
const ALGORITHMS = { "-7": { name: "ECDSA", namedCurve: "P-256", hash: "SHA-256" }, "-257": { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" } };
const PRESENT = 1, VERIFIED = 4;

/** base64url 轉成位元組。多餘的位元、補的等號和空白一律不收，同一份內容只有一種寫法。 */
export function bytes(text, max) {
  if (typeof text !== "string" || text.length > max || !/^[A-Za-z0-9_-]+$/.test(text) || text.length % 4 === 1) refuse(400, "format");
  const raw = atob(text.replaceAll("-", "+").replaceAll("_", "/"));
  if (btoa(raw).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "") !== text) refuse(400, "format");
  return Uint8Array.from(raw, char => char.charCodeAt(0));
}

/** 比較時間不隨內容改變 */
export function same(a, b) {
  let different = a.length ^ b.length;
  for (let i = 0; i < a.length; i++) different |= a[i] ^ b[i % b.length];
  return different === 0;
}

const seal = (env, purpose, nonce, until) => hash(env.RATE_SALT, ["admin-challenge", purpose, nonce, until].join("|"));

/** 出一道題目。內容帶著自己的簽章，不必存進資料庫，沒登入的人也就塞不滿資料庫。 */
export async function challenge(env, purpose, now) {
  const nonce = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join(""), until = now + LIFE;
  return `${nonce}.${until}.${await seal(env, purpose, nonce, until)}`;
}

/** 檢查瀏覽器簽名的內容：用途、題目、網址都要對，而且不是被別的網站嵌在裡面。釣魚網站的網址不同，在這裡就會被擋下。 */
async function readClient(text, type, purpose, env, now) {
  const raw = bytes(text, 2000);
  let data, asked;
  try {
    data = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(raw));
    asked = new TextDecoder("utf-8", { fatal: true }).decode(bytes(data.challenge, 200));
  } catch {
    refuse(400, "format");
  }
  if (data.type !== type || data.origin !== env.ORIGIN || (data.crossOrigin ?? false) !== false || "topOrigin" in data) refuse(403, "passkey");
  const [, nonce, until, mark] = /^([0-9a-f]{32})\.(\d{13})\.([0-9a-f]{32})$/.exec(asked) ?? refuse(403, "passkey");
  if (!same(encode(mark), encode(await seal(env, purpose, nonce, until)))) refuse(403, "passkey");
  if (now > Number(until)) refuse(403, "expired");
  return { raw, nonce, until: Number(until) };
}

async function importKey(alg, key) {
  if (!Object.hasOwn(ALGORITHMS, String(alg)) || !Number.isInteger(alg)) refuse(400, "format");
  try {
    const made = await crypto.subtle.importKey("spki", bytes(key, 1000), ALGORITHMS[alg], false, ["verify"]);
    if (alg === -257 && !(made.algorithm.modulusLength >= 2048 && made.algorithm.modulusLength <= 4096)) throw new Error("size");
    return made;
  } catch {
    return refuse(400, "format");
  }
}

/** 註冊時檢查題目和金鑰格式。是不是本人由站長核對確認碼，之後每次登入再驗簽章。 */
export async function checkNew({ id, alg, key, client }, purpose, env, now) {
  if (bytes(id, 1400).length < 16) refuse(400, "format");
  await importKey(alg, key);
  return await readClient(client, "webauthn.create", purpose, env, now);
}

/** 裝置給的橢圓曲線簽章是 DER 格式，驗證時要的是兩個 32 位元組的整數 */
function plainSignature(der) {
  const out = new Uint8Array(64);
  if (der[0] !== 0x30 || der[1] !== der.length - 2) return null;
  let at = 2;
  for (const end of [32, 64]) {
    const size = der[at + 1];
    let from = at + 2;
    if (der[at] !== 2 || !(size >= 1 && size <= 33) || from + size > der.length) return null;
    at = from + size;
    if (size === 33 && der[from++] !== 0) return null;
    out.set(der.subarray(from, at), end - (at - from));
  }
  return at === der.length ? out : null;
}

/** 登入前先看題目和網址對不對，這一步不需要資料庫 */
export const checkAsked = (client, env, now, purpose = "login") => readClient(client, "webauthn.get", purpose, env, now);

/** 登入：題目、網址、本人驗證（指紋、臉部或 PIN）和簽章全部正確才算。saved 是資料庫裡的公開金鑰，沒有這把時傳 null。 */
export async function checkLogin({ client, auth, signature }, saved, env, now, purpose = "login") {
  const asked = await checkAsked(client, env, now, purpose);
  const data = bytes(auth, 1000), given = bytes(signature, 1000);
  if (!saved) refuse(403, "passkey");
  const site = new Uint8Array(await crypto.subtle.digest("SHA-256", encode(new URL(env.ORIGIN).hostname)));
  if (data.length < 37 || !same(data.subarray(0, 32), site)) refuse(403, "passkey");
  if ((data[32] & PRESENT) === 0 || (data[32] & VERIFIED) === 0) refuse(403, "passkey");
  const signed = new Uint8Array(data.length + 32);
  signed.set(data);
  signed.set(new Uint8Array(await crypto.subtle.digest("SHA-256", asked.raw)), data.length);
  const plain = saved.alg === -7 ? plainSignature(given) : given;
  if (!plain || !await crypto.subtle.verify(ALGORITHMS[saved.alg], await importKey(saved.alg, saved.key), plain, signed)) refuse(403, "passkey");
  // 次數沒有增加，可能是金鑰被複製。會跨裝置同步的 passkey 一律回報 0，不比較。
  const counter = new DataView(data.buffer).getUint32(33);
  if ((counter || saved.counter) && counter <= saved.counter) refuse(403, "passkey");
  return { ...asked, counter };
}
