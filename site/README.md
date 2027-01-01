# 前端元件與樣式

新增頁面或分析區塊時，請先沿用這裡的元件。視覺語言是「答案卡」，樣式都在 `static/css/style.css`，HTML 由 `tools/pages.py` 產生。

## 原則

- 紅色（`--red-*`）只用在印刷線、欄位名稱和「你」。鉛筆黑（`--pencil`）用在資料與劃記。顏色一律用變數，深色模式才會一起換。
- 判定不能只靠顏色，要有圖示和文字，請用 `verdictChip()`。
- 標「差幾級分」時要寫明是哪一科或哪一關。卡住的關卡不一定是畫面上最大的那個數字。
- 內文至少 12px。手機上可點的東西高度至少 40px。先看 390px 寬，再看桌機。
- **一次只看一件事。** 一頁先回答最主要的問題，其他的收進索引標籤、`<details>` 或點開後的內容。加新區塊前，先想它屬於哪一份，不要往下接成長頁。
- 同一件事只寫一次。頁首一行說明，詳細規則放「怎麼看」。清單的一列只放校系、結論和一行依據，其餘點進去看。
- 落點分析頁首的預估警示要一直看得到，不能只放在彈窗。說明彈窗（`placement_note()`）第一次進來自動打開，看過記在 `at.placement-note`。回測數字從 `backtest.json` 讀，「常見做法」不點名，也不寫沒查證過的事。
- 沒有廣告、不追蹤，級分不離開瀏覽器。新增 localStorage 項目時，要同步更新隱私說明頁，並提供清除方式。

## 可重用元件

| 需要 | 使用 |
|---|---|
| 索引標籤（一頁分成幾份） | `pages.folio(名稱, [(id, 標籤, 數量)])` 加 `pages.folio_page(id, 內容)`，切換由 `folio.js` 處理 |
| 收起來的說明 | `<details class="fold">`，標題寫成讀者會問的問題 |
| 清單上方的筆數與排序 | `.list-bar`，右邊放 `.quiet-select` |
| 區塊標題（一、二、三） | `pages.q_head(no, title, note)` |
| 白色內容區 | `<div class="sheet">`，貼邊清單加 `flush` |
| 答案卡外框 | `<section class="omr">` |
| 表頭欄位 | `.fields`、`.field`、`.f-label`、`.f-value` |
| 來源標籤 | `pages.badge(label)`，JS 用 `badge()`。`web`（網路分享）以篇數計，由 `pages.web_links()` 附原文連結，不進試算 |
| 高於／同分／低於 | JS `verdictChip(verdict, 文字)` |
| 逐關門檻 | `pages.step_row()` |
| 檢定標準 | `pages.check_chips()` |
| 劃卡輸入 | JS `scoreEditor(el, { subjects })`。640px 以上看整張卡，手機一次劃一科 |
| 一行級分 | JS `scoreStrip(el)`，會自動更新 |
| 全國名次 | JS `cumulative.js` 的 `standing(ceec, 年, 組合, 級分)`，回傳名次區間、同級分人數和前幾 % |
| 圖表 | `charts.js` 的 `trendChart()`、`distChart()`，並排放在 `.chart-stack` |
| 空狀態 | `.empty-state`，附上能解決問題的按鈕 |
| 資格標籤 | `.kind k-limit`（限定資格）、`k-prefer`、`k-bind`、`k-extra`、`k-style`，一定要有文字 |
| 校系介紹連結 | JS `introLine(intro, dept)`，資料用 `loadIntro()` 載入 |
| 試算與落點的切換 | `pages.mode_switch(ctx, 目前頁)`。歷年結果用實線、估算用虛線標籤（`.path-past`、`.path-next`） |
| 通往落點分析的入口 | 校系頁 `placement_entry()`，清單頁 `placement_list_link(ctx, "school"／"group"／"major", 值, 文字)` |
| 已套用的條件 | `.chips`、`.chip`，點一下就移除，旁邊放「清除全部」 |
| 口袋名單按鈕 | JS `pocketButton(識別碼, 名稱)`，狀態改變時發出 `at:pocket` |
| 填寫回報的回條 | `pages.report_slip()`，首頁用。清單和校系頁用一行的 `pages.report_line(116 年代碼, 說明)` |
| 分享按鈕 | JS `shareButton(() => 網址, 標題)`，網址不可帶級分 |

索引標籤是普通的錨點連結：網址的 `#` 可以指到標籤，也可以指到標籤裡的任何一段，`folio.js` 會先翻到那一份再捲過去。收起來的內容用 `hidden="until-found"`，瀏覽器的「在頁面中尋找」仍找得到，沒有 JavaScript 時錨點也會打開。`.folio-page` 本身不要加內距或邊框，收起來時才不會留下空白。

級分改變時會發出 `at:scores` 事件，新元件請監聽它，不要自己讀寫 `localStorage`。

## 116 年篩選標準

- `/criteria/` 用 `criteria.js` 讀取 `criteria.json`，分則與欄位定義見 [年度資料說明](../docs/data-116.md)。完整分則只取特殊倍率，二階資料不隨頁面送出。異動以年度檔的 `flags` 為準，去年倍率不完整時不宣稱相同。
- `/criteria/?dept=006422` 是今年政大資工。搜尋也認得舊名。去年的資科系由 `previous` 對到 `/d/006412/`，今年落點則使用 `/placement/?dept=116-006422`。回報只傳當年六碼。分組調整或有多個歷年組別時，不選一個作為比較基準。
- `unseen` 只顯示去年沒有同名校系。缺值顯示「尚未收錄，請查簡章」，分則有特殊倍率原文時依原文呈現。簡章明列無比序、只檢定與未收錄三者分開。
- 分則頁收藏沿用落點識別碼。預測若沿用去年設定，只在 `previous` 唯一且歷年頁核對相符時提示當年分則，未將今年比序併入機率。超篩採計只有一份來源，正式簡章優先。

## 填寫回報的入口

放榜那幾天考生要一眼找到，所以入口固定在五個地方：每一頁的頁首、首頁回條、歷年超篩清單、校系頁的門檻說明，以及頁尾。

- 開放前後的畫面由 `<html data-open>` 切換，`THEME_SCRIPT` 在畫出內容前依 `submission.OPENS` 判斷，到時間不必重新部署。要分開顯示的內容加上 `.slip-wait`（開放前）和 `.slip-now`（開放後）。
- `data-open` 只決定外觀。能不能送出由 `submit.js` 判斷，收件端會再用伺服器時間檢查一次。
- 校系頁帶到填寫頁的是 `/submit/?dept=<116 年代碼>`，同系或已核對更名且跨年一對一時才預選。考生仍要自己確認系組。當年官表核對前，比序只作填寫提示，不能拿來推算最低級分。
- 檢舉連結是 `/flag/?dept=<116 年代碼>#<哪一項>`。`#` 後面不會送到伺服器，內容是公開清單上的級分，不是考生自己的。

## 換頁與返回

清單頁的狀態由 `trail.js` 管理，新的清單請沿用。

- 公開的篩選條件（學校、學群、排序、分頁）放網址。輸入的文字、展開的項目和捲動位置放 `history.state`，不進網址。級分兩邊都不放。
- 微調條件用 `save()` 取代目前紀錄。換頁或換到另一份清單用 `save(…, { push: true })`，上一頁才回得來。
- 從清單點進來的頁面，路徑列會自動出現「← 回某某清單」，不必另外加按鈕。
- 指定校系的落點網址是 `/placement/?dept=<校系頁網址代碼>`，沒有校系頁的新系組用 `116-<代碼>`。116 年的代碼很多換了主人，不能拿歷年代碼直接對，只能用 `placement_links()` 給的對應。
- 完整的 `placement.json` 和 `ceec.json` 只有落點頁載入。
- 落點頁的「科目組合位置」用 `/placement/#standing` 直接打開。選了哪幾科放 `history.state`，級分不進網址。

## 全國名次

`ceec.json` 是大考中心公布的各級分人數，由 `tools/cumulative.py` 從 `data/ceec/cumulative.csv` 整理，換算在瀏覽器進行。

- 同級分的人名次相同，所以一律寫成區間（第 6,267–7,732 名）。只寫一個百分比時用區間後面那一端（前 10.2%）。
- 名次是「報考這些科目的全國考生」的排名，不是某個系申請者的排名，頁面上要寫清楚。
- 官方只公布單科和 2 至 4 科組合。五科以上不要自行估算。
- `ceec.json` 載入失敗時不顯示名次，機率照常計算。

## 上線設定

- `SITE_URL` 有值時才輸出 canonical、分享圖網址與 sitemap。尚未開放的頁面傳 `layout(index=False)`，會標 `noindex` 並從 sitemap 排除。
- `dist/_headers` 是 Cloudflare Pages 的安全性與快取標頭。內容安全政策只允許本站程式，不要加行內 `<script>`、`style` 屬性或外部資源；`tests/test_site.py` 會帶著同樣的標頭開瀏覽器檢查。

## 安全

校系資料與試算使用靜態檔案。頁尾的[造訪計數](../tools/visits/README.md)獨立存放，只累加次數，不能修改招生資料。116 年即時回報由 [worker/](../worker/README.md) 提供，已寫好但尚未部署。計數與回報不共用資料庫。

- 建站時所有字串經過 `esc()`，寫出前再由 `tools/safety.py` 檢查一次。出現名單外的程式、行內屬性、外部資源、可疑連結，或 CSV 裡會被 Excel 當成公式的內容，建置就會停下。
- 前端只用 `h()`、`s()` 建立元素，不用 `innerHTML`。瀏覽器也會依內容安全政策（Trusted Types）擋下這類寫法。
- 網址參數、`#` 和 localStorage 都可能被改過，讀出來先檢查格式。校系識別碼用 `isCode()`，查表時不要直接拿網址的字串當鍵值就相信結果。
- 新頁面加進 `tests/test_security.py` 的 `PAGES_TO_BREAK`，測試會用惡意網址和壞掉的本機資料開一次。
- 瀏覽器的檢查一律不算數。收件端會重新驗證日期、代碼、比序和數值範圍，限制大小與次數。回報通過後直接公開在即時清單，不可改動歷年門檻，也不進劃卡試算。
- `shot.js` 在考生的裝置上縮小、塗黑截圖並重新編碼成 JPEG，再交給 `flag.js` 送出。原圖不離開裝置，也不寫進本機儲存。
- `live.js` 只接受格式正確的列，其餘丟掉。收件端連不上時，頁面原有的資料照常顯示。
- 建站時設定 `SUBMIT_SITEKEY`，填寫頁才會出現「送出」。同時多出 `/live/`、`/flag/`、`/board/`、`/admin/` 和校系頁的當年回報。`_headers` 只在 `/submit/`、`/flag/` 和 `/board/` 多准許 Turnstile，其他頁維持原樣。Turnstile 在按下「送出」後才載入，只能經由 `submit.js` 裡那個固定網址。惡意輸入測試在 `tests/test_live.py` 和 `tests/test_board.py`。
- `board.js` 是留言板。別人寫的內容一律用文字節點放上去，不解析網址或標記。只有收件端標成站長的回覆，才把 `https://` 網址做成連結。`localStorage` 的 `at.board` 存自己留言的刪除金鑰和按過同感的編號，清單底部可以清除。
- `admin.js` 是管理員的註冊頁和後台，沒有任何頁面連過去。畫面上的權限只是方便操作，真正的檢查都在 `worker/src/admin.js`。考生寫的內容一樣只用文字節點。草稿只留在記憶體，不寫進 `localStorage`。測試在 `tests/test_admin.py`，用瀏覽器的虛擬指紋裝置跑。
- 收件端存的欄位或保存天數有變，隱私說明 `pages.online_privacy()`、`pages.board_privacy()` 要一起改。

## 校系介紹

內容都在 `data/intro/`，改文字不用動程式，改完跑 `python -m pytest tests/test_intro.py` 再建站。

- `groups.json`：青年儲蓄帳戶、公費生、弱勢招生等組別的條件。`match` 比對系名，`school` 限定校碼。條件要附來源網址，查不到就寫查不到。
- `groups.json` 的 `related`：跨系招生會分到哪些系，或改名前的系名。落點頁會連到那些系的校系頁。要附官方名單，系名須和校系頁相同，查不到時建置會停下。
- `majors.tsv`：131 個學類的「在學什麼」和「先知道的事」，本站自己寫，不抄官方文字。
- `voices.json`：學長姐分享，分學類、校系、學校三層。每則用自己的話改寫、附原文連結，不寫發文者和老師的名字，不收 2020 年以前的文章。`see` 是 `[看板, 文章編號, 連結文字]`。
- `collego.csv`、`ioh.csv` 由 `tools/intro/fetch.py` 產生。Threads、PTT、Reddit 不允許程式讀取，不要寫爬蟲；看到好文章請手動加進 `voices.json`。

黏在頁首下方的有索引標籤、試算頁的分類列、清單頁的篩選列。新的黏頂元素不要和它們疊在一起。

## 面試題庫

主選單和校系頁連到 `/interviews/` 或單一題本。建置由 `tools/interviews.py` 讀取 [題庫資料](../data/interviews/README.md)，與校系目錄核對後產生靜態頁面。校系頁只放連結、類型與題數。試算、落點、校系介紹和門檻的資料都不必載入題庫。

- 校系頁優先顯示本組、同系共用、核對過的歷屆題本，皆無時才放自編模擬題。其他改名或整併前的歷屆題本收在可展開的清單，題本中也能返回已核對的校系。
- 目錄只嵌入搜尋需要的名稱和統計。可用新舊校系名尋找同一份題本。每頁 12 本。網址可分享學校、學群、題型、排序和頁碼，搜尋文字、捲動位置和練習進度沿用 `trail.js` 留在當次瀏覽紀錄。
- 題本用 `details` 按題型與年度分段，關閉 JavaScript 仍能讀。啟用時 `static/js/interviews.js` 用同一份題目產生練習卡。點選清單中的題目可直接跳到該題。樣式在 `static/css/interviews.css`。
- 不記錄答案、不讀取級分。面試題目不參與超篩統計，模擬題和跨校練習分開列出。
