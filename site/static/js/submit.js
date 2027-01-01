// 回報只從結果備註抄錄，不存取全站答案卡。
// 建站時設定了 Turnstile 網站金鑰，才會出現「送出」。沒設定時這一頁只能下載，不傳送任何內容。
import { h, loadJSON, normalizeText, matches } from "./core.js";

export function isOpen(year, opens, now = Date.now()) {
  return year === 116 && now >= Date.parse(opens);
}

/** 離放榜還有多久，拆成天、時、分、秒。不滿一秒算一秒，歸零的那一刻就是開放的時間。 */
export function timeLeft(opens, now = Date.now()) {
  const left = Math.max(0, Math.ceil((Date.parse(opens) - now) / 1000)) || 0;
  return { day: Math.floor(left / 86400), hour: Math.floor(left / 3600) % 24, minute: Math.floor(left / 60) % 60, second: left % 60 };
}

/** 放榜前的倒數：跳出來的視窗和頁首各一份，每秒更新。 */
function startCountdown(opens, opened) {
  const dialog = document.getElementById("sub-count"), line = document.querySelector("[data-count-line]");
  if (!dialog) return;
  const pad = n => String(n).padStart(2, "0");
  function draw() {
    const left = timeLeft(opens);
    for (const [name, n] of Object.entries(left)) {
      const box = dialog.querySelector(`[data-count="${name}"]`), text = pad(n);
      if (box.textContent !== text) box.replaceChildren(...[...text].map(digit => h("i", null, digit)));
    }
    line.textContent = `${left.day} 天 ${pad(left.hour)} 時 ${pad(left.minute)} 分 ${pad(left.second)} 秒`;
    if (Date.now() >= Date.parse(opens)) return opened();
    // 對準下一次整秒，不會愈跑愈慢，也不會跳秒
    setTimeout(draw, (Date.parse(opens) - Date.now()) % 1000 + 5);
  }
  draw();
  line.parentElement.hidden = false;
  dialog.querySelector("[data-count-close]").addEventListener("click", () => {
    dialog.close();
    if (Date.now() >= Date.parse(opens)) document.getElementById("sub-start").scrollIntoView();
  });
  // 點視窗外面也能關
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
  dialog.showModal();
}

export function makeRecord(data, key, step, input, checked = []) {
  const row = data?.rows[key];
  let item = row?.items?.find(([n]) => String(n) === step);
  if (data?.provisional && data.year === 116 && /^[0-9]{6}$/.test(key) && step === "0") {
    const selected = ["國", "英", "數A", "數B", "自", "社"].filter(s => checked.includes(s));
    if (!selected.length || selected.length !== checked.length) throw new Error("請勾選備註中的採計科目。");
    item = [0, selected.join("+"), null];
  }
  if (!item) throw new Error("請選出備註列明的科目與項次。");
  const raw = input.trim().replace(/[０-９]/g, c => String(c.charCodeAt(0) - 0xff10));
  if (!/^(0|[1-9]\d?)$/.test(raw)) throw new Error("請輸入備註上的整數級分，不要填倍率或小數。");
  const [index, subjects, values] = item;
  if (values === null && Number(raw) > 15 * checked.length) throw new Error("合計級分超過所選科目的滿級分。");
  if (values !== null && !values.includes(Number(raw))) {
    throw new Error("這個級分與當年檢定、倍率或末關同分條件不符。請重新核對年度、系組及備註，勿改填推測值。");
  }
  return { format: data.format, year: data.year, key, step: index, subjects, value: Number(raw),
    source: "own_over_note" };
}

export function searchRows(rows, query) {
  const q = normalizeText(query);
  if (!q) return rows;
  if (/^\d+$/.test(q)) return rows.filter(([, r]) => r.code.startsWith(q));
  const direct = [], partial = [];
  for (const entry of rows) {
    const [, r] = entry;
    const full = normalizeText(r.school + r.name);
    if (full.includes(q) || normalizeText(r.short).includes(q)) direct.push(entry);
    else if (matches(q, full)) partial.push(entry);
  }
  return direct.length ? direct : partial;
}

const TURNSTILE = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
const FAILED = {
  closed: "現在不是收件時間，這筆沒有送出。",
  rate: "這個網路送出太多次，請等一分鐘再試，或改為下載。",
  human: "真人驗證沒有完成，這筆還沒送出。可以再按一次「送出」，或改為下載。",
  network: "這個網路今天送出的回報太多了，這筆沒有送出。請換成行動網路再試，或改為下載。",
  busy: "現在太多人在用，請過一分鐘再送一次，或改為下載。",
  full: "今天的收件數已滿，這筆沒有送出。請明天再試，或改為下載。",
  year: "填寫規則已更新，請重新整理後再填一次，或改為下載。",
  receipt: "這個回報編號已經用過，請重新核對內容後再送一次。",
  minimum: "這個級分和官方公布的最低級分對不起來，沒有送出。請再核對系組、科目和備註上的數字。",
  none: "官方結果顯示這個系組今年沒有做超額篩選，沒有送出。請再核對系組。",
};
FAILED.turnstile = FAILED.human;
FAILED.dept = FAILED.step = FAILED.value = FAILED.subjects = FAILED.format = FAILED.year;
export const failure = code => Object.hasOwn(FAILED, code) ? FAILED[code] :
  "沒有送出成功，填寫內容還在。可以再送一次，同一筆不會重複計入，也可以改為下載。";

/** 送到收件端，回傳它的答覆。內容放在請求本文，不進網址，也不帶 cookie。讀不懂的答覆一律當作失敗。 */
export async function post(path, body, token, request = fetch) {
  try {
    const response = await request(path, { method: "POST", body, credentials: "omit", cache: "no-store", redirect: "error",
      headers: { "Content-Type": "application/json", "X-Turnstile-Token": token }, signal: AbortSignal.timeout(body.length > 5000 ? 90000 : 20000) });
    const reply = await response.json();
    return response.ok ? { ...reply } : { error: typeof reply.error === "string" ? reply.error : "failed" };
  } catch {
    return { error: "failed" };
  }
}

/** 送出一筆，成功時回傳空字串，否則回傳錯誤代碼。只有收件端回覆同一個編號才算成功，其他網頁或攔截畫面都不算。 */
export async function deliver(body, token, request) {
  const reply = await post("/api/submit", body, token, request);
  return reply.receipt === JSON.parse(body).receipt ? "" : reply.error || "failed";
}

let policy, loading;
/** 本站不准把文字當成程式網址。這裡只開一個例外，而且只會給出上面那個固定網址。 */
export function loadTurnstile() {
  policy ??= window.trustedTypes?.createPolicy("at-turnstile", { createScriptURL: () => TURNSTILE });
  return loading ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = policy ? policy.createScriptURL("") : TURNSTILE;
    script.addEventListener("load", () => resolve(window.turnstile));
    script.addEventListener("error", () => {
      script.remove();
      loading = undefined;   // 下次按「送出」時重新載入
      reject(new Error("turnstile"));
    });
    document.head.append(script);
  });
}

/** 畫出驗證框，等一次性的權杖。hold 收下驗證框的編號，用完才能移除。 */
export const askHuman = (turnstile, box, action, hold) => new Promise((resolve, reject) => {
  hold(turnstile.render(box, { sitekey: box.dataset.sitekey, action, language: "zh-tw", "response-field": false,
    size: box.clientWidth < 300 ? "compact" : "flexible", theme: document.documentElement.dataset.theme || "auto",
    retry: "never", "refresh-expired": "never", callback: resolve,
    "error-callback": () => { reject(new Error("turnstile")); return true; } }));
});

export function init() {
  const get = suffix => document.getElementById("sub-" + suffix);
  const origin = get("origin"), info = get("info"), form = get("form"), year = get("year");
  const find = get("find"), query = get("query"), dept = get("dept"), detail = get("detail");
  const values = get("values"), step = get("step"), score = get("score"), error = get("error");
  const confirm = get("confirm"), agree = get("agree"), save = get("save"), done = get("done");
  const opens = get("opens").dateTime, state = get("state"), checks = get("subjects");
  const send = get("send"), human = get("human"), actions = get("actions");   // 前兩個在線上收件時才有
  const open = () => isOpen(Number(year.value), opens);
  const rowFor = key => data?.rows[key] ?? (data?.provisional && /^\d{6}$/.test(key) ?
    { code: key, school: "簡章索引未收錄", name: "校系與分列待查" } : null);
  const option = (value, text) => h("option", { value }, text);
  const name = r => r.code + " · " + r.school + " " + r.name;
  // 從校系頁點進來時，網址帶著當年代碼，只用來先填搜尋欄
  let asked = new URLSearchParams(location.search).get("dept");
  let data, rows = [], generation = 0, reviewed = null, receipt;
  let attempt = 0, widget, busy = false;
  const selected = () => origin.querySelector(":checked")?.value;
  // 填到哪一步，和畫面上目前看得到的欄位一致
  function progress() {
    const at = !confirm.hidden ? 3 : !values.hidden ? 2 : !form.hidden && !find.hidden ? 1 : 0;
    [...get("steps").children].forEach((li, i) => {
      li.classList.toggle("is-done", i < at);
      if (i === at) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
    });
  }
  function buttons() {
    const ready = agree.checked && !!reviewed;
    save.disabled = !ready;
    if (send) send.disabled = !ready || busy;
  }
  function say(bad, ...text) {
    done.classList.toggle("is-bad", bad);
    done.replaceChildren(...text);
  }
  /** 停掉還沒送出的那一次。內容、同意或做法改變時，先前的驗證就不能再用。 */
  function cancel() {
    attempt++;
    busy = form.inert = origin.inert = false;
    if (widget !== undefined) window.turnstile.remove(widget);
    widget = undefined;
    say(false);
  }
  function invalidate() {
    cancel();
    reviewed = null;
    receipt = null;
    confirm.hidden = true;
    actions.hidden = false;
    agree.checked = false;
    buttons();
    error.textContent = "";
    score.removeAttribute("aria-invalid");
    step.removeAttribute("aria-invalid");
  }
  function clearRow() {
    invalidate();
    detail.replaceChildren();
    values.hidden = true;
    checks.hidden = true;
    checks.querySelectorAll("input").forEach(el => { el.checked = false; });
    step.parentElement.hidden = false;
    score.value = "";
    step.replaceChildren(option("", "請對照備註選擇"));
  }
  function updateList() {
    clearRow();
    const found = searchRows(rows, query.value);
    const code = normalizeText(query.value);
    if (!found.length && data?.provisional && /^\d{6}$/.test(code)) found.push([code, rowFor(code)]);
    dept.replaceChildren(option("", found.length ? "請選擇系組（" + found.length + " 筆）" : "查無結果，請改用當年代碼"),
      ...found.map(([key, row]) => option(key, name(row))));
    dept.disabled = !found.length;
  }
  async function changeYear() {
    const id = ++generation;
    data = null;
    rows = [];
    clearRow();
    find.hidden = true;
    query.value = "";
    dept.replaceChildren();
    info.replaceChildren();
    const y = Number(year.value);
    if (!open() || selected() !== "over") return;
    info.textContent = "正在載入當年校系…";
    try {
      const response = await loadJSON("/static/data/submit/" + y + ".json");
      if (id !== generation) return;
      if (!open() || response.year !== y || response.format !== "admittrace.over.v2") throw new Error();
      data = response;
      rows = Object.entries(data.rows).sort((a, b) => a[1].code.localeCompare(b[1].code));
      if (/^\d{6}$/.test(asked) && data.rows[asked]) query.value = asked;
      asked = null;
      updateList();
      info.replaceChildren();
      find.hidden = false;
      if (query.value && dept.options.length === 2) {
        dept.selectedIndex = 1;
        changeDept();
      }
      progress();
    } catch {
      if (id === generation) info.replaceChildren("當年資料暫時無法載入。",
        h("button", { type: "button", class: "btn btn-ghost", onclick: changeYear }, "重試"));
    }
  }
  function changeSource() {
    form.hidden = true;
    changeYear();
    if (!open()) return;
    if (selected() === "over") {
      if (year.value) form.hidden = false;
      else info.textContent = "目前沒有已核對的可填年度。";
    } else if (selected() === "other") {
      info.textContent = "這裡只核對申請入學一般名額。其他名額的標準可能不同，這筆不用填。";
    } else if (selected()) {
      info.textContent = selected() === "ratio" ? "檢定或倍率未過的數字不能當作超篩門檻，這筆不用填。" :
        "只有通過結果或自己的級分無法確認分界。找不到超篩備註時，這筆不用填。";
    }
  }
  function changeDept() {
    clearRow();
    const row = rowFor(dept.value);
    if (!row || !open()) return;
    const link = (url, title) => h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, title + " ↗");
    const criteria = data.year === 116 && Object.hasOwn(data.rows, dept.value) && /^\d{6}$/.test(row.code)
      ? link("/criteria/?dept=" + row.code, "查看 116 年校系分則") : null;
    if (data.provisional) {
      detail.append(h("h3", null, name(row)));
      if (criteria) {
        const order = row.order == null ? "超篩比序尚未收錄，請查簡章" :
          row.order.length ? "超篩比序　" + row.order.join(" → ").replaceAll("+", "＋") : "簡章未列超篩比序";
        detail.append(h("p", null, order), h("div", { class: "sub-links" }, criteria));
      }
      detail.append(h("p", null, "比序以正式簡章為準。請只抄錄本人結果備註中的科目與最低級分，項次與門檻仍須核對。"));
      step.replaceChildren(option("0", "依正式分則核對"));
      step.parentElement.hidden = true;
      values.hidden = checks.hidden = false;
      return;
    }
    detail.append(h("h3", null, row.school + " " + row.name), h("p", null, data.year + " 學年度 · " + row.code),
      h("div", { class: "sub-links" }, criteria, link(row.official, "當年篩選標準"), row.orderUrl && link(row.orderUrl, "超篩分則"),
        link("/d/" + row.page + "/?year=" + data.year + "#criteria", "歷年採計與比序")));
    if (!row.items.length) {
      detail.append(h("p", { class: "sub-reason" }, row.reason));
      return;
    }
    detail.append(h("p", null, "倍率末關為 " + row.last[0] + " " + row.last[1] + " 級分。下方請填超篩備註另列的最低級分。"));
    for (const [i, subjects] of row.items) step.append(option(String(i), "第 " + i + " 項 · " + subjects));
    values.hidden = false;
  }
  function current() {
    if (!open() || !data || selected() !== "over" || Number(year.value) !== data.year) return null;
    try {
      return makeRecord(data, dept.value, step.value, score.value,
        Array.from(checks.querySelectorAll(":checked"), el => el.value));
    } catch (e) {
      error.textContent = e.message;
      const invalid = !checks.hidden && !checks.querySelector(":checked") ? checks.querySelector("input") : step.value ? score : step;
      invalid.setAttribute("aria-invalid", "true");
      invalid.focus();
      return null;
    }
  }
  origin.addEventListener("change", changeSource);
  year.addEventListener("change", changeYear);
  query.addEventListener("input", updateList);
  dept.addEventListener("change", changeDept);
  step.addEventListener("change", () => {
    score.value = "";
    invalidate();
  });
  score.addEventListener("input", invalidate);
  checks.addEventListener("change", () => {
    checks.querySelectorAll("input").forEach(el => el.removeAttribute("aria-invalid"));
    invalidate();
  });
  get("review").addEventListener("click", () => {
    invalidate();
    reviewed = current();
    if (!reviewed) return;
    get("summary").textContent = reviewed.year + " 學年度 · " + name(rowFor(reviewed.key)) +
      (reviewed.step ? "，超篩第 " + reviewed.step + " 項" : "，超篩項次待核") +
      "「" + reviewed.subjects + "」最低 " + reviewed.value + " 級分。";
    confirm.hidden = false;
    if (send) {
      // 簡章索引沒有的代碼，收件端無從核對，只留下載
      const listed = Object.hasOwn(data.rows, reviewed.key);
      send.hidden = !listed;
      if (!listed) say(true, "這個代碼不在本站的簡章索引，線上無法核對。請改為下載。");
    }
    confirm.querySelector("h3").focus();
  });
  agree.addEventListener("change", () => {
    if (!agree.checked && busy) cancel();
    buttons();
  });
  /** 核對過又勾選同意才有內容。下載和送出的是同一份，編號也相同。 */
  function finished() {
    if (!agree.checked || !reviewed) return null;
    const record = current();
    if (JSON.stringify(record) !== JSON.stringify(reviewed)) {
      invalidate();
      error.textContent = "內容已變更，請重新核對。";
      return null;
    }
    receipt ??= Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
    return JSON.stringify({ ...record, receipt, consent: true });
  }
  save.addEventListener("click", () => {
    const body = finished();
    if (!body) return;
    cancel();
    const url = URL.createObjectURL(new Blob([body], { type: "application/json" }));
    h("a", { href: url, download: "admittrace-" + reviewed.year + "-over.json" }).click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    say(false, "已要求下載，尚未送出或公開。使用共用裝置時，請移除下載檔。");
    agree.checked = false;
    buttons();
  });
  // 按下「送出」才載入 Turnstile，選擇下載的人不會連到 Cloudflare 的驗證程式。
  send?.addEventListener("click", async () => {
    const body = !busy && finished();
    if (!body) return;
    const job = ++attempt;
    busy = true;
    buttons();
    say(false, "正在確認你不是機器人，出現核取方塊時請勾選。");
    let failed = "human";
    try {
      const turnstile = await loadTurnstile();
      if (job !== attempt) return;
      const token = await askHuman(turnstile, human, "submit", id => { widget = id; });
      if (job !== attempt) return;
      // 送出期間鎖住欄位，結果才會對應到畫面上的內容
      form.inert = origin.inert = true;
      say(false, "送出中…");
      failed = await deliver(body, token);
    } catch { /* 驗證沒有載入或沒有通過 */ }
    if (job !== attempt) return;
    cancel();
    buttons();
    if (failed) {
      if (failed === "receipt") receipt = null;
      say(true, failure(failed));
    } else {
      actions.hidden = true;
      say(false, "已送出，約一分鐘內會出現在", h("a", { href: "/live/" }, "即時回報"), "。要再填別的系組，直接改上面的選項。回報編號", h("code", { class: "sub-receipt" }, receipt),
        "想刪除這一筆時需要這個編號，請自行記下。");
    }
    done.focus();
  });
  function refresh() {
    const allowed = open();
    if (origin.disabled === allowed) {
      origin.disabled = !allowed;
      changeSource();
    }
    state.textContent = !year.value ? "目前沒有可填年度" : allowed ? "116 學年度 · " + (send ? "開放填寫" : "可填寫待審檔") : "116 學年度 · 尚未開放";
  }
  refresh();
  window.addEventListener("pageshow", refresh);
  document.addEventListener("visibilitychange", refresh);
  // 欄位各自處理完，再更新進度
  for (const type of ["change", "input", "click"]) origin.parentElement.addEventListener(type, progress);
  // 開著這一頁等到放榜，時間一到整頁換成可以填寫，不必重新整理
  if (!open() && year.value) startCountdown(opens, () => {
    document.documentElement.dataset.open = "";
    refresh();
  });
}
