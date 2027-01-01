// 一天最多計這麼多次。有人用大量 IP 灌次數時，滿了就只顯示不再寫入，不會用完整個帳號每天的資料庫寫入額度。
const DAILY = 50000;
// 全站只存一列統計。跨日後才抵達 D1 的舊請求只增加累計，不把日期或當日次數倒回去。
const ADD = `
  INSERT INTO visits (id, day, today, total) VALUES (1, ?, 1, 1)
  ON CONFLICT (id) DO UPDATE SET
    day = max(day, excluded.day),
    today = CASE
      WHEN excluded.day > day THEN 1
      WHEN excluded.day = day THEN today + 1
      ELSE today
    END,
    total = total + 1
  WHERE excluded.day > day OR today < ?
  RETURNING day, today, total`;
const READ = "SELECT day, today, total FROM visits WHERE id = 1";

function reply(data, status = 200) {
  const headers = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex",
  };
  if (status === 405) headers.Allow = "GET, POST";
  return Response.json(data, { status, headers });
}

async function emptyBody(request) {
  const length = request.headers.get("Content-Length");
  if (length !== null && length !== "0") return false;
  if (!request.body) return true;
  // 有些執行環境會把空的 POST 表示成串流。只檢查是否有內容，不解析或累積資料。
  for await (const chunk of request.body) if (chunk.byteLength) return false;
  return true;
}

export async function onRequest({ request, env }) {
  const url = new URL(request.url);
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)
    && ["http:", "https:"].includes(url.protocol);
  if (!local && url.origin !== "https://admittracetw.com") return reply({ error: "forbidden" }, 403);
  const write = request.method === "POST";
  if (!write && request.method !== "GET") return reply({ error: "method" }, 405);
  if (url.search) return reply({ error: "unexpected_input" }, 400);
  // 以請求抵達時的臺灣時間（UTC+8）為準，不接受瀏覽器送來的日期或次數。
  const day = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
  if (write) {
    if (request.headers.get("Origin") !== url.origin || request.headers.get("X-Visit") !== "1") {
      return reply({ error: "forbidden" }, 403);
    }
    if (!await emptyBody(request).catch(() => false)) return reply({ error: "unexpected_input" }, 400);
  }
  try {
    const db = env.VISITS_DB;
    if (write) {
      const result = await db.prepare(ADD).bind(day, DAILY).first();
      if (result) return reply(result);
    }
    const result = await db.prepare(READ).first();
    // 午夜後第一次讀取顯示今日 0 次，等下次造訪才更新資料庫。
    if (!result || result.day < day) return reply({ day, today: 0, total: result?.total ?? 0 });
    return reply(result);
  } catch {
    return reply({ error: "unavailable" }, 503);
  }
}
