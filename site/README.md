# 前端元件與樣式

新增頁面或分析區塊時，請先沿用這裡的元件。視覺語言是「答案卡」，樣式都在 `static/css/style.css`，HTML 由 `tools/pages.py` 產生。

## 原則

- 紅色（`--red-*`）只用在印刷線、欄位名稱和「你」。鉛筆黑（`--pencil`）用在資料與劃記。顏色一律用變數，深色模式才會一起換。
- 判定不能只靠顏色，要有圖示和文字，請用 `verdictChip()`。
- 標「差幾級分」時要寫明是哪一科或哪一關。卡住的關卡不一定是畫面上最大的那個數字。
- 內文至少 12px。手機上可點的東西高度至少 40px。先看 390px 寬，再看桌機。
- 沒有廣告、不追蹤，級分不離開瀏覽器。新增 localStorage 項目時，要同步更新隱私說明頁，並提供清除方式。

## 可重用元件

| 需要 | 使用 |
|---|---|
| 區塊標題（一、二、三） | `pages.q_head(no, title, note)` |
| 白色內容區 | `<div class="sheet">`，貼邊清單加 `flush` |
| 答案卡外框 | `<section class="omr">` |
| 表頭欄位 | `.fields`、`.field`、`.f-label`、`.f-value` |
| 並排入口 | `.entries`、`.entry` |
| 來源標籤 | `pages.badge(label)`，JS 用 `badge()` |
| 高於／同分／低於 | JS `verdictChip(verdict, 文字)` |
| 逐關門檻 | `pages.step_row()` |
| 檢定標準 | `pages.check_chips()` |
| 劃卡輸入 | JS `scoreEditor(el, { subjects })` |
| 一行級分 | JS `scoreStrip(el)`，會自動更新 |
| 圖表 | `charts.js` 的 `trendChart()`、`distChart()`，並排放在 `.chart-stack` |
| 空狀態 | `.empty-state`，附上能解決問題的按鈕 |
| 資格標籤 | `.kind k-limit`（限定資格）、`k-prefer`、`k-bind`、`k-extra`、`k-style`，一定要有文字 |
| 校系介紹連結 | JS `introLine(intro, dept)`，資料用 `loadIntro()` 載入 |
| 試算與落點的切換 | `pages.mode_switch(ctx, 目前頁)`。歷年結果用實線、估算用虛線標籤（`.path-past`、`.path-next`） |
| 通往落點分析的入口 | 校系頁 `placement_entry()`，清單頁 `placement_list_link(ctx, "school"／"group"／"major", 值, 文字)` |
| 已套用的條件 | `.chips`、`.chip`，點一下就移除，旁邊放「清除全部」 |
| 口袋名單按鈕 | JS `pocketButton(識別碼, 名稱)`，狀態改變時發出 `at:pocket` |

級分改變時會發出 `at:scores` 事件，新元件請監聽它，不要自己讀寫 `localStorage`。

## 換頁與返回

清單頁的狀態由 `trail.js` 管理，新的清單請沿用。

- 公開的篩選條件（學校、學群、排序、分頁）放網址。輸入的文字、展開的項目和捲動位置放 `history.state`，不進網址。級分兩邊都不放。
- 微調條件用 `save()` 取代目前紀錄。換頁或換到另一份清單用 `save(…, { push: true })`，上一頁才回得來。
- 從清單點進來的頁面，路徑列會自動出現「← 回某某清單」，不必另外加按鈕。
- 指定校系的落點網址是 `/placement/?dept=<校系頁網址代碼>`，沒有校系頁的新系組用 `116-<代碼>`。116 年的代碼很多換了主人，不能拿歷年代碼直接對，只能用 `placement_links()` 給的對應。
- 完整的 `placement.json` 只有落點頁載入。

## 上線設定

- `SITE_URL` 有值時才輸出 canonical、分享圖網址與 sitemap。尚未開放的頁面傳 `layout(index=False)`，會標 `noindex` 並從 sitemap 排除。
- `dist/_headers` 是 Cloudflare Pages 的安全性與快取標頭。內容安全政策只允許本站程式，不要加行內 `<script>` 或外部資源；`tests/test_site.py` 會帶著同樣的標頭開瀏覽器檢查。

## 校系介紹

內容都在 `data/intro/`，改文字不用動程式，改完跑 `python -m pytest tests/test_intro.py` 再建站。

- `groups.json`：青年儲蓄帳戶、公費生、弱勢招生等組別的條件。`match` 比對系名，`school` 限定校碼。條件要附來源網址，查不到就寫查不到。
- `groups.json` 的 `related`：跨系招生會分到哪些系，或改名前的系名。落點頁會連到那些系的校系頁。要附官方名單，系名須和校系頁相同，查不到時建置會停下。
- `majors.tsv`：131 個學類的「在學什麼」和「先知道的事」，本站自己寫，不抄官方文字。
- `voices.json`：學長姐分享，分學類、校系、學校三層。每則用自己的話改寫、附原文連結，不寫發文者和老師的名字，不收 2020 年以前的文章。`see` 是 `[看板, 文章編號, 連結文字]`。
- `collego.csv`、`ioh.csv` 由 `tools/intro/fetch.py` 產生。Threads、PTT、Reddit 不允許程式讀取，不要寫爬蟲；看到好文章請手動加進 `voices.json`。

黏在頁首下方的有校系頁的學年度列、試算頁的分類列、清單頁的篩選列。新的黏頂元素不要和它們疊在一起。
