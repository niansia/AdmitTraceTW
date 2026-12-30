// 劃卡元件：每科一排 0–15 的橢圓格，點一下劃記（塗黑），再點一次擦掉。
// 寬螢幕一次看整張卡。手機一次只出現一科，劃完自動換下一科，上面的科目格可以隨時跳回去改。
// 每一頁共用同一份級分（localStorage），任何一處改了，其他元件會同步。

import { h, getScores, setScores, hasScores, SUBJECTS, SUBJECT_NAMES } from "./core.js";

/**
 * @param container 放元件的容器
 * @param opts.subjects 要顯示哪些科目（預設全部）
 * @param opts.needed   標示「本系採計」的科目
 * @param opts.onDone   手機劃到最後一科時，按「劃好了」要做的事；沒給就不顯示這個按鈕
 */
export function scoreEditor(container, { subjects = SUBJECTS, needed = [], onDone } = {}) {
  let scores = getScores();
  const rows = new Map(), cells = new Map();
  // 從還沒劃到的地方接著劃；都劃過了就從第一科開始檢查
  const filledTo = subjects.findLastIndex(k => k in scores);
  let active = subjects[filledTo + 1] || subjects[0];
  let timer;

  /** 手機目前顯示哪一科。寬螢幕由 CSS 全部顯示，不受影響。 */
  function turnTo(k) {
    clearTimeout(timer);
    const left = rows.get(active), focused = left.row.contains(document.activeElement);
    active = k;
    rows.forEach(({ row }, key) => row.classList.toggle("is-active", key === k));
    cells.forEach(({ cell }, key) => cell.setAttribute("aria-pressed", String(key === k)));
    const last = k === subjects.at(-1);
    skip.textContent = last ? "劃好了" : k in scores ? "下一科" : "沒考，下一科";
    skip.hidden = last && !(onDone && subjects.some(x => x in scores));
    // 剛才那一科收起來時，焦點跟著到新的一科，報讀軟體才不會迷路
    if (focused && !left.row.offsetParent) rows.get(k).bubbles.find(b => b.tabIndex === 0)?.focus({ preventScroll: true });
  }
  /** 往後找還沒劃的科目；沒有就停在原地。跳過的科目不會再繞回去問。 */
  const nextEmpty = k => subjects.slice(subjects.indexOf(k) + 1).find(x => !(x in scores)) || k;

  function commit(next) {
    scores = next;
    setScores(next);
    paint();
  }

  function paint() {
    rows.forEach(({ val, bubbles }, k) => {
      const v = scores[k];
      val.textContent = v == null ? "—" : v;
      val.classList.toggle("is-empty", v == null);
      cells.get(k).cell.classList.toggle("is-empty", v == null);
      cells.get(k).value.textContent = v ?? "—";
      cells.get(k).cell.setAttribute("aria-label", SUBJECT_NAMES[k] + (v == null ? " 還沒劃" : " " + v + " 級分"));
      bubbles.forEach((b, i) => {
        const on = v === i;
        b.setAttribute("aria-checked", String(on));
        // 同一科只有一格能用 Tab 進入（有劃記的那格，沒劃就第一格）
        b.tabIndex = (v == null ? i === 0 : on) ? 0 : -1;
      });
    });
    const filled = subjects.filter(k => k in scores);
    // 不顯示總和：108 課綱各校系採計科目不同，數A、數B 也可能都考，全部加起來沒有意義
    total.replaceChildren(
      h("span", null, `已劃 ${filled.length} / ${subjects.length} 科`),
      h("span", null, filled.length ? "點同一格可以擦掉" : "每科點一格"));
    turnTo(active);
  }

  const skip = h("button", { type: "button", class: "link-btn se-skip", onclick: () => {
    const next = subjects[subjects.indexOf(active) + 1];
    if (next) turnTo(next); else onDone();
  } });
  const picker = h("div", { class: "se-pick score-strip", role: "group", "aria-label": "選擇要劃的科目" });
  picker.style.setProperty("--n", subjects.length);
  for (const k of subjects) {
    const value = h("b", null, "—");
    const cell = h("button", { type: "button", class: "ss-cell", onclick: () => turnTo(k) }, h("i", null, k), value);
    cells.set(k, { cell, value });
    picker.append(cell);
  }
  container.replaceChildren(picker);
  for (const k of subjects) {
    const val = h("span", { class: "se-val" });
    const group = h("div", { class: "bubbles", role: "radiogroup", "aria-label": `${SUBJECT_NAMES[k]}級分` });
    const bubbles = [];
    for (let v = 0; v <= 15; v++) {
      const b = h("button", { type: "button", class: "bubble", role: "radio", "aria-checked": "false", "aria-label": `${SUBJECT_NAMES[k]} ${v} 級分` },
        h("span", null, v));
      b.addEventListener("click", event => {
        const next = { ...scores };
        if (next[k] === v) delete next[k];   // 再點一次＝擦掉
        else next[k] = v;
        const marked = k in next && !(k in scores);
        commit(next);
        // 第一次劃這一科才換下一科，停一下讓人看到塗黑；改級分時留在原地。鍵盤和報讀軟體自己切換，不搶焦點
        if (marked && event.detail) timer = setTimeout(() => turnTo(nextEmpty(k)), 320);
      });
      b.addEventListener("keydown", e => {
        const d = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key];
        if (d) {
          e.preventDefault();
          const nv = Math.max(0, Math.min(15, (scores[k] ?? v) + d));
          commit({ ...scores, [k]: nv });
          bubbles[nv].focus();
        } else if (e.key === "Backspace" || e.key === "Delete") {
          e.preventDefault();
          const next = { ...scores };
          delete next[k];
          commit(next);
        }
      });
      bubbles.push(b);
      group.append(b);
    }
    const row = h("div", { class: "se-row" + (needed.includes(k) ? " is-needed" : ""), "data-subj": k },
      h("div", { class: "se-head" }, h("span", { class: "se-label" }, SUBJECT_NAMES[k]), val),
      group);
    rows.set(k, { row, val, bubbles });
    container.append(row);
  }
  const total = h("div", { class: "se-total" });
  container.append(skip, total);
  paint();

  window.addEventListener("at:scores", e => {
    if (e.detail === scores) return;
    scores = getScores();
    paint();
  });
}

/** 級分條：一行看完已劃的級分（國 12、英 13…），級分改變時自動更新 */
export function scoreStrip(el, { subjects = SUBJECTS } = {}) {
  el.classList.add("score-strip");
  const paint = () => {
    const scores = getScores();
    el.replaceChildren(...subjects.map(k => h("span", { class: "ss-cell" + (k in scores ? "" : " is-empty") },
      h("i", null, k), h("b", null, scores[k] ?? "—"))));
  };
  window.addEventListener("at:scores", paint);
  paint();
}

/** 首頁與試算頁的答案卡。窄螢幕上已經劃過級分時先收成級分條，讓結果直接出現；桌機永遠展開（由 CSS 控制）。 */
export function initScoreCard(card) {
  const toggle = card.querySelector("[data-score-toggle]");
  const editor = card.querySelector("[data-score-editor]");
  scoreEditor(editor, { onDone: () => { setOpen(false); toggle.focus({ preventScroll: true }); } });
  scoreStrip(card.querySelector("[data-score-strip]"));
  editor.id ||= "score-editor";
  toggle.setAttribute("aria-controls", editor.id);
  const setOpen = open => {
    card.classList.toggle("is-collapsed", !open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.textContent = open ? "劃好了" : "修改級分";
  };
  const sync = () => {
    toggle.hidden = !hasScores();
    if (toggle.hidden) setOpen(true);
  };
  toggle.addEventListener("click", () => setOpen(card.classList.contains("is-collapsed")));
  window.addEventListener("at:scores", sync);
  setOpen(!hasScores());
  sync();
  bindClear(card);
}

/** 「清除」按鈕。清掉後變成「復原」，誤觸可以救回；舊級分只留在記憶體，離開頁面就沒了。 */
export function bindClear(root = document) {
  root.querySelectorAll("[data-clear-scores]").forEach(b => {
    let undo = null;
    const paint = () => {
      b.textContent = undo ? "復原" : "清除";
      b.hidden = !undo && !hasScores();
    };
    b.addEventListener("click", () => {
      if (undo) { setScores(undo); return; }
      const previous = getScores();
      setScores({});
      undo = previous;
      paint();
    });
    window.addEventListener("at:scores", () => { undo = null; paint(); });
    paint();
  });
}
