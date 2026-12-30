// 同一分頁只保留最後活動時間、數字更新時間和兩個計數。日期按臺灣時間切換。
const KEY = "at.visits";
const SESSION = 30 * 60000;
const FRESH = 3 * 60000;
const day = ms => new Date(ms + 8 * 3600000).toISOString().slice(0, 10);
const valid = data => Number.isSafeInteger(data?.today) && data.today >= 0
  && Number.isSafeInteger(data.total) && data.total >= data.today;

function session() {
  try {
    // 部分瀏覽器允許讀取卻禁止寫入，無法記住本次造訪就只讀數字。
    const raw = sessionStorage.getItem(KEY);
    sessionStorage.setItem(KEY, raw ?? "");
    if (raw === null) sessionStorage.removeItem(KEY);
    return sessionStorage;
  } catch { return null; }
}

function init(box) {
  const total = box.querySelector("[data-visits-total]");
  const today = box.querySelector("[data-visits-today]");
  if (!total || !today) return;
  let storage = session(), memory;
  let inView = false, pending = false, failed = "";

  function read(now) {
    let data = memory;
    if (storage) {
      try { data = JSON.parse(storage.getItem(KEY)); }
      catch { storage = null; }
    }
    if (valid(data) && Number.isSafeInteger(data.updated) && Number.isSafeInteger(data.active)
        && data.updated > 0 && data.updated <= data.active && data.active <= now
        && day(data.updated) === day(now)) return data;
    return {};
  }
  function save({ active, updated, today, total }) {
    memory = { active, updated, today, total };
    try { storage?.setItem(KEY, JSON.stringify(memory)); }
    catch { storage = null; }
  }

  function show(data) {
    total.textContent = data.total.toLocaleString("zh-TW");
    today.textContent = data.today.toLocaleString("zh-TW");
    box.hidden = false;
  }
  async function refresh() {
    if (document.visibilityState !== "visible" || pending) return;
    const now = Date.now();
    if (failed === day(now)) return;
    const data = read(now);
    if (valid(data)) show(data);
    else box.hidden = true;
    const count = storage && (!data.active || now - data.active >= SESSION);
    if (!count) {
      if (data.active) save({ ...data, active: now });
      if (!inView || (data.updated && now - data.updated < FRESH)) return;
    }
    pending = true;
    try {
      const response = await fetch("/api/visits", {
        method: count ? "POST" : "GET", headers: count ? { "X-Visit": "1" } : {},
        credentials: "omit", referrerPolicy: count ? "origin" : "no-referrer",
        mode: "same-origin", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw new Error();
      const reply = await response.json();
      const updated = Date.now();
      if (!valid(reply) || reply.day !== day(updated)) throw new Error();
      show(reply);
      save({ active: updated, updated, today: reply.today, total: reply.total });
    } catch {
      // 回應中斷時可能已經計次，本頁不自動重送。
      failed = day(now);
    } finally {
      pending = false;
    }
  }

  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
  // 容器尚無數字時隱藏，觀察仍有高度的頁尾。
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(entries => {
      inView = entries.at(-1).isIntersecting;
      if (inView) refresh();
    }).observe(box.closest("footer") || box.parentElement);
  } else inView = true;
  refresh();
}

const visits = document.querySelector("[data-visits]");
if (visits && location.origin === "https://admittracetw.com") init(visits);
