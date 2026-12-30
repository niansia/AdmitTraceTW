// 超篩回報的收件端：收回報、公開即時清單、收檢舉。留言板在 board.js，管理員在 admin.js，共用同一套檢查。
// 瀏覽器的檢查一律不算數，這裡全部重新驗證。通過的回報直接公開，被檢舉的才進待審區等站長決定。
// 規則和 tools/submission.py 相同，tests/submission_cases.json 讓兩邊跑同一組案例。
import { admin, purgeAdmin } from "./admin.js";
import { BOARD_BYTES, board, boardWrite, checkBoard, needsHuman, purgeBoard } from "./board.js";
import { DAY, LIVE_SECONDS, MAX_BYTES, Refused, cached, dayOf, fromSite, human, parse, read, refuse, repeatKey, reply, snapshot, sourceKey } from "./shared.js";

export { repeatKey, sourceKey };

const SUBJECTS = ["國", "英", "數A", "數B", "自", "社"];
const FIELDS = ["format", "year", "key", "step", "subjects", "value", "source", "consent", "receipt"];
const FLAG_FORMAT = "admittrace.flag.v1";
const FLAG_FIELDS = ["format", "year", "key", "subjects", "value", "reason"];
const REASONS = ["note", "floor", "subject", "fake"];
/** 檢舉可以附一張結果截圖，以 base64 計算的長度上限，約 300 KB。檢舉頁會先縮小並重新編碼。 */
const MAX_IMAGE = 400000;
/** 最多暫存幾張，資料庫才不會被塞滿。滿了照樣收檢舉，只是不留截圖。 */
const IMAGES_KEPT = 800;
/** 同一個網路一天最多送幾筆回報、幾次檢舉。整間學校或同一家電信可能共用一個網路，所以放得寬，
 *  但一個人不能用完大家的 DAILY_LIMIT。 */
const REPORTS_PER_NETWORK = 200, FLAGS_PER_NETWORK = 30;
/** 即時清單最多列幾項。資料庫一格最多放 2 MB，被灌假資料時清單也不會大到存不進去。 */
const ROWS_KEPT = 10000;
/** 幾個不同網路檢舉後先隱藏，等站長核對。還要不少於回報筆數，少數人才壓不掉多數人的回報。 */
const FLAGS_TO_HIDE = 3;
// 幾句放在同一個 batch，也就是同一筆交易。重送時不會增加資料。
// 計數停在上限加一，表示已額滿。先算這個網路的，沒超過才算進全站的。
const FEW = tag => `COALESCE((SELECT n FROM board_usage WHERE tag = ${tag}), 0) <= `;
const USED = "SELECT n FROM board_usage WHERE tag = ?1";
const USE = `INSERT INTO board_usage(tag, day, n)
  SELECT ?1, ?2, 1 WHERE NOT EXISTS (SELECT 1 FROM pending_submissions WHERE receipt = ?3)
  ON CONFLICT(tag) DO UPDATE SET n = n + 1 WHERE n <= ${REPORTS_PER_NETWORK}`;
const COUNT = `INSERT INTO daily_count(day, n)
  SELECT ?1, 1 WHERE NOT EXISTS (SELECT 1 FROM pending_submissions WHERE receipt = ?2) AND ${FEW("?4")}${REPORTS_PER_NETWORK}
  ON CONFLICT(day) DO UPDATE SET n = n + 1 WHERE n <= ?3`;
const INSERT = `INSERT INTO pending_submissions(receipt, year, dept, step, subjects, value, received_on, counted)
  SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, NOT EXISTS (SELECT 1 FROM seen_sources WHERE tag = ?9)
  WHERE (SELECT n FROM daily_count WHERE day = ?7) <= ?8 AND ${FEW("?10")}${REPORTS_PER_NETWORK}
  ON CONFLICT(receipt) DO NOTHING`;
const SEEN = `INSERT INTO seen_sources(tag, day) SELECT ?1, ?2
  WHERE EXISTS (SELECT 1 FROM pending_submissions WHERE receipt = ?3) ON CONFLICT(tag) DO NOTHING`;
// 接在寫入的那一句後面，真的多一筆才算變動
const CHANGED = "UPDATE changes SET n = n + 1 WHERE id = 1 AND changes() > 0";
const SAVED = "SELECT year, dept, step, subjects, value FROM pending_submissions WHERE receipt = ?1";

// 檢舉：對象必須存在，同一個網路同一天對同一項只算一次。代號最後才寫入，前兩句都用它判斷是不是第一次。
const SAME = "year = ?1 AND dept = ?2 AND subjects = ?3 AND value = ?4";
const TARGET = `SELECT 1 AS found FROM pending_submissions WHERE ${SAME} LIMIT 1`;
const FLAG = `INSERT INTO flags(year, dept, subjects, value, reason, day, image)
  SELECT ?1, ?2, ?3, ?4, ?5, ?6, CASE WHEN (SELECT COUNT(*) FROM flags WHERE image IS NOT NULL) < ?10
    AND NOT EXISTS (SELECT 1 FROM decisions WHERE ${SAME}) THEN ?9 END
  WHERE EXISTS (SELECT 1 FROM pending_submissions WHERE ${SAME})
  AND NOT EXISTS (SELECT 1 FROM seen_sources WHERE tag = ?7) AND COALESCE((SELECT n FROM flag_count WHERE day = ?6), 0) < ?8
  AND ${FEW("?11")}${FLAGS_PER_NETWORK}
  RETURNING image IS NOT NULL AS kept`;
const FIRST = `EXISTS (SELECT 1 FROM pending_submissions WHERE ${SAME}) AND NOT EXISTS (SELECT 1 FROM seen_sources WHERE tag = ?5)`;
const FLAG_USE = `INSERT INTO board_usage(tag, day, n) SELECT ?7, ?6, 1 WHERE ${FIRST} ON CONFLICT(tag) DO UPDATE SET n = n + 1 WHERE n <= ${FLAGS_PER_NETWORK}`;
const FLAG_COUNT = `INSERT INTO flag_count(day, n) SELECT ?6, 1 WHERE ${FIRST} AND ${FEW("?7")}${FLAGS_PER_NETWORK} ON CONFLICT(day) DO UPDATE SET n = n + 1`;
const FLAG_SEEN = `INSERT INTO seen_sources(tag, day) SELECT ?5, ?6 WHERE ${FIRST} AND ${FEW("?7")}${FLAGS_PER_NETWORK}`;

// 項目多到列不完時，先留兩筆以上一致的，再留最新的。站長移除的不佔位置。
const GROUPS = `SELECT p.dept, p.subjects, p.value, p.n, p.state,
    (SELECT COUNT(*) FROM flags f WHERE f.year = p.year AND f.dept = p.dept AND f.subjects = p.subjects AND f.value = p.value) AS flags
  FROM (SELECT r.year, r.dept, r.subjects, r.value, SUM(r.counted) AS n, d.state, MAX(r.id) AS last FROM pending_submissions r
    LEFT JOIN decisions d ON d.year = r.year AND d.dept = r.dept AND d.subjects = r.subjects AND d.value = r.value
    WHERE r.year = ?1 AND d.state IS NOT 'remove' GROUP BY r.dept, r.subjects, r.value ORDER BY SUM(r.counted) > 1 DESC, last DESC LIMIT ${ROWS_KEPT}) p
  ORDER BY p.last DESC`;

/** 科目要照固定順序寫，級分不能超過滿級分 */
function checkValue(subjects, value) {
  const parts = subjects.split("+");
  if (SUBJECTS.filter(s => parts.includes(s)).join("+") !== subjects) refuse(422, "subjects");
  if (value < 0 || value > 15 * parts.length) refuse(422, "value");
}

/** 六科 0 到 15 的整數裡，有沒有一組級分同時符合全部條件。和 tools/standards.py 的 feasible 相同。 */
function feasible(limits, low = Array(6).fill(0), high = Array(6).fill(15)) {
  for (;;) {
    let changed = false, split = -1;
    for (const [ids, from, to] of limits) {
      let min = 0, max = 0;
      for (const i of ids) {
        min += low[i];
        max += high[i];
      }
      if (min > to || max < from || from > to) return false;
      if (min >= from && max <= to) continue;
      for (const i of ids) {
        const a = Math.max(low[i], from - max + high[i]), b = Math.min(high[i], to - min + low[i]);
        if (a > b) return false;
        if (a !== low[i] || b !== high[i]) {
          low[i] = a;
          high[i] = b;
          changed = true;
        }
        if (a < b) split = i;
      }
    }
    if (changed) continue;
    if (split < 0) return true;
    const mid = low[split] + high[split] >> 1;
    return feasible(limits, [...low], high.with(split, mid)) || feasible(limits, low.with(split, mid + 1), [...high]);
  }
}

/** 官方最低級分公布後，比它低或湊不出來的級分不收。rows 是同一代碼的各個分列，符合其中一列即可。 */
export function fits(rows, subjects, value) {
  const range = (text, from, to) => [text.split("+").map(s => SUBJECTS.indexOf(s)), from, to];
  return rows.some(([steps, tie]) => feasible([
    // 會比到超篩的人，最後一關都剛好同分
    ...steps.map(([name, n], i) => range(name, n, tie && i === steps.length - 1 ? n : 15 * name.split("+").length)),
    range(subjects, value, value)]));
}

function checkMinimum(rules, key, subjects, value) {
  const code = key.slice(0, 6);
  if (rules.none?.includes(code)) refuse(422, "none");
  if (rules.mins && Object.hasOwn(rules.mins, code) && !fits(rules.mins[code], subjects, value)) refuse(422, "minimum");
}

/** 檢查一筆回報，合格才回傳。rules 由 tools/worker_rules.py 依當年校系產生。 */
export function check(text, rules) {
  const record = parse(text, FIELDS);
  const { format, year, key, step, subjects, value, source, consent, receipt } = record;
  if (format !== rules.format || source !== "own_over_note" || consent !== true) refuse(400, "format");
  if (![year, step, value].every(Number.isInteger) || ![key, subjects, receipt].every(v => typeof v === "string")) refuse(400, "format");
  if (!/^[0-9a-f]{32}$/.test(receipt)) refuse(400, "format");
  if (year !== rules.year) refuse(422, "year");

  checkValue(subjects, value);
  if (step === 0) {
    // 官表與分則核對完成前，項次一律留待人工覆核。代碼仍須在當年簡章內。
    if (!rules.codes.includes(key)) refuse(422, "dept");
    checkMinimum(rules, key, subjects, value);
    return record;
  }
  if (!Object.hasOwn(rules.items, key)) refuse(422, rules.codes.includes(key.slice(0, 6)) ? "step" : "dept");
  const item = rules.items[key].find(([n, name]) => n === step && name === subjects);
  if (!item) refuse(422, "step");
  if (!item[2].includes(value)) refuse(422, "value");
  return record;
}

/** 檢查一筆檢舉。只能指向已收到的科目與級分，原因從固定選項挑，截圖只收 JPEG。 */
export function checkFlag(text, rules) {
  const record = parse(text, text.includes('"image":') ? [...FLAG_FIELDS, "image"] : FLAG_FIELDS);
  const { format, year, key, subjects, value, reason, image } = record;
  if (image !== undefined && (typeof image !== "string" || image.length > MAX_IMAGE || image.length % 4 ||
    !/^\/9j\/[A-Za-z0-9+/]+={0,2}$/.test(image))) refuse(400, "image");
  if (format !== FLAG_FORMAT || !REASONS.includes(reason)) refuse(400, "format");
  if (![year, value].every(Number.isInteger) || ![key, subjects].every(v => typeof v === "string")) refuse(400, "format");
  if (year !== rules.year) refuse(422, "year");
  if (!rules.codes.includes(key.slice(0, 6)) || key.length > 40) refuse(422, "dept");
  checkValue(subjects, value);
  return record;
}

async function save(record, env, now, ip) {
  const { receipt, year, key, step, subjects, value } = record;
  const day = dayOf(now), limit = Number(env.DAILY_LIMIT);
  const tag = await repeatKey(ip, env.RATE_SALT, now, "report", key), source = await repeatKey(ip, env.RATE_SALT, now, "reports");
  let saved, used;
  try {
    const results = await env.DB.batch([
      env.DB.prepare(USE).bind(source, day, receipt),
      env.DB.prepare(COUNT).bind(day, receipt, limit, source),
      env.DB.prepare(INSERT).bind(receipt, year, key, step, subjects, value, day, limit, tag, source),
      env.DB.prepare(CHANGED),
      env.DB.prepare(SEEN).bind(tag, day, receipt),
      env.DB.prepare(USED).bind(source),
      env.DB.prepare(SAVED).bind(receipt),
    ]);
    [used, saved] = results.slice(-2).map(r => r.results[0]);
  } catch {
    refuse(503, "storage");
  }
  if (!saved) refuse(...(used?.n > REPORTS_PER_NETWORK ? [429, "network"] : [503, "full"]));
  if (saved.year !== year || saved.dept !== key || saved.step !== step || saved.subjects !== subjects || saved.value !== value) {
    refuse(409, "receipt");
  }
}

async function saveFlag({ year, key, subjects, value, reason, image }, env, now, ip) {
  const day = dayOf(now), limit = Number(env.DAILY_LIMIT);
  const tag = await repeatKey(ip, env.RATE_SALT, now, "flag", key, subjects, value), source = await repeatKey(ip, env.RATE_SALT, now, "flags");
  const same = [year, key, subjects, value, tag, day, source];
  let results;
  try {
    results = await env.DB.batch([
      env.DB.prepare(TARGET).bind(year, key, subjects, value),
      env.DB.prepare(FLAG_USE).bind(...same),
      env.DB.prepare(FLAG).bind(year, key, subjects, value, reason, day, tag, limit, image ?? null, IMAGES_KEPT, source),
      env.DB.prepare(CHANGED),
      env.DB.prepare(FLAG_COUNT).bind(...same),
      env.DB.prepare(FLAG_SEEN).bind(...same),
      env.DB.prepare(USED).bind(source),
    ]);
  } catch {
    refuse(503, "storage");
  }
  if (!results[0].results.length) refuse(404, "gone");
  if (results[6].results[0]?.n > FLAGS_PER_NETWORK) refuse(429, "network");
  return { flagged: true, ...(image && { image: !!results[2].results[0]?.kept }) };
}

/** 公開清單的一列：系組、科目、級分、筆數、有沒有人檢舉。暫時隱藏的只留項數，不列級分。站長決定保留後，檢舉就不再影響它。 */
export function publicRows(groups) {
  const rows = [], held = {};
  for (const { dept, subjects, value, n, flags, state } of groups) {
    if (state === "remove") continue;
    const count = Math.max(1, n);
    if (state !== "keep" && flags >= FLAGS_TO_HIDE && flags >= count) held[dept] = (held[dept] ?? 0) + 1;
    else rows.push([dept, subjects, value, count, state !== "keep" && flags ? 1 : 0]);
  }
  return { rows, held };
}

/** 即時清單 */
export const live = (db, rules, now) =>
  snapshot(db, 1, now, () => db.prepare(GROUPS).bind(rules.year), groups => ({ year: rules.year, ...publicRows(groups) }));

async function list(request, env, rules, now, cache) {
  if (request.method !== "GET") refuse(405, "method");
  if (!env.DB) refuse(503, "unavailable");
  if (now < Date.parse(rules.opens)) refuse(403, "closed");
  return await cached(cache, request, "/api/live", `public, max-age=${LIVE_SECONDS}`, now, () => live(env.DB, rules, now));
}

const LIMITS = { submit: MAX_BYTES, flag: MAX_BYTES + MAX_IMAGE, board: BOARD_BYTES };

async function accept(request, env, rules, now, outgoing, action, cache) {
  fromSite(request, env);
  // 留言板全年開放，其餘等放榜
  if (action !== "board" && now < Date.parse(rules.opens)) refuse(403, "closed");
  const ip = request.headers.get("CF-Connecting-IP") ?? "";
  if (!(await env.RATE.limit({ key: await sourceKey(ip, env.RATE_SALT, now) })).success) refuse(429, "rate");
  // 沒有驗證碼的不必讀內容，截圖最大有 400 KB
  if (action === "flag" && !request.headers.get("X-Turnstile-Token")) refuse(403, "turnstile");
  const text = await read(request, LIMITS[action]);
  const record = action === "board" ? checkBoard(text) : action === "flag" ? checkFlag(text, rules) : check(text, rules);
  if (action !== "board" || needsHuman(record)) await human(request.headers.get("X-Turnstile-Token"), env, outgoing, action);
  if (action === "board") return await boardWrite(record, env, now, ip, cache, request);
  if (action === "flag") return await saveFlag(record, env, now, ip);
  await save(record, env, now, ip);
  return { receipt: record.receipt };
}

/** 回應只有代碼，不透露內部錯誤，也不寫紀錄。now 和 outgoing 只供測試替換。 */
export async function answer(request, env, rules, { now = Date.now(), outgoing = (...args) => fetch(...args), cache } = {}) {
  try {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/live") return await list(request, env, rules, now, cache);
    if (/^\/api\/board(\/|$)/.test(pathname) && !(pathname === "/api/board" && request.method === "POST")) return await board(request, env, pathname, now, cache);
    if (pathname === "/api/admin") return await admin(request, env, rules, now, cache);
    if (!["/api/submit", "/api/flag", "/api/board"].includes(pathname)) refuse(404, "not_found");
    return reply(200, await accept(request, env, rules, now, outgoing, pathname.slice(5), cache));
  } catch (error) {
    return error instanceof Refused ? reply(error.status, { error: error.message }) : reply(500, { error: "unavailable" });
  }
}

/** 每天執行一次，刪除滿保存期限的回報、檢舉與留言，以及前一天的重複代號。隱私說明寫的天數來自同一個設定。 */
export async function purge(db, rules, now = Date.now()) {
  const last = dayOf(now - rules.keepDays * DAY);
  await db.batch([
    db.prepare("DELETE FROM pending_submissions WHERE received_on <= ?1").bind(last),
    db.prepare("DELETE FROM daily_count WHERE day <= ?1").bind(last),
    ...["flags", "flag_count"].map(table => db.prepare(`DELETE FROM ${table} WHERE day <= ?1`).bind(last)),
    db.prepare("UPDATE flags SET image = NULL WHERE image IS NOT NULL AND day <= ?1").bind(dayOf(now - rules.imageDays * DAY)),
    // 站長的決定要留到那一項回報全部到期，不然移除過的會再出現
    db.prepare(`DELETE FROM decisions WHERE NOT EXISTS (SELECT 1 FROM pending_submissions p WHERE p.year = decisions.year
      AND p.dept = decisions.dept AND p.subjects = decisions.subjects AND p.value = decisions.value)`),
    db.prepare("DELETE FROM seen_sources WHERE day < ?1").bind(dayOf(now)),
    ...purgeBoard(db, rules, now), ...purgeAdmin(db, now),
    db.prepare("UPDATE changes SET n = n + 1"),
  ]);
}
