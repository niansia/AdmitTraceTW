// 進入點：每頁都有的東西（主題、搜尋），再依頁面載入對應模組

import { initSearch, initSearchSheet } from "./search.js";
import { backLink } from "./trail.js";
import { getScores, h } from "./core.js";
import { getPocket } from "./pocket.js";
import { initFolio } from "./folio.js";

/** 右上角的配色：自動、淺色、深色。選自動就不留紀錄，畫面跟著瀏覽器走，瀏覽器切換時也會立刻跟上。 */
function initTheme() {
  const root = document.documentElement, pick = document.querySelector(".theme-pick");
  const button = pick.querySelector("[data-theme-open]"), menu = pick.querySelector(".theme-menu");
  const metas = [...document.querySelectorAll('meta[name="theme-color"]')], auto = metas.map(m => m.content);
  const known = value => ["light", "dark"].includes(value) ? value : "";
  function show(theme) {
    if (theme) root.dataset.theme = theme;
    else delete root.dataset.theme;
    // 手機瀏覽器的網址列顏色跟著使用者選的配色，選自動時還給瀏覽器決定
    const color = theme && getComputedStyle(root).getPropertyValue("--paper").trim();
    metas.forEach((m, i) => { m.content = color || auto[i]; });
    for (const input of menu.querySelectorAll("input")) input.checked = input.value === theme;
    button.setAttribute("aria-label", "畫面配色：" + { light: "淺色", dark: "深色", "": "自動" }[theme]);
  }
  function open(on) {
    menu.hidden = !on;
    button.setAttribute("aria-expanded", String(on));
    if (on) menu.querySelector(":checked").focus({ focusVisible: false });
  }
  // 別的分頁改了配色，或按上一頁拿出舊畫面時，以這台裝置記住的為準
  const reload = () => { try { show(known(localStorage.getItem("at.theme"))); } catch { /* 讀不到就維持現在的樣子 */ } };
  show(known(root.dataset.theme));
  button.addEventListener("click", () => open(menu.hidden));
  menu.addEventListener("change", event => {
    const theme = known(event.target.value);
    show(theme);
    try {
      if (theme) localStorage.setItem("at.theme", theme);
      else localStorage.removeItem("at.theme");
    } catch { /* 無法儲存就只套用這次 */ }
  });
  // 用滑鼠或手指選完就收起來，用方向鍵可以一路試下去
  menu.addEventListener("click", event => { if (event.detail && event.target.closest("label")) setTimeout(() => open(false), 180); });
  pick.addEventListener("keydown", event => {
    if (menu.hidden || !["Escape", "Enter"].includes(event.key) || event.target === button && event.key === "Enter") return;
    event.preventDefault();
    open(false);
    button.focus();
  });
  pick.addEventListener("focusout", event => { if (event.relatedTarget && !pick.contains(event.relatedTarget)) open(false); });
  document.addEventListener("pointerdown", event => { if (!menu.hidden && !pick.contains(event.target)) open(false); });
  window.addEventListener("storage", event => { if (!event.key || event.key === "at.theme") reload(); });
  window.addEventListener("pageshow", event => { if (event.persisted) reload(); });
}

/** 只有中間的連結會滑動。保留手勢捲動，也能用方向按鈕整排翻頁。 */
function initTabbar() {
  const links = document.querySelector(".tabbar-links");
  if (!links) return;
  const bar = links.parentElement;
  const prev = bar.querySelector(".tabbar-prev"), next = bar.querySelector(".tabbar-next");
  const current = links.querySelector('[aria-current="page"]');
  const minWidth = 55; // 360px 手機扣掉兩個箭頭和留言板後，還能放四項。
  function update() {
    prev.disabled = links.scrollLeft <= 1;
    next.disabled = links.scrollLeft + links.clientWidth >= links.scrollWidth - 1;
  }
  function layout() {
    if (!bar.clientWidth) return;
    // 先量沒有箭頭時的寬度，避免剛好能放下整排時仍留著箭頭。
    prev.hidden = next.hidden = true;
    const count = links.childElementCount;
    if (links.clientWidth < count * minWidth) prev.hidden = next.hidden = false;
    const visible = Math.max(1, Math.min(count, Math.floor(links.clientWidth / minWidth)));
    links.style.setProperty("--tab-width", 100 / visible + "%");
    if (current) {
      const index = [...links.children].indexOf(current);
      links.scrollLeft = Math.max(0, index - visible + 1) * links.clientWidth / visible;
    }
    update();
  }
  function move(direction) {
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    links.scrollBy({ left: direction * links.clientWidth, behavior: reduced ? "instant" : "smooth" });
  }
  prev.addEventListener("click", () => move(-1));
  next.addEventListener("click", () => move(1));
  // 外接鍵盤可從任一箭頭或連結逐項移動，Tab 仍能離開選單。
  bar.addEventListener("keydown", event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    const items = [...bar.querySelectorAll("a")];
    const step = event.key === "ArrowLeft" ? -1 : 1;
    const index = event.target === prev ? 0 : event.target === next ? links.childElementCount - 1
      : items.indexOf(event.target) + step;
    event.preventDefault();
    items[index]?.focus();
  });
  links.addEventListener("scroll", update, { passive: true });
  if ("ResizeObserver" in window) new ResizeObserver(layout).observe(bar);
  else window.addEventListener("resize", layout);
  layout();
}

initTheme();
initTabbar();
// 不小心貼上一大段文字時，搜尋不會卡住整個畫面。校名加系名最長也不到 40 個字。
document.querySelectorAll("input[type=search]").forEach(input => { if (input.maxLength < 0) input.maxLength = 60; });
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
  school: "./table.js", group: "./table.js", advice: "./advice.js", submit: "./submit.js", criteria: "./criteria.js",
  interviews: "./interviews.js", live: "./live.js", flag: "./flag.js", board: "./board.js", admin: "./admin.js" };
// 先讓各頁決定要顯示哪一年，再依網址的錨點翻到指定的內容
// 網路中斷或程式出錯時說清楚，頁面上原本就有的資料仍然看得到
function broken(error) {
  console.error(error);
  document.getElementById("main").prepend(h("p", { class: "page-alert", role: "alert" }, "這一頁有些功能沒有載入成功。",
    h("button", { type: "button", class: "link-btn", onclick: () => location.reload() }, "重新整理")));
}
if (modules[page]) import(modules[page]).then(m => m.init()).catch(broken).finally(initFolio);
else initFolio();
// 計數失敗時保留靜態頁尾，不影響搜尋、劃卡和落點。
if (document.querySelector("[data-visits]")) import("./visits.js").catch(() => {});
// 校系頁的 116 年回報是附加的，載入失敗不影響門檻
if (page !== "live" && document.querySelector("[data-live]")) import("./live.js").then(m => m.init()).catch(console.error);
