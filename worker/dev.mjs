// 本機模擬收件端，不需要安裝套件，也不會連到 Cloudflare。只用 Node.js 內建的 SQLite。
//
//   $env:SUBMIT_SITEKEY = "1x00000000000000000000AA"; python tools/build.py     官方測試金鑰
//   node worker/dev.mjs --open                                                  當作已經開放
//   node worker/dev.mjs --open --sample                                         另外放幾筆假的回報和檢舉
//
// 管理員後台要用 http://localhost 開啟，passkey 不能用在 127.0.0.1。
// 收到的資料寫進 worker/.wrangler/local.sqlite3（不進 git）。真正的 Workers 環境請用 wrangler dev。
import { createHash, randomBytes } from "node:crypto";
import { createServer } from "node:http";
import { mkdirSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, extname, resolve, sep } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs } from "node:util";
import { answer } from "./src/submit.js";
import rules from "./src/rules.js";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const TOKEN = "XXXX.DUMMY.TOKEN.XXXX";   // Turnstile 官方測試金鑰固定回傳的權杖
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".ico": "image/x-icon", ".txt": "text/plain" };

/** 用內建 SQLite 模仿 D1 的 prepare、bind、batch。batch 有一句失敗就全部還原。 */
export function openDatabase(path = ":memory:") {
  if (path !== ":memory:") mkdirSync(dirname(path), { recursive: true });
  const db = new DatabaseSync(path);
  const folder = resolve(ROOT, "migrations"), files = readdirSync(folder).filter(name => name.endsWith(".sql")).sort();
  const applied = db.prepare("PRAGMA user_version").get().user_version;
  for (const [i, name] of files.entries()) {
    if (i >= applied) db.exec(readFileSync(resolve(folder, name), "utf8") + `;PRAGMA user_version = ${i + 1}`);
  }
  const prepare = sql => ({ sql, values: [], bind(...values) { return { ...this, values }; } });
  return {
    raw: db, prepare,
    async batch(list) {
      db.exec("BEGIN IMMEDIATE");
      try {
        const results = list.map(({ sql, values }) => ({ success: true, results: db.prepare(sql).all(...values) }));
        db.exec("COMMIT");
        return results;
      } catch (error) {
        db.exec("ROLLBACK");
        throw error;
      }
    },
  };
}

/** 模仿頻率限制器：每分鐘每個代號最多 limit 次，只放在記憶體。 */
export function openLimiter(limit = 20, clock = Date.now) {
  const counts = new Map();
  return {
    keys: counts,
    async limit({ key }) {
      const minute = Math.floor(clock() / 60000), last = counts.get(key);
      const n = last?.minute === minute ? last.n + 1 : 1;
      counts.set(key, { minute, n });
      return { success: n <= limit };
    },
  };
}

/** 假的 siteverify，只認官方測試權杖。 */
export const fakeVerify = (action, hostname = "127.0.0.1") => async (url, { body }) => {
  const success = JSON.parse(body).response === TOKEN;
  return Response.json({ success, hostname, action, "error-codes": success ? [] : ["invalid-input-response"] });
};

/** 依 Cloudflare Pages 的規則套用 _headers：先移除「!」指定的標頭，再加上新的。 */
export function pageHeaders(text, path) {
  const headers = new Headers();
  let active = false;
  for (const line of text.split("\n").filter(Boolean)) {
    if (!line.startsWith(" ")) active = line.endsWith("*") ? path.startsWith(line.slice(0, -1)) : path === line;
    else if (active && line.trim().startsWith("! ")) headers.delete(line.trim().slice(2));
    else if (active) headers.append(...line.trim().split(/: (.*)/s, 2));
  }
  return headers;
}

const sha256 = text => createHash("sha256").update(text).digest("base64");

/** 放幾筆假資料，試用時不必一筆一筆填。每筆來自不同的假 IP，經過和正式相同的檢查。 */
export async function sample(env, now) {
  const send = (path, ip, body) => answer(new Request(env.ORIGIN + path, { method: "POST", body: JSON.stringify(body), headers: {
    Origin: env.ORIGIN, "Content-Type": "application/json", "X-Turnstile-Token": TOKEN, "CF-Connecting-IP": ip } }), env, rules, { now, outgoing: fakeVerify(path.slice(5)) });
  const image = readFileSync(resolve(ROOT, "worker/sample.jpg")).toString("base64");
  const combos = [["國+英", 24], ["國+英+社", 38], ["國+英+數A+自", 47], ["數A", 12], ["英+數B+社", 33]];
  for (let i = 0; i < 60; i++) {
    const [subjects, value] = combos[i % 5], target = { year: rules.year, key: rules.codes[(i % 45) * 7], subjects, value: value + i % 3 };
    await send("/api/submit", "198.51.100." + i, { format: rules.format, year: target.year, key: target.key, step: 0, subjects, value: target.value,
      source: "own_over_note", consent: true, receipt: randomBytes(16).toString("hex") });
    // 前三項分別有 1、2、3 個人檢舉
    for (let n = 0; n <= i && i < 3; n++) await send("/api/flag", "203.0.113." + n, { format: "admittrace.flag.v1", ...target, reason: ["note", "fake", "subject"][n], ...(n < 2 && { image }) });
  }
}

function serveFile(dist, path) {
  let file = resolve(dist, "." + decodeURIComponent(path));
  if (file !== dist && !file.startsWith(dist + sep)) return null;
  try {
    if (statSync(file).isDirectory()) file = resolve(file, "index.html");
    return { file, body: readFileSync(file) };
  } catch {
    return null;
  }
}

export function serve({ dist, db, port = 0, open = false, limit = 20, dailyLimit = "5000", samples = false }) {
  const headerRules = readFileSync(resolve(dist, "_headers"), "utf8");
  // 開放前要試用時，伺服器的時鐘調到開放當天，頁面的開放時間改成過去。正式程式沒有這種開關。
  const clock = () => open ? Math.max(Date.now(), Date.parse(rules.opens)) : Date.now();
  const env = { DB: db, RATE: openLimiter(limit, clock), TURNSTILE_SECRET: "local", RATE_SALT: "local-only-".repeat(4), DAILY_LIMIT: dailyLimit, BOARD_LIMIT: "1000", WIDE_RATE: openLimiter(120), ALL_RATE: openLimiter(600) };
  const server = createServer(async (req, res) => {
    try {
      const url = new URL(req.url, env.ORIGIN);
      if (url.pathname.startsWith("/api/")) {
        const body = ["GET", "HEAD"].includes(req.method) ? undefined : req;
        const request = new Request(url, { method: req.method, headers: { ...req.headers, "CF-Connecting-IP": req.socket.remoteAddress }, body, duplex: "half" });
        // 用 127.0.0.1 或 localhost 開都可以，兩個算不同的網站
        const host = req.headers.host === "localhost:" + server.address().port ? "localhost" : "127.0.0.1";
        const response = await answer(request, { ...env, ORIGIN: env.ORIGIN.replace("127.0.0.1", host) }, rules,
          { now: /^\/api\/(board|admin)/.test(url.pathname) ? Date.now() : clock(), outgoing: fakeVerify(url.pathname.slice(5), host) });
        res.writeHead(response.status, Object.fromEntries(response.headers)).end(await response.text());
        return;
      }
      const found = serveFile(dist, url.pathname);
      const headers = Object.fromEntries(pageHeaders(headerRules, url.pathname));
      if (!found) {
        res.writeHead(404, headers).end();
        return;
      }
      if (open && found.file.endsWith(".html")) {
        // 頁首那段程式的時間也要改，安全政策裡的雜湊才會跟著換
        const html = found.body.toString().replace(`datetime="${rules.opens}"`, 'datetime="2020-01-01T00:00:00+08:00"');
        const script = html.match(/<script>(.*?)<\/script\b[^>]*>/si)[1], opened = script.replace(Date.parse(rules.opens), "0");
        found.body = html.replace(script, () => opened);
        headers["content-security-policy"] = headers["content-security-policy"].replace(sha256(script), sha256(opened));
      }
      res.writeHead(200, { "Content-Type": (TYPES[extname(found.file)] ?? "application/octet-stream") + "; charset=utf-8", ...headers }).end(found.body);
    } catch {
      if (!res.headersSent) res.writeHead(400);
      res.end();
    }
  });
  return new Promise(done => server.listen(port, "127.0.0.1", () => {
    env.ORIGIN = "http://127.0.0.1:" + server.address().port;
    if (samples) return sample(env, clock()).then(() => done({ server, env, origin: env.ORIGIN }));
    done({ server, env, origin: env.ORIGIN });
  }));
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const { values } = parseArgs({ options: {
    dist: { type: "string", default: resolve(ROOT, "dist") }, port: { type: "string", default: "8791" }, open: { type: "boolean", default: false },
    db: { type: "string", default: resolve(ROOT, "worker/.wrangler/local.sqlite3") }, limit: { type: "string", default: "20" }, daily: { type: "string", default: "5000" },
    sample: { type: "boolean", default: false },
  } });
  const { origin } = await serve({ dist: resolve(values.dist), db: openDatabase(values.db), port: Number(values.port), open: values.open,
    limit: Number(values.limit), dailyLimit: values.daily, samples: values.sample });
  console.log(origin + "/submit/");
}
