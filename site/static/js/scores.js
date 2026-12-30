// 劃卡元件：每科一排 0–15 的橢圓格，點一下劃記（塗黑），再點一次擦掉。
// 每一頁共用同一份級分（localStorage），任何一處改了，其他元件會同步。

import { h, getScores, setScores, hasScores, SUBJECTS, SUBJECT_NAMES } from "./core.js";

/**
 * @param container 放元件的容器
 * @param opts.subjects 要顯示哪些科目（預設全部）
 * @param opts.needed   標示「本系採計」的科目
 */
export function scoreEditor(container, { subjects = SUBJECTS, needed = [] } = {}) {
  let scores = getScores();
  const rows = new Map();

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
  }

  container.replaceChildren();
  for (const k of subjects) {
    const val = h("span", { class: "se-val" });
    const group = h("div", { class: "bubbles", role: "radiogroup", "aria-label": `${SUBJECT_NAMES[k]}級分` });
    const bubbles = [];
    for (let v = 0; v <= 15; v++) {
      const b = h("button", { type: "button", class: "bubble", role: "radio", "aria-checked": "false", "aria-label": `${SUBJECT_NAMES[k]} ${v} 級分` },
        h("span", null, v));
      b.addEventListener("click", () => {
        const next = { ...scores };
        if (next[k] === v) delete next[k];   // 再點一次＝擦掉
        else next[k] = v;
        commit(next);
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
    rows.set(k, { val, bubbles });
    container.append(row);
  }
  const total = h("div", { class: "se-total" });
  container.append(total);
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
  scoreEditor(editor);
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
