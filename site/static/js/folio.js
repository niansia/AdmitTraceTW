// 索引標籤：同一頁的內容分成幾份，一次只看一份。HTML 由 pages.folio() 和 pages.folio_page() 產生。
// 標籤本身是錨點連結。網址的 # 指到收起來的內容時，會先翻到那一份再捲過去。
import { hideTip } from "./core.js";

function setup(nav) {
  const tabs = [...nav.querySelectorAll('a[href^="#"]')];
  const pages = tabs.map(a => document.getElementById(a.hash.slice(1)));
  let current = Math.max(0, pages.findIndex(p => !p.hidden));

  function select(index, focus = false) {
    current = index;
    hideTip();
    tabs.forEach((tab, i) => {
      const on = i === index;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      if (on) pages[i].removeAttribute("hidden");
      else pages[i].setAttribute("hidden", "until-found");
    });
    if (focus) tabs[index].focus({ preventScroll: true });
    // 標籤多到要橫向捲動時，讓目前這一個露出來
    nav.scrollTo?.({ left: tabs[index].offsetLeft - 40, behavior: "smooth" });
  }
  function turn(index, focus) {
    select(index, focus);
    // 換一份不多留一筆上一頁紀錄；已經捲過頭時回到這一份的開頭
    history.replaceState(history.state, "", index ? tabs[index].hash : location.pathname + location.search);
    if (nav.getBoundingClientRect().top < 90) pages[index].scrollIntoView();
  }

  nav.setAttribute("role", "tablist");
  tabs.forEach((tab, i) => {
    tab.id ||= "tab-" + pages[i].id;
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", pages[i].id);
    pages[i].setAttribute("role", "tabpanel");
    pages[i].setAttribute("aria-labelledby", tab.id);
    // 瀏覽器在頁面中尋找或跳到錨點時，會自己打開收起來的內容
    pages[i].addEventListener("beforematch", () => select(i));
    tab.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      turn(i);
    });
    tab.addEventListener("keydown", event => {
      const next = { ArrowRight: (i + 1) % tabs.length, ArrowLeft: (i + tabs.length - 1) % tabs.length,
        Home: 0, End: tabs.length - 1 }[event.key];
      if (next == null) return;
      event.preventDefault();
      turn(next, true);
    });
  });
  select(current);
  return target => {
    const index = target ? pages.findIndex(p => p.contains(target)) : 0;
    if (index >= 0 && index !== current) select(index);
  };
}

/** 頁面有索引標籤時啟用，並處理網址上的錨點。 */
export function initFolio() {
  const reveal = [...document.querySelectorAll("[data-folio]")].map(setup);
  // 網址的 # 可能被改壞，解不開時當作沒有錨點
  const anchor = () => {
    try { return document.getElementById(decodeURIComponent(location.hash.slice(1))); } catch { return null; }
  };
  const follow = () => {
    const target = location.hash.length > 1 && anchor();
    // 按上一頁回到沒有 # 的網址，就是回到第一份
    if (!target) { if (location.hash.length < 2) reveal.forEach(open => open(null)); return; }
    reveal.forEach(open => open(target));
    // 收在說明裡的內容也一起打開
    for (let box = target.closest("details"); box; box = box.parentElement.closest("details")) box.open = true;
    const first = target.matches("[data-open-first]") && target.querySelector("details");
    if (first) first.open = true;
    target.scrollIntoView();
  };
  addEventListener("hashchange", follow);
  follow();
}
