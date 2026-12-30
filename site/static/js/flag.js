// 檢舉一項即時回報。只能選原因和附截圖，沒有自由文字。通過真人驗證後才送出，內容放在請求本文。
import { h, comboLabel, loadJSON } from "./core.js";
import { fetchList } from "./live.js";
import { screenshot } from "./shot.js";
import { askHuman, loadTurnstile, post } from "./submit.js";

const FAILED = {
  gone: "這一項已經不在清單上，不用再檢舉。",
  rate: "這個網路送出太多次，請等一分鐘再試。",
  network: "這個網路今天檢舉太多次了，請明天再試。",
  turnstile: "真人驗證沒有完成，還沒送出。可以再按一次。",
  closed: "現在不是收件時間，沒有送出。",
  image: "這張截圖處理不了，沒有送出。請裁掉多餘的部分再試，或移除圖片後送出。",
};
export const failure = code => Object.hasOwn(FAILED, code) ? FAILED[code] : "沒有送出成功，請稍後再試一次。";

export async function init() {
  const get = name => document.getElementById("flag-" + name);
  const state = get("state"), form = get("form"), items = get("items"), send = get("send"), human = get("human"), done = get("done");
  if (document.documentElement.dataset.open == null) return;
  const code = new URLSearchParams(location.search).get("dept");
  const picked = name => form.querySelector(`input[name="${name}"]:checked`)?.value;
  let rows, asked = "", widget, busy = false;
  try { asked = decodeURIComponent(location.hash.slice(1)); } catch { /* 網址被截斷時改由考生自己選 */ }
  if (!/^\d{6}$/.test(code ?? "")) {
    state.replaceChildren("請先到", h("a", { href: "/live/" }, "即時回報"), "找到那一項，再按旁邊的「檢舉」。");
    return;
  }
  state.textContent = "載入中…";
  try {
    rows = (await fetchList()).rows.filter(row => row.code === code);
  } catch {
    state.textContent = "暫時讀不到回報，請稍後重新整理。";
    return;
  }
  const names = (await loadJSON("/static/data/submit/116.json").catch(() => null))?.rows ?? {};
  const dept = Object.hasOwn(names, code) ? names[code] : null;
  state.textContent = (dept ? `${dept.school} ${dept.name}` : "代碼 " + code) + (rows.length ? "" : "　目前沒有公開的回報。");
  if (!rows.length) return;
  items.append(...rows.map(row => h("label", null, h("input", { type: "radio", name: "item", value: row.id, checked: row.id === asked || rows.length === 1 }),
    `${comboLabel(row.subjects)} ${row.value} 級分，${row.n} 筆`)));
  form.hidden = false;
  const ready = () => { send.disabled = busy || !picked("item") || !picked("reason") || !shot.ready(); };
  const shot = screenshot(ready);
  function say(bad, text) {
    done.classList.toggle("is-bad", bad);
    done.replaceChildren(...[text].flat().filter(Boolean));
  }
  form.addEventListener("change", () => { say(false, ""); ready(); });
  ready();
  send.addEventListener("click", async () => {
    const row = rows.find(r => r.id === picked("item")), reason = picked("reason");
    if (busy || !row || !reason || !shot.ready()) return;
    busy = true;
    ready();
    form.inert = true;
    say(false, "正在確認你不是機器人，出現核取方塊時請勾選。");
    let failed = "image", image, reply;
    try {
      image = await shot.data();
      failed = "turnstile";
      const token = await askHuman(await loadTurnstile(), human, "flag", id => { widget = id; });
      say(false, "送出中…");
      reply = await post("/api/flag", JSON.stringify({ format: "admittrace.flag.v1", year: 116, key: row.dept, subjects: row.subjects,
        value: row.value, reason, ...(image && { image }) }), token);
      failed = reply.flagged === true ? "" : reply.error || "failed";
    } catch { /* 驗證沒有載入或沒有通過 */ }
    if (widget !== undefined) window.turnstile.remove(widget);
    widget = undefined;
    busy = form.inert = false;
    ready();
    if (failed) say(true, failure(failed));
    else {
      form.hidden = true;
      shot.clear();
      say(false, ["已送出檢舉，這一項會排進待審。", image && !reply.image && "不過這次的截圖沒有留下，可能是這一項今天已經檢舉過。",
        h("a", { href: "/submit/?dept=" + code }, "填寫你看到的級分"), h("a", { href: "/live/" }, "回即時回報")]);
    }
    done.focus();
  });
}
