// 口袋名單：考生自己挑出來比較的系組，只存在這台裝置。存的是公開的校系識別碼，不含級分。
import { h, s, store, isCode } from "./core.js";

const KEY = "at.pocket";
const LIMIT = 500;
export const getPocket = () => {
  const list = store.get(KEY, []);
  return Array.isArray(list) ? [...new Set(list.filter(isCode))].slice(0, LIMIT) : [];
};
function put(list) {
  if (list.length) store.set(KEY, list);
  else store.remove(KEY);
  const saved = getPocket();
  if (saved.length !== list.length || list.some((id, i) => saved[i] !== id)) {
    window.alert("口袋名單未能儲存，請檢查瀏覽器是否允許本站儲存資料。");
    return false;
  }
  window.dispatchEvent(new CustomEvent("at:pocket", { detail: list }));
  return true;
}
// 從任何頁面移出收藏時同時移出志願，避免日後再次收藏時自動入選。
export const planKey = year => "at.plan." + year;
const PLAN_KEY = planKey(116);
let beforeClear = null;
function trimPlan(test) {
  const old = store.get(PLAN_KEY, []);
  if (!Array.isArray(old)) return;
  const kept = old.filter(id => isCode(id) && test(id));
  if (kept.length) store.set(PLAN_KEY, kept);
  else store.remove(PLAN_KEY);
}
export function clearPocket() {
  beforeClear = store.get(PLAN_KEY, []);
  if (!put([])) { beforeClear = null; return false; }
  trimPlan(id => id.startsWith("116-stage-"));
  return true;
}
export function restorePocket(list) {
  if (getPocket().length) return false;
  const old = beforeClear;
  beforeClear = null;
  if (!put(list)) return false;
  if (Array.isArray(old) && old.length) {
    const current = store.get(PLAN_KEY, []);
    if (JSON.stringify(current) === JSON.stringify(old.filter(x => typeof x === "string" && x.startsWith("116-stage-")))) {
      store.set(PLAN_KEY, old);
      window.dispatchEvent(new CustomEvent("at:plan"));
    }
  }
  return true;
}
export function togglePocket(id) {
  if (!isCode(id)) return;
  const list = getPocket();
  if (!list.includes(id) && list.length >= LIMIT) {
    window.alert("口袋名單最多可收藏 " + LIMIT + " 個系組，請先移出其他系組。");
    return;
  }
  const remove = list.includes(id);
  if (put(remove ? list.filter(x => x !== id) : [...list, id]) && remove) trimPlan(x => x !== id);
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
