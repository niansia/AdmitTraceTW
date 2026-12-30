// 分享目前這一頁。手機用系統的分享選單，其他裝置複製網址。只帶頁面位置和學年度，不含級分。
import { h, s } from "./core.js";

/** @param link 回傳要分享的網址 @param title 分享選單上的標題 */
export function shareButton(link, title) {
  const text = h("span", { role: "status" }, "分享");
  let timer;
  const say = words => {
    text.textContent = words;
    clearTimeout(timer);
    timer = setTimeout(() => { text.textContent = "分享"; }, 2400);
  };
  return h("button", { type: "button", class: "share-btn", onclick: async () => {
    const url = link();
    if (navigator.share && matchMedia("(pointer: coarse)").matches) {
      // 使用者關掉選單也會丟例外，不用提示
      try { await navigator.share({ title, url }); } catch { /* 沒有分享 */ }
      return;
    }
    try {
      await navigator.clipboard.writeText(url);
      say("已複製連結");
    } catch { say("請複製網址列"); }
  } }, s("svg", { class: "ic ic-sm", viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "1.8",
    "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" },
  s("path", { d: "M12 15V4M8 7.5 12 3.5l4 4M7 11H5v9h14v-9h-2" })), text);
}
