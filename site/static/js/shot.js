// 檢舉附的結果截圖。貼上、拖曳或選檔後，在自己的裝置上縮小、塗黑，再重新編碼成 JPEG。
// 重新編碼後只剩畫面本身，拍攝地點、時間和塗黑前的內容都不會留在檔案裡。
const TYPES = ["image/png", "image/jpeg", "image/webp"];
const LONGEST = 2000, MAX_PIXELS = 60e6, MAX_FILE = 25e6, MAX_BYTES = 295000;
const QUALITY = [[1, .9], [1, .75], [.75, .75], [.6, .7], [.45, .65], [.3, .6]];

const encode = (canvas, quality) => new Promise(done => canvas.toBlob(done, "image/jpeg", quality));
const base64 = blob => new Promise((done, failed) => {
  const reader = new FileReader();
  reader.addEventListener("load", () => done(reader.result.slice(reader.result.indexOf(",") + 1)));
  reader.addEventListener("error", failed);
  reader.readAsDataURL(blob);
});

/** @param changed 有沒有圖片、是否同意改變時呼叫 */
export function screenshot(changed) {
  const get = name => document.getElementById("flag-" + name);
  const area = get("shot"), file = get("file"), edit = get("edit"), canvas = get("canvas"), agree = get("agree"), error = get("shot-error"), undo = get("undo");
  const pen = canvas.getContext("2d");
  let picture = null, boxes = [], start = null, turn = 0;

  function draw(extra) {
    pen.drawImage(picture, 0, 0);
    pen.fillStyle = "#000";
    for (const box of [...boxes, extra].filter(Boolean)) pen.fillRect(...box);
    undo.disabled = !boxes.length;
  }
  function clear() {
    turn++;
    picture = null;
    boxes = [];
    start = null;
    canvas.width = canvas.height = 1;
    edit.hidden = true;
    agree.checked = false;
    file.value = "";
    changed();
  }
  async function load(blob) {
    if (!blob) return;
    clear();
    const mine = turn;
    error.textContent = "";
    let bitmap;
    try {
      if (!TYPES.includes(blob.type) || blob.size > MAX_FILE) throw new Error();
      bitmap = await createImageBitmap(blob);
      if (bitmap.width * bitmap.height > MAX_PIXELS) throw new Error();
    } catch {
      bitmap?.close();
      if (mine === turn) error.textContent = "這張圖讀不出來，請改用 PNG 或 JPG 截圖。";
      return;
    }
    if (mine !== turn) return void bitmap.close();
    const scale = Math.min(1, LONGEST / Math.max(bitmap.width, bitmap.height));
    picture = document.createElement("canvas");
    canvas.width = picture.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = picture.height = Math.max(1, Math.round(bitmap.height * scale));
    const paper = picture.getContext("2d");
    paper.fillStyle = "#fff";   // 透明的地方存成 JPEG 會變黑
    paper.fillRect(0, 0, picture.width, picture.height);
    paper.imageSmoothingQuality = "high";
    paper.drawImage(bitmap, 0, 0, picture.width, picture.height);
    bitmap.close();
    edit.hidden = false;
    draw();
    changed();
  }

  const point = event => {
    const box = canvas.getBoundingClientRect();
    return [(event.clientX - box.left) / box.width * canvas.width, (event.clientY - box.top) / box.height * canvas.height];
  };
  const between = ([x, y], [u, v]) => [Math.min(x, u), Math.min(y, v), Math.abs(u - x), Math.abs(v - y)];
  canvas.addEventListener("pointerdown", event => {
    if (event.button) return;
    start = point(event);
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", event => { if (start) draw(between(start, point(event))); });
  canvas.addEventListener("pointerup", event => {
    if (!start) return;
    const box = between(start, point(event));
    start = null;
    // 輕點一下不算，避免留下看不見的小點
    if (box[2] > 3 && box[3] > 3) boxes.push(box);
    draw();
  });
  canvas.addEventListener("pointercancel", () => { start = null; if (picture) draw(); });
  undo.addEventListener("click", () => { boxes.pop(); draw(); });
  get("drop").addEventListener("click", () => { clear(); file.focus(); });
  agree.addEventListener("change", changed);
  file.addEventListener("change", () => load(file.files[0]));

  // 沒對準也不會讓瀏覽器直接打開圖片、離開這一頁
  const dropped = event => event.dataTransfer?.types.includes("Files");
  document.addEventListener("dragover", event => { if (dropped(event)) { event.preventDefault(); area.classList.add("is-over"); } });
  document.addEventListener("dragleave", event => { if (!event.relatedTarget) area.classList.remove("is-over"); });
  document.addEventListener("drop", event => {
    if (!dropped(event)) return;
    event.preventDefault();
    area.classList.remove("is-over");
    if (area.checkVisibility()) load(event.dataTransfer.files[0]);
  });
  document.addEventListener("paste", event => {
    const image = [...event.clipboardData?.files ?? []].find(f => f.type.startsWith("image/"));
    if (!image || !area.checkVisibility()) return;
    event.preventDefault();
    load(image);
  });

  return {
    clear,
    /** 沒有圖片，或已經確認塗掉個資，才能送出 */
    ready: () => !picture || agree.checked,
    /** 回傳 base64，沒有圖片時是空字串 */
    async data() {
      if (!picture) return "";
      draw();
      const small = document.createElement("canvas");
      for (const [scale, quality] of QUALITY) {
        small.width = Math.max(1, Math.round(canvas.width * scale));
        small.height = Math.max(1, Math.round(canvas.height * scale));
        const paper = small.getContext("2d");
        paper.imageSmoothingQuality = "high";
        paper.drawImage(canvas, 0, 0, small.width, small.height);
        const blob = await encode(small, quality);
        if (blob?.type === "image/jpeg" && blob.size <= MAX_BYTES) return base64(blob);
      }
      throw new Error("image");
    },
  };
}
