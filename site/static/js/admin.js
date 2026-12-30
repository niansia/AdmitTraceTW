// 管理員後台：註冊、登入、回覆留言、處理檢舉。考生用不到這一頁，其他頁也不會連過來。
// 這裡只負責畫面。身分、權限和每個動作都由收件端重新檢查，改這一頁的程式得不到任何權限。
import { comboLabel, comboPlus, h, icon, loadJSON } from "./core.js";
import { KINDS, ROLES, STATES, dayText, signature, stamp } from "./board.js";

const FORMAT = "admittrace.admin.v1", FRESH = 4 * 60000;
const REASONS = { private: "露出個人資料", abuse: "罵人或騷擾", spam: "廣告或洗版", other: "其他不適合" };
const FLAGS = { note: "和自己的備註不同", floor: "低於官方最低級分", subject: "科目或系組不對", fake: "像是亂填的" };
const FAILED = {
  invite: "這個邀請連結已經用過、過期或不完整。請向站長要一個新的。如果你還沒註冊過，請馬上告訴站長，可能有人先用了你的連結。",
  name: "暱稱最多 12 個字，只能用中文、英文、數字，以及空格、句點和底線。",
  reserved: "暱稱不能有「站長」「管理」「官方」這類字，職稱會自動加在後面。",
  taken: "這個暱稱已經有人用了，請換一個。",
  waiting: "這台裝置還在等站長確認。請把確認碼告訴站長，確認後再登入。",
  passkey: "沒有登入成功。這台裝置可能還沒註冊，或已經被站長移除。",
  expired: "等太久了，請再按一次。",
  rate: "試太多次了，請等一分鐘再試。",
  denied: "你沒有這個權限。",
  gone: "這一則已經不在了，可能剛被刪除或別人先處理了。",
  long: "回覆最多 1000 字。",
  cancelled: "沒有完成，可以再按一次。",
  unsupported: "這個瀏覽器不能用 passkey。請複製這一頁的網址，改用手機的 Safari 或 Chrome 開啟。",
};
export const failure = code => Object.hasOwn(FAILED, code) ? FAILED[code] : "沒有成功，請稍後再試一次。";
const ACTS = { login: "登入", register: "註冊裝置", answer: "回覆留言", seen: "看過留言", hide: "隱藏留言", show: "留下留言", withdraw: "收回回覆", images: "看截圖", keep: "保留回報", remove: "移除回報",
  "remove-admin": "移除管理員", invite: "產生邀請", confirm: "確認裝置", reject: "撤銷裝置", "reports-on": "開放檢舉權限", "reports-off": "收回檢舉權限" };

export const toText = buffer => btoa(String.fromCharCode(...new Uint8Array(buffer))).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
const fromText = text => new TextEncoder().encode(text);

/** 回覆少了該有的欄位就當作失敗，畫面不會停在一半 */
const list = key => reply => Array.isArray(reply[key]) && reply[key].every(row => row && typeof row === "object");
const text = (...keys) => reply => keys.every(key => typeof reply[key] === "string" && reply[key]);
const person = reply => text("name", "role")(reply) && Object.hasOwn(ROLES, reply.role);
const SHAPES = { start: text("challenge"), invited: reply => text("challenge", "handle", "role")(reply) && Object.hasOwn(ROLES, reply.role), register: text("code"), me: person, login: person,
  threads: list("threads"), thread: reply => list("posts")(reply) && reply.posts.length > 0, reports: list("items"), images: list("images"), team: reply => list("people")(reply) && list("log")(reply) };

async function ask(act, fields = {}) {
  try {
    const response = await fetch("/api/admin", { method: "POST", credentials: "same-origin", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(30000),
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ format: FORMAT, act, ...fields }) });
    const reply = await response.json();
    if (!response.ok) return { error: typeof reply.error === "string" ? reply.error : "failed" };
    return (SHAPES[act] ?? (() => reply.ok === true))(reply) ? reply : { error: "failed" };
  } catch {
    return { error: "failed" };
  }
}

// ── passkey ──
const wrong = error => ({ error: { NotAllowedError: "cancelled", AbortError: "cancelled", SecurityError: "unsupported", NotSupportedError: "unsupported" }[error?.name] ?? "failed" });

async function makePasskey({ challenge, handle }, label) {
  try {
    const made = await navigator.credentials.create({ publicKey: {
      rp: { id: location.hostname, name: "AdmitTraceTW" }, user: { id: fromText(handle), name: label, displayName: label }, challenge: fromText(challenge),
      pubKeyCredParams: [{ type: "public-key", alg: -7 }, { type: "public-key", alg: -257 }], attestation: "none", timeout: 240000,
      authenticatorSelection: { residentKey: "required", requireResidentKey: true, userVerification: "required" } } });
    return { id: toText(made.rawId), alg: made.response.getPublicKeyAlgorithm(), key: toText(made.response.getPublicKey()), client: toText(made.response.clientDataJSON) };
  } catch (error) { return wrong(error); }
}
async function usePasskey(challenge) {
  try {
    const { rawId, response } = await navigator.credentials.get({ publicKey: { challenge: fromText(challenge), rpId: location.hostname, userVerification: "required", timeout: 240000 } });
    return { id: toText(rawId), client: toText(response.clientDataJSON), auth: toText(response.authenticatorData), signature: toText(response.signature),
      user: response.userHandle ? new TextDecoder().decode(response.userHandle) : "" };
  } catch (error) { return wrong(error); }
}

export async function init() {
  const get = name => document.getElementById("admin-" + name);
  const views = { login: get("login"), join: get("join"), desk: get("desk") }, state = get("state"), alert = get("alert"), body = get("body"), tabs = get("tabs");
  const supported = !!window.PublicKeyCredential && !!navigator.credentials;
  const invite = /^#invite=([A-Za-z0-9_-]{43})$/.exec(location.hash)?.[1] ?? "";
  let me = null, turn = 0, notice = "";
  function view(name) {
    for (const [key, el] of Object.entries(views)) el.hidden = key !== name;
    state.textContent = "";
    say("");
  }
  function say(text, good = false) {
    alert.classList.toggle("is-good", good);
    alert.textContent = text;
  }
  /** 執行一個動作。登入過期時回到登入畫面，寫到一半的回覆留著。 */
  async function run(act, fields) {
    const reply = await ask(act, fields);
    if (reply.error === "login") {
      me = null;
      view("login");
      say("登入已經過期，請再登入一次。還沒送出的回覆會留著。");
    } else if (reply.error) say(failure(reply.error));
    return reply;
  }
  const fill = (box, ...nodes) => box.replaceChildren(...nodes.flat().filter(node => node != null && node !== false));
  const press = (label, onclick, attrs) => h("button", { type: "button", class: "btn btn-ghost", onclick, ...attrs }, label);
  /** 不能復原的動作按兩次才算 */
  const twice = (label, sure, action, attrs) => press(label, ({ currentTarget: button }) => {
    if (button.dataset.sure) return action();
    button.dataset.sure = "1";
    button.textContent = sure;
    setTimeout(() => { delete button.dataset.sure; button.textContent = label; }, 6000);
  }, attrs);

  // ── 登入 ──
  let asked = { at: 0 };
  /** 題目先準備好，按下去就能馬上叫出指紋或臉部辨識。放太久才重拿。 */
  async function prepare(act, fields) {
    if (Date.now() - asked.at > FRESH) asked = { ...await ask(act, fields), at: Date.now() };
    if (asked.error) asked.at = 0;
    return asked;
  }
  get("enter").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    say("");
    if (!supported) say(failure("unsupported"));
    else {
      let reply = await prepare("start");
      if (!reply.error) reply = await usePasskey(reply.challenge);
      if (!reply.error) {
        asked = { at: 0 };
        reply = await ask("login", reply);
      }
      if (reply.error) {
        say(failure(reply.error));
        prepare("start");
      } else {
        me = reply;
        if (location.hash.startsWith("#invite")) history.replaceState(null, "", location.pathname);
        open();
      }
    }
    button.disabled = false;
  });

  // ── 註冊 ──
  async function join() {
    const reply = await prepare("invited", { invite });
    if (reply.error) {
      view("login");
      say(failure(reply.error));
      return;
    }
    view("join");
    const name = get("name"), shown = get("preview"), create = get("create"), title = ROLES[reply.role];
    shown.classList.add("is-" + reply.role);
    let made = null;
    get("role").textContent = reply.name ? `替「${reply.name}-${title}」新增一台裝置` : `站長邀請你擔任「${title}」`;
    get("can").textContent = reply.role === "chief" ? "可以處理留言和檢舉，也看得到所有管理員的操作紀錄。" : reply.reports ? "可以回覆和隱藏留言，也能處理回報檢舉，包含看考生附的截圖。" : "可以回覆和隱藏留言。";
    get("name-row").hidden = !!reply.name;
    if (reply.name) name.value = reply.name;
    const preview = () => { shown.textContent = `${name.value.trim() || "暱稱"}-${title}`; create.disabled = !name.value.trim(); };
    name.addEventListener("input", () => { say(""); preview(); });
    preview();
    if (!supported) say(failure("unsupported"));
    create.addEventListener("click", async () => {
      create.disabled = true;
      say("");
      const wanted = name.value.trim(), ready = made ? {} : await prepare("invited", { invite });
      // 暱稱要換而重送時，沿用已經建立的 passkey，不會在裝置裡留下好幾把
      let answer = ready.error || !supported ? { error: ready.error ?? "unsupported" } : made ?? await makePasskey(ready, `${wanted}-${title}`);
      if (!answer.error) {
        made = answer;
        answer = await ask("register", { invite, name: wanted, ...made });
        if (answer.error === "expired") {
          made = null;
          asked = { at: 0 };
        }
      }
      if (answer.error) {
        say(failure(answer.error));
        create.disabled = false;
        return;
      }
      // 邀請已經用掉，不留在網址列和瀏覽紀錄
      history.replaceState(null, "", location.pathname);
      asked = { at: 0 };
      get("form").hidden = true;
      get("code").textContent = answer.code;
      get("made").hidden = false;
      get("made").querySelector("h1").focus();
    });
    get("made-enter").addEventListener("click", () => { view("login"); get("enter").click(); });
  }

  // ── 後台 ──
  const drafts = new Map();
  let threads = [], all = false;
  const waiting = t => t.fresh || t.flagged;
  function open() {
    view("desk");
    get("me").textContent = signature(me);
    const names = [["board", "留言板"], me.reports && ["reports", "回報檢舉"], me.role === "chief" && ["team", "管理員"]].filter(Boolean);
    tabs.replaceChildren(...names.map(([key, name]) => h("a", { href: "#" + key, "data-tab": key }, name)));
    tabs.hidden = names.length < 2;
    route();
  }
  async function route() {
    if (!me) return;
    const thread = /^#t([1-9]\d{0,14})$/.exec(location.hash)?.[1], now = ++turn;
    const at = thread ? "board" : ["reports", "team"].find(key => location.hash === "#" + key && tabs.querySelector(`[data-tab="${key}"]`)) ?? "board";
    tabs.querySelectorAll("a").forEach(a => a.dataset.tab === at ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
    say(notice, true);
    notice = "";
    body.className = "is-" + (thread ? "thread" : at);
    if (!body.childElementCount || !thread) fill(body, h("p", { class: "empty" }, "載入中…"));
    const current = () => now === turn && me;
    await (thread ? showThread(Number(thread), current) : { board: showBoard, reports: showReports, team: showTeam }[at](current));
  }

  // ── 留言 ──
  async function loadThreads(current) {
    const reply = await run("threads");
    if (reply.error || !current()) return false;
    threads = reply.threads;
    return true;
  }
  const threadRow = t => h("a", { class: "admin-row", href: "#t" + t.id },
    h("span", { class: "board-meta" }, h("b", null, KINDS[t.kind]), h("span", null, dayText(t.day)), t.flagged === 1 && h("b", { class: "admin-warn" }, "有檢舉"), t.fresh === 1 && h("b", { class: "admin-new" }, "未看"), t.shown === 0 && h("span", null, "已隱藏")),
    h("span", { class: "admin-text" }, t.gone ? "（本人已刪除）" : t.text), h("span", { class: "board-meta" }, `${t.replies} 則回覆`, h("span", null, `${t.likes} 同感`)), stamp(t.state));
  async function showBoard(current) {
    if (!await loadThreads(current)) return;
    const draw = () => {
      const rows = threads.filter(t => all || waiting(t));
      fill(body, h("div", { class: "board-bar" }, h("div", { class: "board-tabs", role: "group", "aria-label": "留言範圍" },
        ...[[false, "待處理"], [true, "全部"]].map(([value, name]) => h("button", { type: "button", "aria-pressed": String(all === value), onclick: () => { all = value; draw(); } }, `${name} ${value ? threads.length : threads.filter(waiting).length}`)))),
        ...rows.map(threadRow), !rows.length && h("p", { class: "empty" }, threads.length ? "都處理完了。" : "還沒有人留言。"));
    };
    draw();
  }
  const next = id => threads.find(t => t.id !== id && waiting(t))?.id;
  async function showThread(id, current) {
    const [reply] = await Promise.all([run("thread", { id }), threads.length ? null : ask("threads").then(r => { threads = r.threads ?? []; })]);
    if (!current()) return;
    const back = h("a", { class: "board-back", href: "#board" }, "← 全部留言");
    if (reply.error) return fill(body, back);
    const [first] = reply.posts, upto = Math.max(...reply.posts.map(p => p.id)), draft = drafts.get(id) ?? { text: "", state: first.state };
    /** 做完一個動作後重新讀這一串，畫面永遠是資料庫裡的樣子 */
    const act = (name, fields) => async () => { if (!(await run(name, fields)).error) route(); };
    const post = (p, i) => h("article", { class: `board-post${i ? "" : " is-first"}${p.staff ? " is-staff" : ""}${p.hidden || p.held ? " is-off" : ""}` },
      h("div", { class: "board-top" }, h("p", { class: "board-meta" }, p.staff ? h("b", { class: "board-seal is-" + p.role }, signature(p)) : h("b", null, i ? p.author ? "原留言者" : "考生" : KINDS[p.kind]), h("span", null, dayText(p.day)), h("span", null, "#" + p.id)), !i && stamp(p.state)),
      h("p", { class: "board-body" }, p.gone ? "（本人已刪除）" : p.text),
      p.flags && h("p", { class: p.kept || p.hidden ? "note" : "admin-warn" }, "檢舉：" + p.flags.split(",").map(key => REASONS[key] ?? key).join("、") + (p.held ? "。已自動隱藏，等人決定。" : p.kept ? "。看過後決定留下。" : "")),
      !p.gone && h("p", { class: "admin-tools" }, p.hidden ? [h("span", { class: "note" }, "已隱藏，14 天後刪除"), press("恢復", act("show", { id: p.id }))]
        : p.staff ? p.mine && twice("收回", "確定收回？再按一次", act("withdraw", { id: p.id }))
        : [p.flags && !p.kept && press("沒問題，留下", act("show", { id: p.id })), press("隱藏", act("hide", { id: p.id }))]));
    const box = h("textarea", { id: "admin-reply", rows: 4, maxlength: 1000, "aria-label": "回覆", placeholder: `以「${signature(me)}」回覆` });
    box.value = draft.text;
    const states = [["", "不標示"], ...Object.entries(STATES).map(([key, [name]]) => [key, name])].map(([key, name]) => h("label", null, h("input", { type: "radio", name: "state", value: key, checked: key === draft.state }), h("span", null, name)));
    const send = h("button", { type: "button", class: "btn btn-ink", id: "admin-send" }, "送出"), seen = press("看過了，不用回", () => finish("seen", { id, upto }));
    const refresh = () => {
      send.disabled = !box.value.trim() && draft.state === first.state;
      if (draft.text.trim() || draft.state !== first.state) drafts.set(id, draft);
      else drafts.delete(id);
    };
    async function finish(name, fields) {
      send.disabled = seen.disabled = box.readOnly = true;
      const done = await run(name, fields);
      box.readOnly = seen.disabled = false;
      if (done.error) return refresh();
      drafts.delete(id);
      const old = threads.find(t => t.id === id);
      if (old) old.fresh = 0;
      const go = next(id);
      // 換頁時會清掉訊息，所以交給下一頁顯示
      notice = go ? "已存好，接著看下一則。" : "已存好。";
      location.hash = go ? "#t" + go : "#board";
    }
    box.addEventListener("input", () => { draft.text = box.value; refresh(); });
    box.addEventListener("keydown", event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.repeat) send.click(); });
    send.addEventListener("click", () => { if (!send.disabled) finish("answer", { id, text: box.value, state: draft.state, upto }); });
    const kinds = h("div", { class: "admin-states", role: "group", "aria-label": "處理結果", onchange: event => { draft.state = event.target.value; refresh(); } }, ...states);
    fill(body, back, ...reply.posts.map(post), !first.gone && h("div", { class: "sheet admin-write" }, box, kinds, h("p", { class: "board-acts" }, send, reply.posts.some(p => p.id > first.upto && !p.staff && !p.gone) && seen)));
    refresh();
    scrollTo({ top: 0, behavior: "instant" });
  }

  // ── 檢舉 ──
  async function showReports(current) {
    const [reply, names] = await Promise.all([run("reports"), loadJSON("/static/data/submit/116.json").then(data => data.rows, () => ({}))]);
    if (reply.error || !current()) return;
    const items = reply.items;
    let at = 0;
    const DONE = { keep: "已保留", remove: "已移除" };
    async function show() {
      const item = items[at];
      if (!item) return fill(body, h("p", { class: "empty" }, items.length ? "都看完了。" : "沒有等你決定的檢舉。"));
      const code = item.dept.slice(0, 6), dept = Object.hasOwn(names, code) ? names[code] : null, pictures = h("div", { class: "admin-shots" }, item.images && !item.state ? "讀取截圖…" : "沒有截圖。");
      const reasons = {};
      item.flags.split(",").forEach(key => { reasons[key] = (reasons[key] ?? 0) + 1; });
      const decide = state => async () => {
        const saved = await run("decide", { dept: item.dept, subjects: item.subjects, value: item.value, state });
        if (saved.error) return;
        item.state = state;
        at++;
        show();
      };
      const fact = (term, ...lines) => h("div", null, h("dt", null, term), lines.map(line => h("dd", null, line)));
      fill(body, h("div", { class: "admin-pair" }, h("section", { class: "sheet" },
        h("p", { class: "board-meta" }, dept?.school, h("span", null, item.dept)), h("h2", null, dept?.name ?? "查不到系名"),
        h("p", { class: "admin-claim" }, h("b", null, item.value), ` 級分　${comboPlus(item.subjects)}`),
        h("dl", null, item.state && fact("你的決定", DONE[item.state] + "，可以改"), fact("檢舉原因", ...Object.entries(reasons).map(([key, n]) => `${FLAGS[key] ?? key}　${n} 人`)),
          fact("官方最低級分", item.none ? "官方結果沒有做超篩" : item.official ? item.official.map(([steps]) => steps.map(([name, n]) => `${comboLabel(name)} ${n}`).join("、")).join("；") : "還沒公布"),
          fact("同系其他回報", ...item.others.length ? item.others.map(([subjects, value, n, state]) => `${comboLabel(subjects)} ${value} 級分　${n} 筆${state ? "　" + DONE[state] : ""}`) : ["沒有"]), fact("這一項", `${item.n} 筆這樣回報`)),
        h("p", { class: "board-acts" }, press("保留", decide("keep")), h("button", { type: "button", class: "btn btn-ink", onclick: decide("remove") }, "移除")),
        h("p", { class: "admin-pager" }, press("← 上一項", () => { at--; show(); }, { disabled: !at }), `${at + 1} / ${items.length}`, press("先跳過 →", () => { at++; show(); }))), pictures));
      if (!item.images || item.state) return;
      const found = await ask("images", { dept: item.dept, subjects: item.subjects, value: item.value });
      if (!current() || items[at] !== item) return;
      const shots = (found.images ?? []).filter(p => typeof p.image === "string" && /^\/9j\/[A-Za-z0-9+/]+={0,2}$/.test(p.image));
      fill(pictures, ...shots.map(({ reason, image }, i) => h("figure", null, h("figcaption", null, `截圖 ${i + 1}　${FLAGS[reason] ?? ""}`), h("img", { src: "data:image/jpeg;base64," + image, alt: `第 ${i + 1} 張截圖` }))), !shots.length && "截圖讀不出來或已過期。");
    }
    show();
  }

  // ── 管理員 ──
  /** 紀錄裡的「12 done」寫成「#12 已完成」 */
  const about = target => target.replace(/^(\d{1,15})(?: ([a-z]+))?$/, (all, id, key) => `#${id}${Object.hasOwn(STATES, key ?? "") ? " " + STATES[key][0] : ""}`);
  async function showTeam(current) {
    const reply = await run("team");
    if (reply.error || !current()) return;
    const time = at => new Date(at).toLocaleString("zh-TW", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    fill(body, h("h2", { class: "board-count" }, `${reply.people.length} 位管理員`),
      ...reply.people.map(p => h("article", { class: "admin-person" }, h("div", null, h("p", null, h("b", { class: "board-seal is-" + p.role }, signature(p)), p.sessions > 0 && h("span", { class: "admin-on" }, "登入中")),
        h("p", { class: "note" }, `${p.reports ? "留言與檢舉" : "只有留言"}　${p.devices} 台裝置　${p.used ? "上次登入 " + dayText(p.used) : "還沒登入過"}`)),
        p.role === "helper" && twice("移除", "確定移除？再按一次", async () => { if (!(await run("remove", { id: p.id })).error) route(); }))),
      h("p", { class: "note" }, "新增管理員、確認裝置和調整權限，只能在你自己的電腦上做。"),
      h("h2", { class: "board-count" }, "操作紀錄"),
      h("ol", { class: "admin-log" }, ...reply.log.map(l => h("li", null, h("span", null, time(l.at)), h("b", null, l.name ? signature(l) : l.admin ? "已刪除的人" : "站長的電腦"), h("span", null, `${Object.hasOwn(ACTS, l.act) ? ACTS[l.act] : l.act}　${about(l.target)}`)))));
  }

  const leave = whole => async () => {
    if ((await run("logout", { all: whole })).error) return;
    me = null;
    drafts.clear();
    fill(body);
    view("login");
    say(whole ? "所有裝置都登出了。" : "已登出。", true);
    prepare("start");
  };
  get("leave").addEventListener("click", leave(false));
  get("leave-all").addEventListener("click", leave(true));
  addEventListener("hashchange", route);
  addEventListener("beforeunload", event => { if ([...drafts.values()].some(d => d.text.trim())) event.preventDefault(); });

  if (invite) return await join();
  const known = await ask("me");
  if (!known.error) {
    me = known;
    return open();
  }
  view("login");
  if (!["login", "failed"].includes(known.error)) say(failure(known.error));
  if (supported) prepare("start");
}
