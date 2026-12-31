// 網頁邀請和個人密碼。舊的本機邀請仍由 admin.js 處理，兩種連結不能混用。
import { challenge, checkLogin, checkNew, same, bytes } from "./passkey.js";
import { DAY, batch, dayOf, digest, encode, hash, hex, refuse } from "./shared.js";

export const JOIN_FIELDS = {
  joining: ["invite"], device: ["invite", "code", "id", "alg", "key", "client"],
  activate: ["invite", "code", "name", "secret"], salt: ["name"], password: ["name", "secret"],
};
export const TEAM_FIELDS = {
  authorize: ["kind", "id", "reports"], issue: ["kind", "id", "reports", "proof"], cancel: ["id"],
};
const LOG = "INSERT INTO admin_log(at, admin, act, target) SELECT ?1, ?2, ?3, ?4 WHERE changes() > 0";
const random = n => crypto.getRandomValues(new Uint8Array(n));
const invalid = () => refuse(403, "invite");
const credentials = () => refuse(403, "credentials");
const equal = (a, b) => same(encode(a), encode(b));
const COOLDOWN = 15 * 60000;

// 密碼只在瀏覽器端做 PBKDF2。送來的衍生值等同密碼，不能存入資料庫或紀錄。
// 每次設定都產生新 salt。再以資料庫外的金鑰做 HMAC，用途和資料分開。
async function mac(env, ...fields) {
  const key = await crypto.subtle.importKey("raw", encode(env.RATE_SALT), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", key, encode(JSON.stringify(fields))));
}
async function verifier(env, salt, secret) {
  if (bytes(secret, 43).length !== 32) refuse(400, "format");
  return mac(env, "admin-pbkdf2-sha256-600000-v1", salt, secret);
}
function pin() {
  // 拒絕最後一段不足一億個數的範圍，保留開頭的 0。
  let n;
  do { n = crypto.getRandomValues(new Uint32Array(1))[0]; } while (n >= 4200000000);
  return String(n % 100000000).padStart(8, "0");
}

// ── 站長發出邀請 ──
export const PENDING = `SELECT i.id, i.kind, i.until, COALESCE(a.name, '') AS name, COALESCE(a.reports, i.reports) AS reports
  FROM team_invites i LEFT JOIN admins a ON a.id = i.target
  WHERE i.issuer = ?1 AND i.until > ?2 AND i.attempts < 5 ORDER BY i.id DESC`;

export async function manage(record, me, env, now) {
  if (me.role !== "chief" || !me.passkey) refuse(403, "denied");
  const { act, kind, id, reports, proof } = record;
  if (act === "cancel") {
    const [done] = await batch(env.DB, [
      ["DELETE FROM team_invites WHERE id = ?1 AND issuer = ?2 RETURNING id", id, me.id],
      [LOG, now, me.id, "cancel", String(id)],
    ]);
    if (!done.results.length) invalid();
    return { ok: true };
  }
  if (!["helper", "reset", "device"].includes(kind) || typeof reports !== "boolean" || reports && kind !== "helper" ||
      (kind === "reset" ? !Number.isSafeInteger(id) || id <= 0 || id === me.id : id !== 0)) refuse(400, "format");

  // 綁住這次登入、目標帳號和權限。一般登入的驗證不能授權邀請。
  const purpose = ["team", me.token, kind, id, Number(reports)].join("|");
  if (act === "authorize") return { challenge: await challenge(env, purpose, now) };
  if (!proof || typeof proof.id !== "string" || proof.id.length > 1400 ||
      !["id", "client", "auth", "signature", "user"].every(k => typeof proof[k] === "string") || Object.keys(proof).length !== 5)
    refuse(400, "format");
  const [found] = await batch(env.DB, [[`SELECT k.alg, k.key, k.counter, a.handle FROM passkeys k
    JOIN admins a ON a.id = k.admin WHERE k.id = ?1 AND k.admin = ?2 AND k.ready = 1 AND a.role = 'chief' AND a.state = 'active'`, proof.id, me.id]]);
  const saved = found.results[0];
  const { nonce, until: expires, counter } = await checkLogin(proof, saved, env, now, purpose);
  if (proof.user && proof.user !== saved.handle) refuse(403, "passkey");
  const invite = btoa(String.fromCharCode(...random(32))).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
  const token = await digest(invite), code = pin(), until = now + DAY, target = kind === "device" ? me.id : id;
  const pinMac = await mac(env, "team-pin", token, code);
  const result = await batch(env.DB, [
    ["INSERT INTO admin_challenges(id, until, session) VALUES (?1, ?2, ?3) ON CONFLICT(id) DO NOTHING", nonce, expires, token],
    [`UPDATE passkeys SET counter = ?1, used_on = ?2 WHERE id = ?3 AND counter = ?4 AND admin = ?5 AND ready = 1 AND changes() > 0
       AND EXISTS (SELECT 1 FROM admin_sessions s JOIN admins a ON a.id = s.admin JOIN passkeys k ON k.id = s.passkey AND k.admin = a.id
                   WHERE s.token = ?6 AND a.id = ?5 AND a.role = 'chief' AND a.state = 'active' AND k.ready = 1)`,
       counter, dayOf(now), proof.id, saved.counter, me.id, me.token],
    [`INSERT INTO team_invites(token, pin_mac, salt, issuer, kind, target, reports, until)
       SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8 WHERE changes() > 0
       AND (?5 <> 'reset' OR EXISTS (SELECT 1 FROM admins WHERE id = ?6 AND role = 'helper' AND state = 'active')) RETURNING id`,
       token, pinMac, hex(random(16)), me.id, kind, target, Number(reports), until],
    [`INSERT INTO admin_log(at, admin, act, target) SELECT ?1, issuer, 'invite', CASE kind
      WHEN 'device' THEN '站長裝置' WHEN 'reset' THEN '重設密碼' ELSE '管理員' END || ' #' || id ||
      CASE WHEN kind = 'reset' THEN ' → #' || target WHEN reports = 1 THEN ' +檢舉' ELSE '' END FROM team_invites WHERE token = ?2`, now, token],
  ]);
  if (!result[2].results.length) refuse(403, "denied");
  return { id: result[2].results[0].id, link: env.ORIGIN + "/admin/?openExternalBrowser=1#join=" + invite, code, until };
}

// ── 開啟連結、核對啟用碼 ──
const ACTIVE = `FROM team_invites i JOIN admins c ON c.id = i.issuer AND c.state = 'active' AND c.role = 'chief'
  LEFT JOIN admins a ON a.id = i.target AND a.state = 'active'
  WHERE i.token = ?1 AND i.until > ?2 AND i.attempts < 5 AND
    (i.kind = 'helper' OR i.kind = 'device' AND a.id = c.id OR i.kind = 'reset' AND a.role = 'helper')`;
async function getInvite(invite, env, now) {
  if (typeof invite !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(invite)) invalid();
  const token = await digest(invite);
  const [found] = await batch(env.DB, [[`SELECT i.id, i.kind, i.token, i.target, i.salt, i.pin_mac, COALESCE(a.name, '') AS name,
    COALESCE(a.reports, i.reports) AS reports, a.handle ` + ACTIVE, token, now]]);
  return found.results[0] ?? invalid();
}
export async function joining({ invite }, env, now) {
  const { kind, name, reports, salt, handle, token } = await getInvite(invite, env, now);
  if (kind === "device") return { kind, name, reports: 1, handle, challenge: await challenge(env, "device:" + token, now) };
  return { kind, name, reports, salt };
}
async function verifyPin({ invite, code, act }, env, now) {
  const row = await getInvite(invite, env, now);
  if ((act === "device") !== (row.kind === "device")) invalid();
  if (typeof code !== "string" || !/^\d{8}$/.test(code) || !equal(await mac(env, "team-pin", row.token, code), row.pin_mac)) {
    await batch(env.DB, [["UPDATE team_invites SET attempts = attempts + 1 WHERE id = ?1 AND attempts < 5", row.id]]);
    refuse(403, "activation");
  }
  return row;
}

// 在同一筆交易內再確認邀請仍有效，防止連按兩次或和撤銷同時發生。
// 成功才消耗邀請。裝置不需站長第二次手動核對，但仍須正常登入驗證私鑰。
export async function addDevice(record, env, now) {
  const { token, id, target } = await verifyPin(record, env, now);
  await checkNew(record, "device:" + token, env, now);
  const code = (await digest(record.id + "|" + record.key)).slice(0, 8).toUpperCase().replace(/(?=.{4}$)/, "-");
  const [made] = await batch(env.DB, [
    [`INSERT INTO passkeys(id, admin, alg, key, code, day, ready)
      SELECT ?3, i.target, ?4, ?5, ?6, ?7, 1 ` + ACTIVE + " AND i.kind = 'device' ON CONFLICT(id) DO NOTHING RETURNING admin",
      token, now, record.id, record.alg, record.key, code, dayOf(now)],
    [LOG, now, target, "device", code],
    ["DELETE FROM team_invites WHERE id = ?1 AND changes() > 0", id],
  ]);
  if (!made.results.length) invalid();
  return { ok: true };
}

// ── 管理員密碼 ──
// 回傳等長且穩定的 salt，未設定密碼或查無帳號時也不回傳身分資訊。
export async function passwordSalt(name, env) {
  const [found] = await batch(env.DB, [[`SELECT p.salt FROM admins a JOIN admin_passwords p ON p.admin = a.id
    WHERE lower(a.name) = lower(?1) AND a.role = 'helper' AND a.state = 'active'`, name]]);
  const fallback = await hash(env.RATE_SALT, "password-salt|" + name.replace(/[A-Z]/g, s => s.toLowerCase()));
  return { salt: found.results[0]?.salt ?? fallback };
}

const GRANT = `INSERT INTO admin_sessions(token, admin, passkey, made, seen)
  SELECT ?1, a.id, '', ?2, ?2 FROM admins a JOIN admin_passwords p ON p.admin = a.id
  WHERE p.salt = ?3 AND a.state = 'active' AND a.role = 'helper' AND changes() > 0`;
const PROFILE = `SELECT a.id, a.name, a.role, a.reports FROM admin_sessions s JOIN admins a ON a.id = s.admin WHERE s.token = ?1`;
const SIGNED_IN = `INSERT INTO admin_log(at, admin, act, target) SELECT ?1, admin, 'login', '密碼' FROM admin_sessions WHERE token = ?2`;

export async function activate(record, env, now, session, checkName) {
  const row = await verifyPin(record, env, now);
  const { id, kind, salt, token } = row, name = checkName(record.name);
  if (kind === "reset" && name !== row.name) invalid();
  const macValue = await verifier(env, salt, record.secret);
  const handle = await hash(env.RATE_SALT, "team-account|" + token);
  const day = dayOf(now);
  const steps = kind === "helper" ? [
    [`INSERT INTO admins(handle, name, role, reports, day)
      SELECT ?3, ?4, 'helper', i.reports, ?5 ` + ACTIVE + ` AND i.kind = 'helper'
      AND NOT EXISTS (SELECT 1 FROM admins WHERE lower(name) = lower(?4) AND state = 'active') RETURNING id`, token, now, handle, name, day],
    [`INSERT INTO admin_passwords(admin, salt, verifier, used_on)
      SELECT id, ?1, ?2, ?3 FROM admins WHERE handle = ?4 AND changes() > 0`, salt, macValue, day, handle],
  ] : [
    [`INSERT INTO admin_passwords(admin, salt, verifier, used_on)
      SELECT i.target, i.salt, ?3, ?4 ` + ACTIVE + ` AND i.kind = 'reset'
      ON CONFLICT(admin) DO UPDATE SET salt = excluded.salt, verifier = excluded.verifier,
        failures = 0, blocked_until = 0, used_on = excluded.used_on`, token, now, macValue, day],
  ];
  const result = await batch(env.DB, [...steps,
    [GRANT, session, now, salt],
    [`INSERT INTO admin_log(at, admin, act, target) SELECT ?1, admin, ?2, ?3 FROM admin_sessions WHERE token = ?4`,
      now, kind === "reset" ? "reset" : "activate", "#" + id, session],
    [SIGNED_IN, now, session],
    ["DELETE FROM team_invites WHERE id = ?1 AND changes() > 0", id],
    [PROFILE, session],
  ]);
  const account = result.at(-1).results[0];
  if (!account && kind === "helper") {
    await getInvite(record.invite, env, now);
    refuse(422, "taken");
  }
  return account ?? invalid();
}

export async function passwordLogin(name, secret, env, now, session) {
  const [found] = await batch(env.DB, [[`SELECT p.admin, p.salt, p.verifier FROM admins a JOIN admin_passwords p ON p.admin = a.id
    WHERE lower(a.name) = lower(?1) AND a.role = 'helper' AND a.state = 'active'`, name]]);
  const p = found.results[0], candidate = await verifier(env, p?.salt ?? "0".repeat(32), secret);
  if (!equal(candidate, p?.verifier ?? "0".repeat(64)) || !p) {
    if (p) await batch(env.DB, [[`UPDATE admin_passwords SET
      blocked_until = CASE WHEN blocked_until = 0 AND failures >= 4 THEN ?1 ELSE 0 END,
      failures = CASE WHEN blocked_until > 0 THEN 1 ELSE failures + 1 END
      WHERE admin = ?2 AND salt = ?3 AND blocked_until <= ?4`, now + COOLDOWN, p.admin, p.salt, now]]);
    credentials();
  }
  // 重新核對 salt 和冷卻時間。剛完成重設後，即使舊登入請求還在途中也不能登入。
  const result = await batch(env.DB, [
    [`UPDATE admin_passwords SET failures = 0, blocked_until = 0, used_on = ?1
      WHERE admin = ?2 AND salt = ?3 AND blocked_until <= ?4`, dayOf(now), p.admin, p.salt, now],
    [GRANT, session, now, p.salt],
    [SIGNED_IN, now, session],
    [PROFILE, session],
  ]);
  return result.at(-1).results[0] ?? credentials();
}
