// 進入點：每頁都有的東西（主題、搜尋），再依頁面載入對應模組

import { initSearch, initSearchSheet } from "./search.js";
import { backLink } from "./trail.js";
import { getScores } from "./core.js";
import { getPocket } from "./pocket.js";

function initTheme() {
  const root = document.documentElement;
  // 手機瀏覽器的網址列顏色跟著使用者選的主題，不跟系統
  const syncColor = () => {
    const color = getComputedStyle(root).getPropertyValue("--paper").trim();
    document.querySelectorAll('meta[name="theme-color"]').forEach(m => { m.content = color; });
  };
  if (root.dataset.theme) syncColor();
  document.querySelectorAll("[data-theme-toggle]").forEach(btn => btn.addEventListener("click", () => {
    const current = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = current === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    syncColor();
    try { localStorage.setItem("at.theme", next); } catch { /* 無法儲存就只套用這次 */ }
  }));
}

initTheme();
document.querySelectorAll("[data-search]").forEach(initSearch);
initSearchSheet();
backLink(document.querySelector(".crumbs"));

// 按上一頁時瀏覽器可能直接拿出凍結的舊畫面，或同時開著兩個分頁。級分和口袋名單以這台裝置最新的為準。
function refresh() {
  window.dispatchEvent(new CustomEvent("at:scores", { detail: getScores() }));
  window.dispatchEvent(new CustomEvent("at:pocket", { detail: getPocket() }));
}
window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
window.addEventListener("storage", event => { if (!event.key || ["at.scores", "at.pocket"].includes(event.key)) refresh(); });

const page = document.body.dataset.page;
const modules = { home: "./home.js", over: "./over.js", dept: "./dept.js", check: "./check.js", placement: "./placement-page.js",
  school: "./table.js", group: "./table.js", advice: "./advice.js", submit: "./submit.js" };
if (modules[page]) import(modules[page]).then(m => m.init());
