// 清單的瀏覽狀態，讓重新整理、上一頁和分享網址都回到同一個畫面。
// 公開的篩選條件放網址。打的字、展開的項目和捲動位置放在這一筆瀏覽紀錄（history.state），關掉分頁就消失。
// 級分不經過這裡：它只在 localStorage，不能出現在網址或任何請求裡。

export const params = () => new URLSearchParams(location.search);
export const memo = () => history.state?.at || {};

/**
 * @param patch  放在瀏覽紀錄裡的內容（q、y、open…）
 * @param query  放在網址的公開條件；空值會從網址移除
 * @param opts.push 新增一筆紀錄，讓「上一頁」能回到改變前的畫面
 * @param opts.hash 指定錨點，不給就保留原本的
 */
export function save(patch = {}, query = {}, { push = false, hash } = {}) {
  const url = new URL(location.href);
  for (const [key, value] of Object.entries(query)) {
    if (value == null || value === "" || value === false) url.searchParams.delete(key);
    else url.searchParams.set(key, value === true ? "1" : value);
  }
  if (hash != null) url.hash = hash;
  else if (push) url.hash = "";
  try {
    if (push) {
      history.replaceState({ ...history.state, at: { ...memo(), y: Math.round(scrollY) } }, "");
      history.pushState({ at: patch }, "", url);
    } else history.replaceState({ ...history.state, at: { ...memo(), ...patch } }, "", url);
  } catch { /* 部分瀏覽器限制短時間內的次數，漏記一次不影響操作 */ }
}

/** 還原搜尋框。網路慢的時候，考生會在程式載入前就開始打字，沒有紀錄時要留著那些字並記下來，不能清掉。 */
export function recall(input) {
  const { q } = memo();
  if (typeof q === "string") input.value = q;
  else if (input.value) save({ q: input.value.trim() });
}

/** 記住捲動位置。清單由程式產生的頁面，瀏覽器自己還原不到正確的高度。 */
export function keepScroll() {
  let timer;
  const store = () => save({ y: Math.round(scrollY) });
  addEventListener("scroll", () => { clearTimeout(timer); timer = setTimeout(store, 180); }, { passive: true });
  // 點連結離開前立刻記一次，不等捲動停下來
  document.addEventListener("click", event => {
    if (event.target.closest("a[href]")) { clearTimeout(timer); store(); }
  }, true);
}

export function restoreScroll() {
  const { y } = memo();
  if (y > 0) scrollTo({ top: y, behavior: "instant" });
}

/** 從上一頁、下一頁或重新整理回來時，才還原捲動位置。 */
export function returning() {
  const type = performance.getEntriesByType?.("navigation")[0]?.type;
  return type === "back_forward" || type === "reload";
}

const FROM = [["/placement/", "回落點分析"], ["/check/", "回劃卡試算"], ["/over/", "回超篩回報"], ["/live/", "回即時回報"], ["/board/", "回留言板"], ["/advice/", "回學長姐的話"],
  ["/criteria/", "回篩選標準"], ["/interviews/", "回面試題庫"], ["/s/", "回學校清單"], ["/g/", "回學群清單"], ["/m/", "回學類介紹"], ["/intro/", "回校系介紹"], ["/d/", "回上一個校系"]];

/** 從清單點進來的頁面，在路徑列放一個「回到剛才」的按鈕，效果和瀏覽器的上一頁相同。 */
export function backLink(crumbs) {
  let from;
  try { from = new URL(document.referrer); } catch { return; }
  if (!crumbs || from.origin !== location.origin || from.pathname === location.pathname) return;
  const label = FROM.find(([path]) => from.pathname.startsWith(path))?.[1];
  if (!label) return;
  const a = document.createElement("a");
  a.className = "crumb-back";
  a.href = from.href;
  a.textContent = "← " + label;
  let leaving = false;
  a.addEventListener("click", event => {
    // 另開分頁進來的沒有上一頁，直接走連結
    if (history.length < 2 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    leaving = true;
    history.back();
  });
  // 本頁點過錨點時會多出幾筆同頁紀錄，一路退到真正離開為止
  addEventListener("popstate", () => { if (leaving) history.back(); });
  crumbs.prepend(a);
}
