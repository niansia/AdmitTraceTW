// 回報只從結果備註抄錄，不存取全站答案卡。這一頁不傳送表單。
import { h, loadJSON, normalizeText, matches } from "./core.js";

export function isOpen(year, opens, now = Date.now()) {
  return year === 116 && now >= Date.parse(opens);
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

export function init() {
  const get = suffix => document.getElementById("sub-" + suffix);
  const origin = get("origin"), info = get("info"), form = get("form"), year = get("year");
  const find = get("find"), query = get("query"), dept = get("dept"), detail = get("detail");
  const values = get("values"), step = get("step"), score = get("score"), error = get("error");
  const confirm = get("confirm"), agree = get("agree"), save = get("save"), done = get("done");
  const opens = get("opens").dateTime, state = get("state"), checks = get("subjects");
  const open = () => isOpen(Number(year.value), opens);
  const rowFor = key => data?.rows[key] ?? (data?.provisional && /^\d{6}$/.test(key) ?
    { code: key, school: "簡章索引未收錄", name: "校系與分列待查" } : null);
  const option = (value, text) => h("option", { value }, text);
  const name = r => r.code + " · " + r.school + " " + r.name;
  // 從校系頁點進來時，網址帶著當年代碼，只用來先填搜尋欄
  let asked = new URLSearchParams(location.search).get("dept");
  let data, rows = [], generation = 0, reviewed = null, receipt;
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
  function invalidate() {
    reviewed = null;
    receipt = null;
    confirm.hidden = true;
    agree.checked = false;
    save.disabled = true;
    done.textContent = error.textContent = "";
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
    if (data.provisional) {
      detail.append(h("h3", null, name(row)), h("p", null,
        "請只抄錄本人備註中的科目與最低級分。比序、校系分列與門檻待核，無法辨識時不會計票。"));
      step.replaceChildren(option("0", "依正式分則核對"));
      step.parentElement.hidden = true;
      values.hidden = checks.hidden = false;
      return;
    }
    const link = (url, title) => h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, title + " ↗");
    detail.append(h("h3", null, row.school + " " + row.name), h("p", null, data.year + " 學年度 · " + row.code),
      h("div", { class: "sub-links" }, link(row.official, "當年篩選標準"), row.orderUrl && link(row.orderUrl, "超篩分則"),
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
    confirm.querySelector("h3").focus();
  });
  agree.addEventListener("change", () => { save.disabled = !agree.checked || !reviewed; });
  save.addEventListener("click", () => {
    if (!agree.checked || !reviewed) return;
    const record = current();
    if (JSON.stringify(record) !== JSON.stringify(reviewed)) {
      invalidate();
      error.textContent = "內容已變更，請重新核對。";
      return;
    }
    receipt ??= Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
    const url = URL.createObjectURL(new Blob([JSON.stringify({ ...record, receipt, consent: true })], { type: "application/json" }));
    h("a", { href: url, download: "admittrace-" + record.year + "-over.json" }).click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    done.textContent = "已要求下載，尚未送出或公開。使用共用裝置時，請移除下載檔。";
    agree.checked = false;
    save.disabled = true;
  });
  function refresh() {
    const allowed = open();
    if (origin.disabled === allowed) {
      origin.disabled = !allowed;
      changeSource();
    }
    state.textContent = !year.value ? "目前沒有可填年度" : allowed ? "116 學年度 · 可填寫待審檔" : "116 學年度 · 尚未開放";
  }
  refresh();
  window.addEventListener("pageshow", refresh);
  document.addEventListener("visibilitychange", refresh);
  // 欄位各自處理完，再更新進度
  for (const type of ["change", "input", "click"]) origin.parentElement.addEventListener(type, progress);
  function tick() {
    refresh();
    if (!open() && year.value) setTimeout(tick, Math.min(86400000, Math.max(1000, Date.parse(opens) - Date.now())));
  }
  tick();
}
