// 留言板。清單、單則、寫留言是同一頁的三個畫面，一次只顯示一個。
// 留言是別人寫的，一律用文字節點放上去，不會被當成程式或連結。
import { h, icon, store } from "./core.js";
import { askHuman, loadTurnstile, post } from "./submit.js";

export const KINDS = { idea: "建議", bug: "回報問題", talk: "聊聊" };
export const STATES = { doing: ["處理中", "arrow"], done: ["已完成", "check"], declined: ["已否決", "x"] };
/** 蓋章的回覆顯示成「暱稱-站長」「暱稱-管理」。職稱由收件端決定，考生的留言不會有這個章。 */
export const ROLES = { chief: "站長", helper: "管理" };
export const signature = ({ name, role }) => name ? `${name}-${ROLES[role]}` : ROLES[role];
const FORMAT = "admittrace.board.v1", MAX = 500, MAX_LINES = 15, KEY = "at.board";
const FAILED = {
  contact: "留言裡有網址、信箱、電話，或像證號的長數字，請拿掉再送。",
  long: `太長了，最多 ${MAX} 字、${MAX_LINES} 行。`,
  empty: "還沒寫內容。",
  gone: "這則留言已經不在了，沒有送出。",
  rate: "這個網路送出太多次，請等一分鐘再試。內容還在。",
  network: "這個網路今天送出的太多了，請明天再試，或換成行動網路。內容還在。",
  busy: "現在太多人在用，請過一分鐘再試。內容還在。",
  full: "今天的留言已達上限，請明天再試。內容還在，可以先複製起來。",
  paused: "留言板暫停收新的留言，原有的還看得到。",
  turnstile: "真人驗證沒有完成，還沒送出。可以再按一次，內容還在。",
};
export const failure = code => Object.hasOwn(FAILED, code) ? FAILED[code] : "沒有送出成功，內容還在。可以再送一次，同一則不會重複。";

const whole = n => Number.isSafeInteger(n) && n >= 0;
const isKey = key => typeof key === "string" && /^[0-9a-f]{32}$/.test(key);

/** 只留下格式正確的留言。收件端出錯或路徑被別的網頁接走時，不會把奇怪的內容畫上來。 */
export function readPosts(reply) {
  if (!Array.isArray(reply?.posts)) throw new Error("board");
  return reply.posts.filter(p => p && whole(p.id) && p.id > 0 && typeof p.text === "string" && p.text.length <= 2000 && /^\d{4}-\d\d-\d\d$/.test(p.day))
    .map(p => ({ id: p.id, parent: whole(p.parent) ? p.parent : 0, kind: Object.hasOwn(KINDS, p.kind) ? p.kind : "", text: p.text, day: p.day,
      state: Object.hasOwn(STATES, p.state) ? p.state : "", likes: whole(p.likes) ? p.likes : 0, replies: whole(p.replies) ? p.replies : 0,
      answered: p.answered === 1, staff: p.staff === 1, author: p.author === 1, gone: p.gone === 1,
      name: p.staff === 1 && typeof p.name === "string" ? p.name.slice(0, 24) : "", role: Object.hasOwn(ROLES, p.role) ? p.role : "helper" }));
}

/** 這台裝置記住的：自己留言的刪除金鑰、按過同感的編號。可能被改壞，讀出來先檢查。 */
export function readMine(raw) {
  const plain = value => value && typeof value === "object" && !Array.isArray(value) ? value : {};
  return {
    keys: Object.fromEntries(Object.entries(plain(plain(raw).keys)).filter(([id, key]) => /^[1-9]\d{0,14}$/.test(id) && isKey(key)).slice(-200)),
    liked: (Array.isArray(plain(raw).liked) ? raw.liked : []).filter(id => whole(id) && id > 0).slice(-500),
  };
}

/** 今天、昨天，其餘寫日期。留言只記到日，以臺灣時間為準。 */
export function dayText(day, now = Date.now()) {
  const at = time => new Date(time + 8 * 3600000).toISOString().slice(0, 10);
  if (day === at(now)) return "今天";
  if (day === at(now - 86400000)) return "昨天";
  const [year, month, date] = day.split("-").map(Number);
  return `${year === Number(at(now).slice(0, 4)) ? "" : year + " 年 "}${month} 月 ${date} 日`;
}

async function read(path) {
  const response = await fetch("/api/board" + path, { credentials: "omit", redirect: "error", signal: AbortSignal.timeout(15000) });
  const reply = await response.json();
  if (!response.ok) throw Object.assign(new Error("board"), { gone: response.status === 404 && reply.error === "gone" });
  return { posts: readPosts(reply), more: reply.more === true };
}

const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
/** 處理結果像蓋在答案卡上的章，有圖示也有文字 */
export const stamp = state => state && h("span", { class: `board-stamp is-${state}` }, icon(STATES[state][1], "ic ic-xs"), STATES[state][0]);

/** 只有站長的回覆會把網址變成連結。管理員寫的網址只是文字，考生的留言不收網址。 */
const withLinks = text => text.split(/(https:\/\/[^\s，。、）」]+)/).map((part, i) => i % 2 ? h("a", { href: part, rel: "noopener noreferrer" }, part) : part);

export async function init() {
  const get = name => document.getElementById("board-" + name);
  const views = { list: get("list"), thread: get("thread"), write: get("write"), flag: get("flag") };
  const rows = get("rows"), state = get("state"), more = get("more"), sort = get("sort"), posts = get("posts"), tabs = [...document.querySelectorAll("[data-state]")];
  const text = get("text"), send = get("send"), error = get("error"), human = get("human"), done = get("done"), title = get("write-title");
  const flagSend = get("flag-send"), flagError = get("flag-error");
  let list = null, hasMore = false, thread = null, filter = "", busy = false, flagging = null, widget, turn = 0, seen = 0;
  let mine = readMine(store.get(KEY));
  // 還沒送出的內容留在記憶體，切換畫面不會不見。金鑰跟著草稿，重送才會被認出是同一則。
  const drafts = new Map(), draft = parent => drafts.get(parent) ?? drafts.set(parent, { text: "", kind: "", key: mine.keys[parent] ?? newKey() }).get(parent);
  const where = () => {
    const query = new URLSearchParams(location.search), id = query.get("t");
    return /^[1-9]\d{0,14}$/.test(id ?? "") ? { view: "thread", id: Number(id) } : { view: query.has("new") ? "write" : "list", id: 0 };
  };
  const remembers = () => Object.keys(mine.keys).length + mine.liked.length > 0;
  function keep(change) {
    // 另一個分頁可能剛留過言，先讀最新的再改
    mine = readMine(store.get(KEY));
    change(mine);
    if (remembers()) store.set(KEY, mine);
    else store.remove(KEY);
    get("mine").hidden = !remembers();
  }

  // ── 畫面 ──
  const liked = p => mine.liked.includes(p.id);
  function likeButton(p) {
    const on = liked(p);
    return h("button", { type: "button", class: "board-like", "aria-pressed": String(on), "aria-label": `同感，${p.likes} 人`, "data-like": p.id, onclick: event => like(p, event.currentTarget) },
      h("i", { "aria-hidden": "true" }), h("b", null, p.likes || "同感"), p.likes > 0 && h("small", null, "同感"));
  }
  const meta = (p, ...extra) => h("p", { class: "board-meta" }, p.kind && h("b", null, KINDS[p.kind]), h("span", null, dayText(p.day)), ...extra);
  function row(p) {
    const link = h("a", { class: "board-open", href: "?t=" + p.id, onclick: go }, p.text);
    return h("article", { class: "board-row", "data-id": p.id }, likeButton(p),
      h("div", null, meta(p, p.id in mine.keys && h("span", null, "你寫的")), link,
        (p.replies > 0 || p.answered) && h("p", { class: "board-sub" }, p.answered && h("span", { class: "board-staff" }, "站方已回覆"), h("span", null, p.replies + " 則回覆"))),
      stamp(p.state));
  }
  function drawList() {
    if (!list) return;
    const shown = list.filter(p => !filter || p.state === filter);
    if (sort.value === "likes") shown.sort((a, b) => b.likes - a.likes || b.id - a.id);
    rows.replaceChildren(...shown.map(row));
    state.hidden = shown.length > 0;
    state.textContent = list.length ? hasMore ? "最近的留言裡沒有這一類。" : "目前沒有這一類的留言。" : "還沒有人留言，你可以寫第一則。";
    more.hidden = !hasMore;
    tabs.forEach(tab => tab.setAttribute("aria-pressed", String(tab.dataset.state === filter)));
  }
  function reply(p, first) {
    if (p.gone) return h("article", { class: "board-post is-gone" }, h("p", null, "留言者刪除了這則留言。"));
    const own = p.id in mine.keys;
    return h("article", { class: `board-post${first ? " is-first" : ""}${p.staff ? " is-staff" : ""}`, "data-id": p.id },
      h("div", { class: "board-top" }, p.staff ? h("p", { class: "board-meta" }, h("b", { class: "board-seal is-" + p.role }, signature(p)), h("span", null, dayText(p.day)))
        : meta(p, p.author && h("b", null, "原留言者"), own && h("span", null, "你寫的")), first && stamp(p.state)),
      h("p", { class: "board-body" }, p.staff && p.role === "chief" ? withLinks(p.text) : p.text),
      h("p", { class: "board-tools" }, first && likeButton(p),
        own && h("button", { type: "button", class: "link-btn", onclick: event => erase(p, event.currentTarget) }, "刪除"),
        !own && !p.staff && h("button", { type: "button", class: "link-btn", onclick: () => openFlag(p) }, "檢舉")));
  }
  function drawThread() {
    const [first, ...replies] = thread;
    posts.replaceChildren(h("a", { class: "board-back", href: "/board/", onclick: go }, "← 全部留言"), reply(first, true),
      h("h2", { class: "board-count" }, replies.length ? replies.length + " 則回覆" : "還沒有回覆"), ...replies.map(p => reply(p, false)));
  }
  function say(textOrNodes, bad = false) {
    done.classList.toggle("is-bad", bad);
    done.replaceChildren(...[textOrNodes].flat().filter(Boolean));
  }
  /** 依網址決定要看哪一個畫面 */
  async function show(focus) {
    const { view, id } = where(), now = ++turn;
    views.list.hidden = view !== "list";
    views.thread.hidden = view !== "thread";
    views.flag.hidden = true;
    flagging = null;
    views.write.hidden = view === "list";
    get("kinds").hidden = view === "thread";
    title.textContent = view === "thread" ? "回覆" : "寫留言";
    title.ariaLevel = view === "thread" ? "2" : "1";
    text.rows = view === "thread" ? 3 : 6;
    if (view !== "list") fill(id);
    document.title = (view === "write" ? "寫留言" : view === "thread" ? "留言 #" + id : "留言板") + "｜AdmitTraceTW";
    if (view === "write") {
      if (focus) title.focus();
      return;
    }
    if (view === "list") drawList();
    else if (thread?.[0].id === id) drawThread();
    else {
      views.write.hidden = true;
      posts.replaceChildren(h("p", { class: "empty" }, "載入中…"));
    }
    if (focus) (view === "thread" ? views.thread : views.list).querySelector("h1").focus({ preventScroll: true });
    try {
      const found = await read(id ? "/" + id : "");
      if (now !== turn) return;
      seen = Date.now();
      if (id) {
        if (found.posts[0]?.id !== id) throw Object.assign(new Error("board"), { gone: true });
        thread = found.posts;
        // 正在檢舉時不要把那一則換掉
        drawThread();
        views.write.hidden = thread[0].gone;
      } else {
        // 已經載入更早的就接在後面，不要縮回第一頁
        const older = list && found.more ? list.filter(p => p.id < found.posts.at(-1).id) : [];
        hasMore = older.length ? hasMore : found.more;
        list = [...found.posts, ...older];
        drawList();
      }
    } catch (problem) {
      if (now !== turn) return;
      if (id && problem.gone) {
        thread = null;
        views.write.hidden = true;
        posts.replaceChildren(h("a", { class: "board-back", href: "/board/", onclick: go }, "← 全部留言"), h("p", { class: "empty" }, "這則留言不在了，可能已經刪除，或正在等站長看。"));
      } else if (id ? thread?.[0].id === id : list) say("連線不穩，先顯示剛才的內容。", true);
      else {
        (id ? posts : rows).replaceChildren(h("p", { class: "empty" }, "暫時讀不到留言。", h("button", { type: "button", class: "link-btn", onclick: () => show() }, "再試一次")));
        state.hidden = true;
      }
    }
  }
  function move(url) {
    say("");
    history.pushState(null, "", url);
    scrollTo({ top: 0, behavior: "instant" });
    show(true);
  }
  function go(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    move(event.currentTarget.href);
  }

  // ── 寫 ──
  const length = () => [...text.value.trim()].length;
  function check() {
    const n = length(), long = n > MAX || text.value.trim().split("\n").length > MAX_LINES;
    get("count").textContent = `${n}／${MAX}`;
    get("count").classList.toggle("is-bad", long);
    send.disabled = busy || !n || long || (where().view === "write" && !draft(0).kind);
  }
  function fill(parent) {
    const kept = draft(parent);
    text.value = kept.text;
    document.querySelectorAll("[name=kind]").forEach(input => { input.checked = input.value === kept.kind; });
    error.textContent = "";
    check();
  }
  text.addEventListener("input", () => {
    draft(where().id).text = text.value;
    error.textContent = "";
    say("");
    check();
  });
  get("kinds").addEventListener("change", event => { draft(0).kind = event.target.value; check(); });

  /** 送出一個動作。需要真人驗證的先驗證，回傳收件端的答覆或錯誤代碼。 */
  async function deliver(record, verify, box) {
    busy = true;
    const view = Object.values(views).filter(v => !v.hidden);
    let reply = { error: "turnstile" }, token = "";
    if (verify) {
      box.after(human);
      view.forEach(v => { v.inert = !v.contains(human); });
      say("正在確認你不是機器人，出現核取方塊時請勾選。");
    }
    try {
      if (verify) token = await askHuman(await loadTurnstile(), human, "board", id => { widget = id; });
      reply = await post("/api/board", JSON.stringify({ format: FORMAT, ...record }), token);
    } catch { /* 驗證沒有載入或沒有通過 */ }
    if (widget !== undefined) window.turnstile.remove(widget);
    widget = undefined;
    view.forEach(v => { v.inert = false; });
    busy = false;
    say("");
    return reply;
  }
  send.addEventListener("click", async () => {
    if (send.disabled) return;
    const parent = where().id, kept = draft(parent), written = kept.text;
    send.disabled = text.readOnly = true;
    error.textContent = "";
    const reply = await deliver({ act: "post", parent, kind: parent ? "" : kept.kind, text: written, key: kept.key }, true, send);
    text.readOnly = false;
    const [saved] = reply.post ? readPosts({ posts: [reply.post] }) : [];
    if (!saved) {
      error.textContent = failure(reply.error);
      check();
      return;
    }
    keep(m => { m.keys[saved.id] = kept.key; });
    drafts.delete(parent);
    if (parent) {
      if (thread && !thread.some(p => p.id === saved.id)) thread.push(saved);
      if (where().id !== parent) return;
      drawThread();
      fill(parent);
      say("回覆已公開。");
      posts.lastElementChild.scrollIntoView({ block: "center", behavior: "smooth" });
    } else {
      thread = [saved];
      if (list) list.unshift(saved);
      if (where().view !== "write") return drawList();
      history.replaceState(null, "", "?t=" + saved.id);
      await show(true);
      say("留言已公開。之後可以從這一頁看回覆，也可以自己刪除。");
    }
  });

  // ── 同感、刪除、檢舉 ──
  async function like(p, button) {
    if (busy || liked(p)) return;
    // 先顯示結果，失敗再改回來
    const count = n => {
      for (const target of [list?.find(x => x.id === p.id), thread?.find(x => x.id === p.id)]) if (target) target.likes = Math.max(0, target.likes + n);
    };
    const redraw = () => {
      const target = list?.find(x => x.id === p.id) ?? thread?.find(x => x.id === p.id) ?? p, held = document.activeElement?.dataset?.like === String(p.id);
      document.querySelectorAll(`[data-like="${p.id}"]`).forEach(el => el.replaceWith(likeButton(target)));
      if (held) [...document.querySelectorAll(`[data-like="${p.id}"]`)].find(el => el.offsetParent)?.focus();
    };
    keep(m => m.liked.push(p.id));
    count(1);
    button.focus({ preventScroll: true });
    redraw();
    const reply = await post("/api/board", JSON.stringify({ format: FORMAT, act: "like", id: p.id }), "");
    if (reply.liked === true) return;
    keep(m => { m.liked = m.liked.filter(id => id !== p.id); });
    count(-1);
    redraw();
    say(reply.error === "gone" ? "這則留言已經不在了。" : "沒有記到你的同感，請稍後再按一次。", true);
  }
  async function erase(p, button) {
    if (busy) return;
    if (!button.dataset.sure) {
      button.dataset.sure = "1";
      button.textContent = "確定刪除？再按一次";
      setTimeout(() => { delete button.dataset.sure; button.textContent = "刪除"; }, 6000);
      return;
    }
    const reply = await deliver({ act: "delete", id: p.id, key: mine.keys[p.id] }, false);
    if (reply.deleted !== true && reply.error !== "gone") return say("沒有刪除成功，請稍後再試一次。", true);
    keep(m => { delete m.keys[p.id]; });
    drafts.delete(p.id);
    list = list?.filter(x => x.id !== p.id) ?? null;
    if (p.id === thread?.[0].id) {
      thread = null;
      move("/board/");
    } else {
      thread = thread.filter(x => x.id !== p.id);
      drawThread();
    }
    say("已刪除。");
  }
  function openFlag(p) {
    flagging = p;
    get("flag-quote").textContent = p.text;
    document.querySelectorAll("[name=reason]").forEach(input => { input.checked = false; });
    flagSend.disabled = true;
    flagError.textContent = "";
    say("");
    views.thread.hidden = views.write.hidden = true;
    views.flag.hidden = false;
    get("flag-title").focus();
  }
  const picked = () => document.querySelector("[name=reason]:checked")?.value;
  function closeFlag() {
    views.flag.hidden = true;
    views.thread.hidden = views.write.hidden = false;
    flagging = null;
  }
  views.flag.addEventListener("change", () => { flagSend.disabled = busy || !picked(); });
  get("flag-cancel").addEventListener("click", () => { closeFlag(); views.thread.querySelector("h1").focus({ preventScroll: true }); });
  flagSend.addEventListener("click", async () => {
    const target = flagging;
    if (busy || !target || !picked()) return;
    flagSend.disabled = true;
    flagError.textContent = "";
    const reply = await deliver({ act: "flag", id: target.id, reason: picked() }, true, flagSend);
    if (flagging !== target) return;
    if (reply.flagged === true || reply.error === "gone") {
      closeFlag();
      say(reply.flagged ? "已送出檢舉，管理員會看。" : "這則留言已經不在了，不用再檢舉。");
      done.focus();
    } else {
      flagError.textContent = failure(reply.error).replace("內容還在。", "");
      flagSend.disabled = false;
    }
  });

  // ── 清單的操作 ──
  tabs.forEach(tab => tab.addEventListener("click", () => { filter = tab.dataset.state; drawList(); }));
  sort.addEventListener("change", drawList);
  more.addEventListener("click", async () => {
    more.disabled = true;
    try {
      const found = await read("/before/" + list.at(-1).id);
      hasMore = found.more;
      list.push(...found.posts.filter(p => !list.some(x => x.id === p.id)));
      drawList();
    } catch { say("暫時讀不到更早的留言，請稍後再試。", true); }
    more.disabled = false;
  });
  get("forget").addEventListener("click", () => {
    keep(m => { m.keys = {}; m.liked = []; });
    drawList();
    say("已清除。之前的留言還在，但這台裝置不能再刪除它們。");
  });
  get("new").addEventListener("click", go);
  document.querySelector("[data-board-home]").addEventListener("click", go);
  addEventListener("popstate", () => { say(""); show(true); });
  // 切回這個分頁時才更新，不在背景一直問。寫到一半或正在檢舉時不動畫面。
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !busy && !flagging && Date.now() - seen > 30000 && where().view !== "write") show();
  });
  addEventListener("beforeunload", event => { if ([...drafts.values()].some(d => d.text.trim().length > 20)) event.preventDefault(); });
  get("mine").hidden = !remembers();
  await show();
}
