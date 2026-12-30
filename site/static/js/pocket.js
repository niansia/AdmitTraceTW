// 口袋名單：考生自己挑出來比較的系組，只存在這台裝置。存的是公開的校系識別碼，不含級分。
import { h, s, store, isCode } from "./core.js";

const KEY = "at.pocket";
export const getPocket = () => {
  const list = store.get(KEY, []);
  return Array.isArray(list) ? list.filter(isCode).slice(0, 500) : [];
};
function put(list) {
  if (list.length) store.set(KEY, list);
  else store.remove(KEY);
  window.dispatchEvent(new CustomEvent("at:pocket", { detail: list }));
}
export const clearPocket = () => put([]);
export function togglePocket(id) {
  const list = getPocket();
  put(list.includes(id) ? list.filter(x => x !== id) : [...list, id]);
}

/** 加入／移出名單的書籤按鈕。收進名單時整個填滿，空心和實心分得出來，不只靠顏色。 */
export function pocketButton(id, name) {
  const button = h("button", { type: "button", class: "pocket", "data-pocket": id },
    s("svg", { class: "ic", viewBox: "0 0 24 24", "aria-hidden": "true" }, s("path", { d: "M6.5 4h11v16l-5.5-4.2L6.5 20z" })));
  button.paint = (list = getPocket()) => {
    const on = list.includes(id);
    button.setAttribute("aria-pressed", String(on));
    button.setAttribute("aria-label", (on ? "從口袋名單移出 " : "放進口袋名單 ") + name);
    button.title = on ? "已在口袋名單，再按一次移出" : "放進口袋名單";
  };
  button.addEventListener("click", () => togglePocket(id));
  button.paint();
  return button;
}
