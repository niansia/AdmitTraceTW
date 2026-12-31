// 管理員後台。朋友可以一起回覆留言，獲准的人也能處理回報檢舉。
// 程式碼是公開的，所以安全不靠保密：
//   站長只用 passkey，管理員可設定個人密碼。兩種方式都使用相同的登入期限和權限檢查。
//   初次設定站長仍須本機工具。之後可在網頁重新驗證站長的 passkey 發出邀請。
//   每個動作都在這裡重查身分與權限，網頁上有沒有按鈕不算數。做了什麼都有紀錄，網頁改不掉。
import { CHANGED, RENEW, SIGNED, forget, tidy } from "./board.js";
import { challenge, checkAsked, checkLogin, checkNew, same } from "./passkey.js";
import { DAY, HEADERS, batch, dayOf, digest, encode, fromSite, hash, hex, parse, read, refuse, sourceKey } from "./shared.js";
import { JOIN_FIELDS, PENDING, TEAM_FIELDS, activate, addDevice, joining, manage, passwordLogin, passwordSalt } from "./team.js";

export const ADMIN_FORMAT = "admittrace.admin.v1";
const HOUR = 3600000;
/** 登入最多 12 小時，閒置 2 小時就要重新登入 */
export const SESSION = 12 * HOUR, IDLE = 2 * HOUR;
const MAX_BYTES = 8192, MAX_TEXT = 1000, LOG_DAYS = 365;
const STATES = ["", "doing", "done", "declined"];
// 不能取看起來像職稱的暱稱。職稱由系統加在後面。
const RESERVED = /站長|站长|管理|官方|客服|甄選|甄选|委員|系統|admin|owner|official|staff|\bmod\b/i;

const OPEN = { ...JOIN_FIELDS, start: [], login: ["id", "client", "auth", "signature", "user"], invited: ["invite"], register: ["invite", "name", "id", "alg", "key", "client"] };
const STAFF = { me: [], logout: ["all"], threads: [], thread: ["id"], answer: ["id", "text", "state", "upto"], seen: ["id", "upto"], hide: ["id"], show: ["id"], withdraw: ["id"] };
const REPORTS = { reports: [], images: ["dept", "subjects", "value"], decide: ["dept", "subjects", "value", "state"] };
const CHIEF = { ...TEAM_FIELDS, team: [], remove: ["id"] };
const FIELDS = { ...OPEN, ...STAFF, ...REPORTS, ...CHIEF };

// 接在動作後面。前一句真的改到東西才記，沒做成的不會留下假紀錄。
const LOG = "INSERT INTO admin_log(at, admin, act, target) SELECT ?1, ?2, ?3, ?4 WHERE changes() > 0";

/** 暱稱會公開顯示。只收文字、數字和少數符號，看不見的字元和像職稱的字都不收。 */
export function checkName(text) {
  if (typeof text !== "string" || !text.isWellFormed()) refuse(400, "format");
  const name = text.normalize("NFKC").trim().replace(/ +/g, " ");
  // 韓文的空白填充字也算文字，但看不見
  if (!/^[\p{L}\p{N}][\p{L}\p{N} ._]*$/u.test(name) || /[\u115f\u1160]/.test(name) || [...name].length > 12 || name.length > 24) refuse(422, "name");
  if (RESERVED.test(name.replace(/[ ._]/g, ""))) refuse(422, "reserved");
  return name;
}

// ── 登入憑證 ──
// 正式網站用 __Host- 開頭的名稱：瀏覽器保證只來自這個網址的加密連線，子網域也蓋不掉。
const cookieName = env => env.ORIGIN.startsWith("https:") ? "__Host-at-admin" : "at-admin";
const cookie = (env, value, seconds) =>
  `${cookieName(env)}=${value}; Path=/; Max-Age=${seconds}; HttpOnly; SameSite=Strict${env.ORIGIN.startsWith("https:") ? "; Secure" : ""}`;

async function tokenFrom(request, env) {
  const found = (request.headers.get("Cookie") ?? "").split(/;\s*/).filter(part => part.startsWith(cookieName(env) + "="));
  // 同名的出現兩份時不猜哪一份才對
  const [, token, mark] = found.length === 1 && /^([0-9a-f]{64})([0-9a-f]{32})$/.exec(found[0].slice(cookieName(env).length + 1)) || [];
  // 亂編的憑證在這裡就擋下，不會查資料庫，想用猜的灌爆也沒有用
  return token && same(encode(mark), encode(await sign(env, token))) ? token : "";
}
const sign = (env, token) => hash(env.RATE_SALT, "admin-session|" + token);

/** 現在是誰。每次都從資料庫查，被移除的人下一個動作就會被拒絕。 */
async function whoami(request, env, now) {
  const token = await tokenFrom(request, env);
  if (!token) refuse(401, "login");
  const id = await digest(token);
  const [, found] = await batch(env.DB, [
    ["UPDATE admin_sessions SET seen = ?2 WHERE token = ?1 AND made > ?3 AND seen > ?4", id, now, now - SESSION, now - IDLE],
    [`SELECT s.token, s.passkey, a.id, a.name, a.role, (a.role = 'chief' OR a.reports = 1) AS reports FROM admin_sessions s
      JOIN admins a ON a.id = s.admin AND a.state = 'active'
      WHERE s.token = ?1 AND s.seen = ?2 AND s.made > ?3 AND (
        EXISTS (SELECT 1 FROM passkeys k WHERE k.id = s.passkey AND k.admin = a.id AND k.ready = 1)
        OR (s.passkey = '' AND a.role = 'helper' AND EXISTS (SELECT 1 FROM admin_passwords p WHERE p.admin = a.id)))`,
      id, now, now - SESSION],
  ]);
  return found.results[0] ?? refuse(401, "login");
}
const profile = ({ id, name, role, reports }) => ({ account: id, name, role, reports });
async function newSession() {
  const token = hex(crypto.getRandomValues(new Uint8Array(32)).buffer);
  return { token, session: await digest(token) };
}
async function loggedIn(account, token, env) {
  return [profile(account), cookie(env, token + await sign(env, token), SESSION / 1000)];
}

async function login({ id, client, auth, signature, user }, env, now) {
  if (typeof id !== "string" || id.length > 1400 || typeof user !== "string") refuse(400, "format");
  // 題目不是我們出的就不查資料庫
  await checkAsked(client, env, now);
  const [found] = await batch(env.DB, [[`SELECT k.alg, k.key, k.counter, k.ready, a.id AS admin, a.handle, a.name, a.role, (a.role = 'chief' OR a.reports = 1) AS reports
    FROM passkeys k JOIN admins a ON a.id = k.admin AND a.state = 'active' WHERE k.id = ?1`, id]]);
  const saved = found.results[0] ?? null, { nonce, until, counter } = await checkLogin({ client, auth, signature }, saved, env, now);
  if (user && user !== saved.handle) refuse(403, "passkey");
  // 簽章正確才說，別人拿著編號問不出來
  if (!saved.ready) refuse(403, "waiting");
  const { token, session } = await newSession();
  const results = await batch(env.DB, [
    // 同一份簽章只能換一次憑證
    ["INSERT INTO admin_challenges(id, until, session) VALUES (?1, ?2, ?3) ON CONFLICT(id) DO NOTHING", nonce, until, session],
    ["UPDATE passkeys SET counter = ?2, used_on = ?3 WHERE id = ?1 AND ready = 1 AND counter = ?4 AND EXISTS (SELECT 1 FROM admin_challenges WHERE session = ?5)", id, counter, dayOf(now), saved.counter, session],
    ["INSERT INTO admin_sessions(token, admin, passkey, made, seen) SELECT ?1, ?2, ?3, ?4, ?4 WHERE changes() > 0 RETURNING token", session, saved.admin, id, now],
    [LOG, now, saved.admin, "login", ""],
  ]);
  if (!results[2].results.length) refuse(403, "passkey");
  return loggedIn({ ...saved, id: saved.admin }, token, env);
}

// ── 邀請與註冊 ──
const VALID = "SELECT role, reports, admin FROM admin_invites WHERE token = ?1 AND until > ?2";

async function openInvite(invite, env, now) {
  if (typeof invite !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(invite)) refuse(403, "invite");
  const token = await digest(invite);
  const [found, known] = await batch(env.DB, [[VALID, token, now],
    ["SELECT a.handle, a.name FROM admins a JOIN admin_invites i ON i.admin = a.id WHERE i.token = ?1 AND a.state = 'active'", token]]);
  const row = found.results[0], old = known.results[0];
  if (!row || row.admin && !old) refuse(403, "invite");
  return { ...row, token, name: old?.name ?? "", handle: old?.handle ?? await hash(env.RATE_SALT, "admin-handle|" + token) };
}

async function invited({ invite }, env, now) {
  const { role, reports, name, handle, token } = await openInvite(invite, env, now);
  return { role, reports, name, handle, challenge: await challenge(env, "register:" + token, now) };
}

async function register({ invite, name, ...made }, env, now) {
  const { token, handle, name: known, ...given } = await openInvite(invite, env, now);
  await checkNew(made, "register:" + token, env, now);
  const wanted = known || checkName(name), day = dayOf(now);
  const code = (await digest(made.id + "|" + made.key)).slice(0, 8).toUpperCase().replace(/(?=.{4}$)/, "-");
  const [taken] = await batch(env.DB, [["SELECT 1 FROM admins WHERE lower(name) = lower(?1) AND state = 'active' AND handle <> ?2 UNION ALL SELECT 1 FROM passkeys WHERE id = ?3", wanted, handle, made.id]]);
  if (taken.results.length) refuse(422, "taken");
  const results = await batch(env.DB, [
    ["INSERT INTO admins(handle, name, role, reports, day) SELECT ?3, ?4, role, reports, ?5 FROM admin_invites WHERE token = ?1 AND until > ?2 AND admin = 0", token, now, handle, wanted, day],
    [`INSERT INTO passkeys(id, admin, alg, key, code, day) SELECT ?3, a.id, ?4, ?5, ?6, ?7 FROM admin_invites i JOIN admins a ON a.handle = ?8 AND a.state = 'active'
      WHERE i.token = ?1 AND i.until > ?2`, token, now, made.id, made.alg, made.key, code, day, handle],
    ["INSERT INTO admin_log(at, admin, act, target) SELECT ?1, a.id, 'register', ?2 FROM admins a WHERE a.handle = ?3 AND changes() > 0", now, code, handle],
    ["DELETE FROM admin_invites WHERE token = ?1 AND EXISTS (SELECT 1 FROM passkeys WHERE id = ?2) RETURNING token", token, made.id],
  ]);
  if (!results[3].results.length) refuse(403, "invite");
  return { code, name: wanted, role: given.role };
}

// ── 留言板 ──
const NEEDS = "p.cleared = 0 AND p.hidden_on = '' AND p.gone = 0";
const THREADS = `SELECT t.id, t.kind, substr(t.body, 1, 120) AS text, t.day, t.state, t.likes, t.gone, t.shown,
    (SELECT COUNT(*) FROM posts r WHERE r.parent = t.id) AS replies,
    EXISTS (SELECT 1 FROM posts p WHERE (p.id = t.id OR p.parent = t.id) AND p.id > t.handled AND p.staff = 0 AND p.gone = 0 AND p.hidden_on = '') AS fresh,
    EXISTS (SELECT 1 FROM posts p JOIN board_flags f ON f.post = p.id WHERE (p.id = t.id OR p.parent = t.id) AND ${NEEDS}) AS flagged
  FROM posts t WHERE t.parent = 0 ORDER BY (fresh OR flagged) DESC, t.id DESC LIMIT 200`;
const THREAD = `SELECT p.id, p.parent, p.kind, p.body AS text, p.day, p.state, p.likes, p.staff, p.author, p.gone, p.handled AS upto,
    p.cleared AS kept, p.hidden_on <> '' AS hidden, p.hidden_on = '' AND p.shown = 0 AS held,
    (SELECT group_concat(f.reason) FROM board_flags f WHERE f.post = p.id) AS flags, p.staff = 1 AND (p.admin = ?2 OR ?3 = 'chief') AS mine, ${SIGNED}
  FROM posts p LEFT JOIN admins a ON a.id = p.admin WHERE p.id = ?1 AND p.parent = 0 OR p.parent = ?1 ORDER BY p.id`;
const THREAD_OPEN = "SELECT 1 FROM posts WHERE id = ?1 AND parent = 0 AND gone = 0";

const boardActs = {
  async threads(record, me, env) {
    return { threads: (await batch(env.DB, [[THREADS]]))[0].results };
  },
  async thread({ id }, me, env) {
    const posts = (await batch(env.DB, [[THREAD, id, me.id, me.role]]))[0].results;
    if (posts[0]?.parent !== 0) refuse(404, "gone");
    return { posts };
  },
  async answer({ id, text, state, upto }, me, env, now) {
    if (typeof text !== "string" || !text.isWellFormed() || !STATES.includes(state)) refuse(400, "format");
    const clean = tidy(text), day = dayOf(now);
    if (clean.length > MAX_TEXT) refuse(422, "long");
    const results = await batch(env.DB, [
      ["UPDATE posts SET state = ?2, active = ?3, handled = MAX(handled, ?4) WHERE id = ?1 AND parent = 0 AND gone = 0 RETURNING id", id, state, day, upto],
      [LOG, now, me.id, "answer", `${id} ${state}`.trim()],
      // 網路不穩而重送時，同一個人的同一段回覆只留一則
      ...(clean ? [[`INSERT INTO posts(parent, kind, body, owner, staff, admin, day, active) SELECT ?1, '', ?2, '', 1, ?3, ?4, ?4
        WHERE EXISTS (${THREAD_OPEN}) AND NOT EXISTS (SELECT 1 FROM posts WHERE parent = ?1 AND staff = 1 AND admin = ?3 AND body = ?2)`, id, clean, me.id, day]] : []),
      [CHANGED], [RENEW],
    ]);
    if (!results[0].results.length) refuse(404, "gone");
    return { ok: true, thread: id };
  },
  seen: ({ id, upto }, me, env, now) => change(env, now, me, "seen", id, "UPDATE posts SET handled = MAX(handled, ?2) WHERE id = ?1 AND parent = 0", id, upto),
  hide: ({ id }, me, env, now) => change(env, now, me, "hide", id, "UPDATE posts SET hidden_on = ?2 WHERE id = ?1 AND staff = 0 AND gone = 0 AND hidden_on = ''", id, dayOf(now)),
  show: ({ id }, me, env, now) => change(env, now, me, "show", id, "UPDATE posts SET hidden_on = '', cleared = 1 WHERE id = ?1 AND staff = 0 AND gone = 0", id),
  // 管理員只能收回自己的，站長可以收回任何人的
  withdraw: ({ id }, me, env, now) => change(env, now, me, "withdraw", id, "DELETE FROM posts WHERE id = ?1 AND staff = 1 AND (admin = ?2 OR ?3 = 'chief')", id, me.id, me.role),
};

/** 改一則留言，同時留下紀錄 */
async function change(env, now, me, act, target, sql, ...values) {
  const [done] = await batch(env.DB, [[sql + " RETURNING id, parent", ...values], [LOG, now, me.id, act, String(target)], [CHANGED], [RENEW]]);
  const post = done.results[0] ?? refuse(404, "gone");
  return { ok: true, thread: post.parent || post.id };
}

// ── 回報檢舉 ──
const SAME = "f.year = p.year AND f.dept = p.dept AND f.subjects = p.subjects AND f.value = p.value";
const FLAGGED = `SELECT p.dept, p.subjects, p.value, SUM(p.counted) AS n, d.state,
    (SELECT group_concat(f.reason) FROM flags f WHERE ${SAME}) AS flags, (SELECT COUNT(*) FROM flags f WHERE ${SAME} AND f.image IS NOT NULL) AS images
  FROM pending_submissions p LEFT JOIN decisions d ON d.year = p.year AND d.dept = p.dept AND d.subjects = p.subjects AND d.value = p.value
  WHERE p.year = ?1 AND substr(p.dept, 1, 6) IN (SELECT substr(dept, 1, 6) FROM flags WHERE year = ?1) GROUP BY p.dept, p.subjects, p.value`;
const ITEM = "year = ?1 AND dept = ?2 AND subjects = ?3 AND value = ?4";

const reportActs = {
  async reports(record, me, env, now, rules) {
    const rows = (await batch(env.DB, [[FLAGGED, rules.year]]))[0].results, code = row => row.dept.slice(0, 6);
    const items = rows.filter(row => row.flags && !row.state).sort((a, b) => b.images - a.images || b.flags.length - a.flags.length).slice(0, 200);
    return { items: items.map(row => ({ ...row, official: rules.mins?.[code(row)] ?? null, none: !!rules.none?.includes(code(row)),
      others: rows.filter(other => code(other) === code(row) && other !== row).map(({ subjects, value, n, state }) => [subjects, value, n, state ?? ""]) })) };
  },
  async images({ dept, subjects, value }, me, env, now, rules) {
    const target = [rules.year, dept, subjects, value];
    const [found] = await batch(env.DB, [
      [`SELECT reason, image FROM flags WHERE ${ITEM} AND image IS NOT NULL ORDER BY id LIMIT 6`, ...target],
      // 誰看過哪一項的截圖都有紀錄
      ["INSERT INTO admin_log(at, admin, act, target) VALUES (?1, ?2, 'images', ?3)", now, me.id, `${dept} ${subjects} ${value}`],
    ]);
    return { images: found.results };
  },
  async decide({ dept, subjects, value, state }, me, env, now, rules) {
    if (!["keep", "remove"].includes(state)) refuse(400, "format");
    const target = [rules.year, dept, subjects, value];
    const [done] = await batch(env.DB, [
      [`INSERT INTO decisions(year, dept, subjects, value, state, source, day) SELECT ?1, ?2, ?3, ?4, ?5, 'owner', ?6
        WHERE EXISTS (SELECT 1 FROM pending_submissions WHERE ${ITEM})
        ON CONFLICT(year, dept, subjects, value) DO UPDATE SET state = excluded.state, source = 'owner', day = excluded.day RETURNING state`, ...target, state, dayOf(now)],
      [LOG, now, me.id, state, `${dept} ${subjects} ${value}`],
      // 截圖只用來決定去留，決定了就刪
      [`UPDATE flags SET image = NULL WHERE ${ITEM} AND image IS NOT NULL AND EXISTS (SELECT 1 FROM decisions WHERE ${ITEM})`, ...target],
      ["UPDATE changes SET n = n + 1 WHERE id = 1"],
    ]);
    if (!done.results.length) refuse(404, "gone");
    return { ok: true };
  },
};

// ── 站長才有的 ──
const chiefActs = {
  async team(record, me, env, now) {
    const [people, log, pending] = await batch(env.DB, [
      [`SELECT a.id, a.name, a.role, (a.role = 'chief' OR a.reports = 1) AS reports, a.day, (SELECT COUNT(*) FROM passkeys k WHERE k.admin = a.id AND k.ready = 1) AS devices,
          EXISTS(SELECT 1 FROM admin_passwords p WHERE p.admin = a.id) AS password,
          MAX((SELECT COALESCE(MAX(k.used_on), '') FROM passkeys k WHERE k.admin = a.id),
              COALESCE((SELECT used_on FROM admin_passwords p WHERE p.admin = a.id), '')) AS used,
          (SELECT COUNT(*) FROM admin_sessions s WHERE s.admin = a.id AND s.made > ?1 AND s.seen > ?2) AS sessions
        FROM admins a WHERE a.state = 'active' ORDER BY a.role, a.id`, now - SESSION, now - IDLE],
      // admin 是 0 代表站長的電腦。有編號卻沒有名字，是註冊後被拒絕的人。
      ["SELECT l.at, l.admin, l.act, l.target, a.name, a.role FROM admin_log l LEFT JOIN admins a ON a.id = l.admin ORDER BY l.id DESC LIMIT 100"],
      [PENDING, me.id, now],
    ]);
    return { people: people.results, log: log.results, invites: pending.results };
  },
  /** 只能移除管理員，不能從網頁移除站長。移除後那個人的裝置與登入立刻失效，要重新邀請才能回來。 */
  async remove({ id }, me, env, now) {
    const off = "SELECT id FROM admins WHERE state = 'off'";
    const [done] = await batch(env.DB, [
      ["UPDATE admins SET state = 'off' WHERE id = ?1 AND role = 'helper' AND state = 'active' RETURNING id", id],
      [LOG, now, me.id, "remove-admin", String(id)],
      [`DELETE FROM admin_sessions WHERE admin IN (${off})`], [`DELETE FROM passkeys WHERE admin IN (${off})`],
      [`DELETE FROM admin_invites WHERE admin IN (${off})`], [CHANGED], [RENEW],
    ]);
    if (!done.results.length) refuse(404, "gone");
    return { ok: true };
  },
};

function checkOrder(text) {
  const act = /"act":"([a-z]{1,12})"/.exec(text)?.[1] ?? "";
  if (!Object.hasOwn(FIELDS, act)) refuse(400, "format");
  const record = parse(text, ["format", "act", ...FIELDS[act]]);
  if (record.format !== ADMIN_FORMAT || record.act !== act) refuse(400, "format");
  // 登入前的 id 是 passkey 的編號，由 passkey.js 檢查；登入後的是留言或管理員編號
  if (!Object.hasOwn(OPEN, act) && !["authorize", "issue"].includes(act) && ["id", "upto"].some(name => name in record && !(Number.isSafeInteger(record[name]) && record[name] > 0))) refuse(400, "format");
  if ("dept" in record && (typeof record.dept !== "string" || !/^\d{6}(-[^\s<>"'\\]{1,33})?$/.test(record.dept) ||
    typeof record.subjects !== "string" || !/^[國英數自社AB+]{1,13}$/.test(record.subjects) || !Number.isInteger(record.value))) refuse(400, "format");
  return record;
}

/** 唯一的入口。先看來源與頻率，再看身分，最後才看能不能做這件事。 */
export async function admin(request, env, rules, now, cache) {
  fromSite(request, env);
  const source = "admin|" + await sourceKey(request.headers.get("CF-Connecting-IP") ?? "", env.RATE_SALT, now);
  if (!(await env.WIDE_RATE.limit({ key: source })).success) refuse(429, "rate");
  const record = checkOrder(await read(request, MAX_BYTES)), { act } = record;
  const send = (body, setCookie) => {
    const headers = new Headers(HEADERS);
    if (setCookie) headers.append("Set-Cookie", setCookie);
    return new Response(JSON.stringify(body), { headers });
  };
  if (Object.hasOwn(OPEN, act)) {
    // 還沒登入就能做的事，每分鐘次數另外壓低
    if (!(await env.RATE.limit({ key: source })).success) refuse(429, "rate");
    if (act === "start") return send({ challenge: await challenge(env, "login", now) });
    if (act === "login") return send(...await login(record, env, now));
    if (act === "joining") return send(await joining(record, env, now));
    if (act === "device") return send(await addDevice(record, env, now));
    if (act === "salt") return send(await passwordSalt(checkName(record.name), env));
    if (act === "activate" || act === "password") {
      const { token, session } = await newSession();
      const account = act === "activate" ? await activate(record, env, now, session, checkName)
        : await passwordLogin(checkName(record.name), record.secret, env, now, session);
      return send(...await loggedIn(account, token, env));
    }
    return send(await (act === "invited" ? invited : register)(record, env, now));
  }
  const me = await whoami(request, env, now);
  // 另一個分頁登入了別人時，禁止把原帳號的草稿用新身分送出。
  const expected = request.headers.get("X-Admin-Account");
  if (expected !== null && expected !== String(me.id)) refuse(401, "login");
  if (Object.hasOwn(REPORTS, act) && !me.reports || Object.hasOwn(CHIEF, act) && me.role !== "chief") refuse(403, "denied");
  if (Object.hasOwn(TEAM_FIELDS, act)) return send(await manage(record, me, env, now));
  if (act === "me") return send(profile(me));
  if (act === "logout") {
    if (typeof record.all !== "boolean") refuse(400, "format");
    await batch(env.DB, [record.all ? ["DELETE FROM admin_sessions WHERE admin = ?1", me.id] : ["DELETE FROM admin_sessions WHERE token = ?1", me.token]]);
    return send({ ok: true }, cookie(env, "", 0));
  }
  const result = await ({ ...boardActs, ...reportActs, ...chiefActs })[act](record, me, env, now, rules);
  // 改了公開的內容，就把這個機房的快取丟掉
  if (result.ok) await forget(cache, request, "/api/live", "/api/board", ...(result.thread ? ["/api/board/" + result.thread] : []));
  return send(result);
}

/** 每天執行一次。過期的邀請、憑證和沒有確認的裝置都不留，操作紀錄留一年。 */
export const purgeAdmin = (db, now) => [
  db.prepare("DELETE FROM team_invites WHERE until <= ?1 OR attempts >= 5").bind(now),
  db.prepare("DELETE FROM admin_invites WHERE until <= ?1").bind(now),
  db.prepare("DELETE FROM admin_challenges WHERE until <= ?1").bind(now),
  db.prepare("DELETE FROM admin_sessions WHERE made <= ?1 OR seen <= ?2").bind(now - SESSION, now - IDLE),
  db.prepare("DELETE FROM passkeys WHERE ready = 0 AND day <= ?1").bind(dayOf(now - 7 * DAY)),
  // 註冊了但從來沒有確認過的人
  db.prepare(`DELETE FROM admins WHERE state = 'active'
    AND NOT EXISTS (SELECT 1 FROM passkeys k WHERE k.admin = admins.id)
    AND NOT EXISTS (SELECT 1 FROM admin_passwords p WHERE p.admin = admins.id)
    AND NOT EXISTS (SELECT 1 FROM admin_log l WHERE l.admin = admins.id AND l.act = 'login')`),
  db.prepare(`DELETE FROM admin_log WHERE at <= ?1 AND at <= (strftime('%s', 'now') - ${LOG_DAYS * 86400}) * 1000`).bind(now),
  // 已移除的管理員，回覆和紀錄都沒有了才刪
  db.prepare("DELETE FROM admins WHERE state = 'off' AND NOT EXISTS (SELECT 1 FROM posts WHERE posts.admin = admins.id) AND NOT EXISTS (SELECT 1 FROM admin_log l WHERE l.admin = admins.id)"),
];
