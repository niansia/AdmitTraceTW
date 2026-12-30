// 口袋名單：考生自己挑出來比較的系組，只存在這台裝置。存的是公開的校系識別碼，不含級分。
import { h, store } from "./core.js";

const KEY = "at.pocket";
export const getPocket = () => {
  const list = store.get(KEY, []);
  return Array.isArray(list) ? list.filter(id => typeof id === "string") : [];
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

/** 加入／移出名單的按鈕，狀態用文字和勾選符號表示，不只靠顏色。 */
export function pocketButton(id, name) {
  const button = h("button", { type: "button", class: "pocket", "data-pocket": id });
  button.paint = (list = getPocket()) => {
    const on = list.includes(id);
    button.setAttribute("aria-pressed", String(on));
    button.setAttribute("aria-label", (on ? "從口袋名單移出 " : "放進口袋名單 ") + name);
    button.textContent = on ? "✓ 已收" : "＋ 收藏";
  };
  button.addEventListener("click", () => togglePocket(id));
  button.paint();
  return button;
}
