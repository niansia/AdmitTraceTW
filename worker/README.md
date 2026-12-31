# 線上收件端

填寫頁的「送出」會把一筆超篩回報傳到這裡。通過檢查就直接公開在 `/live/` 和校系頁，不必先審核。有人檢舉的才排進待審，由站長或管理員決定保留或移除。不會改動 `data/reports/`，也不進劃卡試算。正式站已部署線上收件端，116 學年度超篩回報於 2027 年 3 月 30 日上午 9 點（臺灣時間）開放。建置時未設定公開網站金鑰的版本只提供離線下載。

```
填寫頁 /submit/ ──POST /api/submit──▶ Worker：來源、日期、頻率、大小、格式、代碼、官方最低級分、真人驗證
                                        └─▶ D1 ──GET /api/live──▶ 校系頁、/live/（最慢約一分鐘出現）
檢舉頁 /flag/   ──POST /api/flag────▶ D1 ──flags──▶ 你的電腦：keep 或 remove
```

| 檔案 | 用途 |
|---|---|
| `src/submit.js` | 收回報、即時清單、收檢舉。規則和 `tools/submission.py` 相同 |
| `src/board.js` | 留言板：留言、回覆、同感、檢舉、刪除自己的留言 |
| `src/admin.js` | 網頁後台：登入、註冊、權限檢查、回覆留言、處理檢舉、操作紀錄 |
| `src/passkey.js` | 驗證 passkey 的簽章 |
| `src/shared.js` | 共用的檢查：大小、格式、來源代號、次數上限、真人驗證、快照與快取 |
| `src/rules.js` | 116 年的代碼、比序、官方最低級分與開放時間，由 `tools/worker_rules.py` 產生 |
| `../migrations/` | D1 資料表 |
| `wrangler.toml` | 部署設定，不含金鑰 |
| `dev.mjs` | 本機模擬，不必安裝套件 |
| `../tools/online_submissions.py` | 看檢舉、保留或移除、匯出、依回報編號刪除 |
| `../tools/flag_review.py`、`.html` | 站長後台：核對被檢舉的回報，截圖和回報並排 |
| `../tools/board_desk.py`、`.html` | 站長後台：回覆留言、標示處理結果、隱藏留言 |
| `../tools/admin_desk.py`、`.html` | 管理員名單：邀請、確認裝置、調整權限、移除 |
| `../tools/minimums.py` | 放榜當天的官方最低級分：產生待填表、檢查內容 |

## 在本機試用

使用 Cloudflare 公開的測試金鑰，資料只寫進 `worker/.wrangler/`。`--open` 把時間當作已經開放，正式程式沒有這種開關。

```powershell
$env:SUBMIT_SITEKEY = "1x00000000000000000000AA"; python tools/build.py; Remove-Item Env:SUBMIT_SITEKEY
```

```powershell
node worker/dev.mjs --open --sample
```

`--sample` 先放幾筆假資料，其中三項有人檢舉。不要假資料就拿掉它。

打開它印出的網址，送出一筆假資料，再匯出：

```powershell
python tools/online_submissions.py --local worker/.wrangler/local.sqlite3 pull
```

要試網頁後台，網址用 `http://localhost:8791/admin/`。瀏覽器規定 passkey 只能用在網域名稱上，`127.0.0.1` 不行。邀請連結另開一個終端機產生：

```powershell
python tools/online_submissions.py --local worker/.wrangler/local.sqlite3 admins
```

試完重新執行 `python tools/build.py`，`dist/` 才會回到只能下載的版本。

## 上線步驟

金鑰只在 `wrangler` 或 Cloudflare 的畫面輸入，不要貼進對話、檔案或指令。步驟 2 到 7 都在 `worker/` 資料夾執行。

**1. 先把網域綁到 Pages。** `admittracetw.com` 已經綁好（2026-12-31 確認能打開，`www` 和 `pages.dev` 會轉到主站）。日後換網域也要先綁 Pages，Cloudflare 不允許把已有 Worker 路由的網域綁到 Pages。

**2. 安裝並登入 wrangler。** 需要 Node.js 22.19 以上。wrangler 4.177.0 連同執行環境約 200 MB，裝在 `worker/node_modules/`，不進 git。它會建議改用新工具 `cf`，這裡的步驟用不到。

```powershell
cd worker; npm ci
```

```powershell
npx wrangler login
```

**3. 建立 Turnstile。** 在 Cloudflare 後台的 Turnstile 新增 widget，網域填 `admittracetw.com`，模式選 Managed，不要開 pre-clearance。會得到兩把金鑰：網站金鑰（公開，步驟 8 用）和密鑰（保密，步驟 6 用）。

**4. 建立資料庫。**

```powershell
npx wrangler d1 create admittrace-submit
```

把印出的 `database_id` 填進 `wrangler.toml`，再建立資料表。

```powershell
npx wrangler d1 migrations apply admittrace-submit --remote
```

**5. 核對 `wrangler.toml`。** `ORIGIN` 和 `[[routes]]` 已填 `admittracetw.com`，只剩步驟 4 的 `database_id`。

**6. 輸入金鑰。** 第一個指令會請你貼上 Turnstile 密鑰，畫面不會顯示。第二個指令自動產生隨機的鹽，不會印出來。

```powershell
npx wrangler secret put TURNSTILE_SECRET
```

```powershell
node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('hex'))" | npx wrangler secret put RATE_SALT
```

**7. 部署並檢查。** `npm run deploy` 會先重新產生 `src/rules.js`。

```powershell
npm run deploy
```

```powershell
curl.exe -s -X POST -H "Origin: https://admittracetw.com" -H "Content-Type: application/json" https://admittracetw.com/api/submit
```

| 回應 | 意思 |
|---|---|
| `{"error":"closed"}` | 正常，還沒到開放時間 |
| `{"error":"origin"}` | `ORIGIN` 和網域不同 |
| `{"error":"unavailable"}` | 金鑰、資料庫或其他設定少了一項 |
| 網頁或其他內容 | 路由沒有接到 Worker，**不要進行下一步** |

**8. 打開「送出」。** 回到專案根目錄。建站時設定 Turnstile 的**網站金鑰**，再照平常的方式發布 Pages。填寫頁會出現「送出回報」，隱私說明也會換成線上收件的版本。

```powershell
$env:SITE_URL = "https://admittracetw.com"; $env:SUBMIT_SITEKEY = "<網站金鑰>"; python tools/build.py
```

正式站由 Cloudflare Pages 在 GitHub `main` 更新時自動建站，所以要把 `SUBMIT_SITEKEY` 填在 Pages 專案的 Settings → Variables and Secrets，再重新部署一次。

**9. 打開 Cloudflare 的防護。** 大量流量要在進到 Worker 之前擋掉，才不會花錢，也不會塞住資料庫。照下一節「防灌水與攻擊」的清單設定。

以下功能不要開：

- **Bot Fight Mode** 會在每一頁插入程式並設置 cookie，和隱私說明不符，也會被本站的安全政策擋下。
- **Web Analytics 自動插入**同樣會載入外部程式。代理網域預設是開的，關法見[上線檢查清單](../docs/go-live.md)。
- **Workers Logs** 會留下連線者的 IP，`wrangler.toml` 已經關閉。

開放前伺服器一律回覆 `closed`，所以正式環境要到 2027-03-30 09:00 才能真的送出第一筆。那天請先自己送一筆並確認能匯出。

**10. 放榜那個月建議用 Workers 付費方案（每月 5 美元起）。** 每打開一個校系頁會讀一次即時清單，停在 `/live/` 則每分鐘讀一次，都算一次請求。免費方案每天 10 萬次，熱門時段可能幾小時就用完。用完後網站其他內容照常，只是即時回報讀不到、也送不出去。

## 防灌水與攻擊

擋的地方有四層，越前面越省。以下額度與功能 2026-12-30 查自 Cloudflare 官方文件，畫面可能會改。

| 層 | 擋什麼 | 要不要設定 |
|---|---|---|
| Cloudflare DDoS 防護 | 大規模洪水攻擊。[所有方案都有，不限流量](https://developers.cloudflare.com/ddos-protection/about/) | 不用，自動 |
| WAF 規則 | 同一個 IP 狂打、來源不對的請求。[被擋下的不算 Worker 用量](https://developers.cloudflare.com/workers/observability/metrics-and-analytics/) | **要，見下方** |
| Worker | 真人驗證、每個網路與每個機房的次數、每天上限、快取 | 已寫好 |
| 花費上限 | 前面都沒擋住時，帳單不會失控 | **付費方案要設** |

網站本身是靜態檔案，[請求免費而且不限次數](https://developers.cloudflare.com/pages/functions/pricing/)。就算收件端整個停掉，查校系、試算、落點分析和下載回報檔都照常。

### 上線前設定一次

**頻率規則**（免費方案只有一條）。Security → Security rules → Rate limiting rules：

- 運算式 `starts_with(http.request.uri.path, "/api/")`，同一 IP 10 秒超過 300 次就 Block 10 秒。
- 免費方案[只能看路徑、只能用 10 秒](https://developers.cloudflare.com/waf/rate-limiting-rules/)，不能指定 POST。全校常共用同一個 IP，設太低會在放榜當天擋到學生，所以留到 300 次。2026-12-31 在正式站實測，第 301 次開始擋，靜態頁不受影響。

**自訂規則**（免費方案有五條），動作都選 Block：

1. 來源不對的，一律開啟：

   ```
   (starts_with(http.request.uri.path, "/api/") and not http.request.method in {"GET" "POST"}) or (http.request.method eq "POST" and not any(http.request.headers["origin"][*] eq "https://admittracetw.com"))
   ```

2. 只留臺灣的連線，**先建好但不要開**，被攻擊時再打開：

   ```
   starts_with(http.request.uri.path, "/api/") and ip.src.country ne "TW"
   ```

3. 暫停造訪計數，**先建好但不要開**。計數和收件端共用同一個帳號的每日額度，被灌的時候要能單獨關掉：

   ```
   http.request.uri.path eq "/api/visits"
   ```

三條在免費方案都能存檔。第一條 2026-12-31 在正式站實測有效；第二、三條只確認是關閉的，沒有打開試過。

**花費上限**（付費方案）。Billing → [Spend Management](https://developers.cloudflare.com/billing/manage/spend-management/) → Workers，填每月願意付的上限，例如 20 美元。

- 到了上限，這個帳號的 Worker 會全部停到下一個帳期，或到你調高為止。停的只有收回報和留言。
- 不是即時生效，可能超過一點。D1 的用量不算在內，另外開 Budget alerts 收信通知。
- 參考價：[每多一百萬次請求 0.3 美元](https://developers.cloudflare.com/workers/platform/pricing/)，每月含一千萬次。

**運算時間上限**（付費方案）。拿掉 `wrangler.toml` 裡 `[limits]` 兩行的註解再部署。

### 程式裡的上限

| 對象 | 上限 | 在哪裡改 |
|---|---|---|
| 同一個網路 | 每分鐘送出 20 次、讀取沒有快取的留言 120 次 | `wrangler.toml` 的 `RATE`、`WIDE_RATE` |
| 同一個網路，每天 | 回報 200 筆、檢舉回報 30 次、留言 30 則、檢舉留言 20 次 | `submit.js`、`board.js` 的 `PER_NETWORK` |
| 一個機房 | 不必驗證真人的讀取、寫入，每分鐘各 600 次 | `wrangler.toml` 的 `ALL_RATE` |
| 全站，每天 | 回報 5,000 筆、留言 1,000 則、同感 5,000 次 | `DAILY_LIMIT`、`BOARD_LIMIT`、`board.js` |
| 即時清單 | 10,000 項。超過時先留兩筆以上一致的 | `submit.js` 的 `ROWS_KEPT` |

- 每個網路先算自己的額度，沒超過才算進全站，一個人用不完大家的份。
- 不對的刪除金鑰、重複的同感只查不寫。亂編的登入憑證看標記就擋下，不查資料庫。
- 資料庫忙不過來時，讀取先給十分鐘內的舊內容。
- 密碼爆破在這裡沒有對象：後台沒有密碼，登入憑證、邀請碼和刪除金鑰都是 128 位元以上的隨機值。

### 被攻擊時

先看是哪一種。第一個指令列出這幾天的件數，Cloudflare 的 Security → Analytics 看得到流量從哪裡來。

```powershell
python tools/online_submissions.py status
```

| 看到什麼 | 怎麼做 |
|---|---|
| 清單讀不到或很慢，流量暴增 | 打開「只留臺灣」那條規則。國外的考生會暫時看不到即時回報 |
| 流量來自臺灣，或連靜態頁都很慢 | 打開 [Under Attack Mode](https://developers.cloudflare.com/fundamentals/reference/under-attack-mode/)。每個人進站會先等幾秒驗證，也會多一個必要的 cookie，結束後記得關 |
| 造訪次數突然暴增，或免費額度被 `/api/visits` 用掉 | 打開「暫停造訪計數」那條規則。頁尾的次數會消失，其他功能照常 |
| 留言板被洗版 | `BOARD_LIMIT` 改 `"0"` 後 `npm run deploy`，原有的留言照樣看得到，再到後台隱藏 |
| 假回報變多 | 在 Turnstile 把模式改嚴，用 `sweep` 移除低於最低級分的。真的停不下來才把 `DAILY_LIMIT` 改 `"0"` |
| 顯示「今天的收件數已滿」，但都是真的考生 | 調高 `DAILY_LIMIT` 後部署 |
| 後台出現不認得的動作 | `python tools/online_submissions.py admins` 移除那個人 |

每一種情況考生都還能下載回報檔寄給你，所以寧可先停收，不要硬撐。

擋不住的部分也要知道：攻擊者有很多真人和很多網路時，仍然可以慢慢送假回報。這時靠檢舉、官方最低級分和你的判斷，不是靠流量防護。

## 放榜當天

官方的「通過倍率篩選最低級分」會先公布。把它填進 `data/official/live/116.csv`，低於最低級分或根本湊不出來的回報就會自動擋掉。甄選會網站不能用程式抓，請自己開官方表格存成 PDF 或截圖，再交給 Claude 或 GPT 轉錄。以下都在專案根目錄執行。

**放榜前一天**產生待填表。校系和關卡順序都已帶好，只要填數字。

```powershell
python tools/minimums.py template
```

- `steps` 一格寫完各關，例如 `社=10;英=10;國=15`。
- `over` 填 `1`（官方表格有 `*`，有超篩）或 `0`（沒有超篩，這個系的回報一律不收）。
- 填一部分就能先用，沒填的系照常收件。同一代碼分成幾組時，一組一列，每組都填好才會開始檢查。

**填好一批就跑一次。** 第一個指令檢查內容，有錯會停下並指出第幾列。第二個讓新回報套用，第三個移除先前已經收到的。

```powershell
python tools/minimums.py check
```

```powershell
npm --prefix worker run deploy
```

```powershell
python tools/online_submissions.py sweep
```

官方數字轉錄錯了也沒關係，改完再跑一次同樣三步，先前誤移的會自動恢復。

## 處理檢舉

```powershell
python tools/online_submissions.py review
```

會在瀏覽器打開只有這台電腦看得到的核對頁。左邊是被檢舉的級分、檢舉原因、官方最低級分和同系其他回報，右邊是考生附的截圖。按 `K` 保留、`R` 移除，自動跳到下一項，`←` 可以回去改。有截圖的排在前面。

截圖也可能是修過的，只能當參考。和官方最低級分、同系其他回報一起看比較準。

不想開網頁時，也可以在終端機處理：

```powershell
python tools/online_submissions.py flags
```

```powershell
python tools/online_submissions.py remove <編號> <編號>
```

```powershell
python tools/online_submissions.py keep <編號>
```

- 第一個人檢舉就會標示「有人檢舉，待審」。三個不同網路都檢舉同一項，而且不少於它的筆數時，先隱藏並只寫「另有幾項暫時隱藏」。人數是 `src/submit.js` 的 `FLAGS_TO_HIDE`。
- 你決定之後就以你的為準。保留的不再受檢舉影響，移除的就算有人再填同一個級分也不會出現。兩者都能再改。
- 截圖選填，考生送出前可以塗黑個資。瀏覽器會重新編碼，檔案裡不留拍攝資訊。存在資料庫的檢舉紀錄裡，不會公開。你決定後就清空，沒處理的 14 天後清空（`tools/submission.py` 的 `IMAGE_DAYS`）。最多暫存 800 張，滿了照收檢舉但不留圖。
- 同一個網路一天內對同一系組只算一筆、對同一項只算一次檢舉。共用網路的同學會被算成一筆，所以筆數只會少算。

## 回覆留言板

```powershell
python tools/online_submissions.py board
```

會在瀏覽器打開只有這台電腦看得到的後台，和核對檢舉是同一個，上方可以切換。

- **待處理**：有你還沒看過的留言，或有檢舉等你決定。回覆、改處理結果或按「看過了，不用回」就會移走。原留言者再回一句，又會出現。
- **回覆**：以「站長」身分公開，按 `Ctrl+Enter` 送出後自動跳到下一則。貼上 `https://` 開頭的網址會變成連結，考生的留言不會。寫錯了按「收回這則回覆」。
- **處理結果**：處理中、已完成、已否決，會像蓋章一樣顯示在那則留言上。可以只改結果不寫字，也可以再改回「不標示」。
- **隱藏**：公開頁立刻看不到（快取最多 30 秒），14 天內可以恢復，之後自動刪除。隱藏主留言時，底下的回覆一起看不到。
- **檢舉**：露出個資要兩個不同網路、其他原因要三個，就先自動隱藏。按「沒問題，留下」之後不再受檢舉影響。

註冊過站長後，從這裡回覆也會顯示「暱稱-站長」。出門在外或朋友幫忙時，用下一節的網頁後台。

被洗版時看「被攻擊時」。平常要暫停留言，把 `wrangler.toml` 的 `BOARD_LIMIT` 改成 `"0"` 再部署，原有的留言照樣看得到。

## 管理員

你和朋友可以在手機或電腦上打開 `https://admittracetw.com/admin/`，回覆和隱藏留言。回覆會顯示成「暱稱-站長」或「暱稱-管理」。這一頁不出現在選單、sitemap 和搜尋結果，但安全不靠藏網址。

**邀請**只能從你的電腦做：

```powershell
python tools/online_submissions.py admins
```

1. 第一次先按「產生站長的註冊連結」，在你平常用的裝置打開，取暱稱，用指紋、臉部或 PIN 註冊。
2. 邀請朋友按「產生邀請連結」，傳給本人。連結 24 小時內有效，只能用一次。
3. 註冊完，對方的畫面會有一組確認碼。用電話或原本的聊天室問對方，**一模一樣才按確認**。沒確認前不能登入。

| 身分 | 可以做 |
|---|---|
| 管理 | 回覆、標示處理結果、隱藏與恢復留言、收回自己的回覆 |
| 管理，另外開放檢舉 | 再加上處理回報檢舉，看得到考生附的截圖 |
| 站長 | 以上全部，收回任何人的回覆、移除管理員、看操作紀錄 |

截圖可能有考生沒塗乾淨的個資，只開給你信得過、而且真的要幫忙核對的人。

**移除**在名單或網頁後台按「移除」，對方立刻被登出，先前的回覆會留著，只顯示「管理」。手機遺失時撤銷那台裝置，再用「加一台裝置」補一個。你自己最好註冊兩台。

### 怎麼保護

這個倉庫公開後，任何人都讀得到收件端的程式，所以下面每一項都假設對方已經看過程式。

- **沒有密碼。** 登入用 passkey，私鑰留在各人的裝置裡，伺服器只有公開金鑰。資料庫整份外流也登入不了。passkey 綁定網域，假網站騙不到。
- **網頁上生不出管理員。** 邀請、確認和提高權限只在你的電腦上，用你自己的 Cloudflare 登入。網頁後台沒有這些功能。
- **每個動作都重新檢查**身分和權限，畫面上看不到按鈕不算數。越權一律拒絕。
- **登入憑證**是 256 位元的隨機值加上防偽標記，放在程式讀不到的 `__Host-` cookie，資料庫只存雜湊。閒置 2 小時或滿 12 小時要重新登入。邀請碼也只存雜湊，放在網址的 `#` 後面，不會進伺服器紀錄。
- **每次登入的簽章只能用一次**，錄下來重送沒有用。
- **操作紀錄**由資料庫的觸發條件保護，不能改，一年內不能刪。寫明誰在何時做了什麼，不存 IP 和裝置型號。
- 同一來源每分鐘最多 20 次登入嘗試，登入後每個網路每分鐘 120 次。

剩下的風險在你的帳號：拿到你的 Cloudflare 或 GitHub 登入的人可以改掉整個網站。兩邊都要開兩步驟驗證，也不要把 Cloudflare 帳號借給朋友。

**換網域**之後 passkey 會全部失效，要重新註冊。所以等正式網域定了再邀請朋友。

## 日常操作

在專案根目錄執行。匯出不會刪除線上的資料，重複匯入也不會增加筆數。

```powershell
python tools/online_submissions.py pull
```

```powershell
python tools/review_submissions.py import data/review/submissions/inbox/<檔名>.jsonl
```

```powershell
python tools/review_submissions.py list
```

- **有人要求刪除**：`python tools/online_submissions.py forget <回報編號>`，線上、匯出檔與本機佇列一起刪。
- **保存期限**：線上資料滿 90 天自動刪除，即時清單也會跟著清空，請在那之前匯出並併入正式資料。天數是 `tools/submission.py` 的 `KEEP_DAYS`，隱私說明用同一個數字。
- **立刻停收**：`wrangler.toml` 的 `DAILY_LIMIT` 改成 `"0"` 後 `npm run deploy`。考生仍可下載。要連按鈕一起拿掉，就不設 `SUBMIT_SITEKEY` 重新建站。
- **官表與分則更新後**：先在 `worker/` 執行 `npm run deploy`，再發布網站。順序相反時，新頁面送出的項次會被舊規則拒收。
- **官方改期**：改 `tools/submission.py` 的 `OPENS`，一樣先部署收件端再發布網站。

## 收件規則

回報與檢舉依序檢查，任何一項不過就停下。回應只有代碼，不含內部錯誤。

1. 路徑、方法、`Origin`、`Content-Type`。設定不完整時一律不收。
2. 伺服器時間已到 `OPENS`。
3. 同一來源每分鐘 20 次。代號是 IP（IPv6 取前半段）加鹽雜湊，每小時更換，只交給頻率限制器。次數在 Cloudflare 各機房分開計算，是大略的上限。
4. 內容最多 2,048 位元組，邊讀邊數。
5. 重新輸出後必須和原文一字不差，所以重複鍵、多餘欄位和 `38.0` 這類寫法都不收。
6. 學年度、當年代碼、項次、科目與級分範圍。官表核對完成前只收「項次待核」。
   有官方最低級分的系組，還要湊得出這個級分，回覆 `minimum` 或 `none`（沒有超篩）。
7. Turnstile：成功、網域相符、用途是 `submit` 或 `flag`，兩者不能互用。不附上考生的 IP。
8. 寫入 D1。編號相同就不新增，內容不同則拒收。同一個網路每天最多 200 筆，全站最多 5,000 筆。

簡章索引沒有的代碼線上不收，填寫頁會請考生改用下載。

檢舉走同樣的檢查，對象必須是已經收到的回報，原因只有四種固定選項。截圖只收 JPEG，約 300 KB 以內。即時清單只有系組、科目、級分、筆數和有沒有人檢舉，內容有變動才重算，最快每 30 秒一次。

留言板走同樣的第 1、3、5 步，全年開放，不受 `OPENS` 限制：

- 一則最多 500 字、15 行，內容最多 4,096 位元組。看不見的控制字元和反轉文字方向的字元會先清掉。
- 不收網址、信箱、電話、身分證字號和 8 碼以上的數字，全形的也算。
- 留言和檢舉要通過 Turnstile（用途 `board`）。同感和刪除不會新增內容，不必驗證。
- 同一個網路一天最多 30 則，一串最多 300 則回覆，全站每天最多 `BOARD_LIMIT` 則。
- 刪除要用留言時產生的金鑰。金鑰只在考生的裝置上，資料庫只存雜湊。
- 整串 365 天沒有動靜就刪除（`tools/submission.py` 的 `BOARD_DAYS`）。

判斷重複用的代號是 IP 加日期、系組的單向雜湊，和回報分開存，隔天清晨刪除。同一個人填不同系組時代號不同，無法對照。

## 測試

```powershell
node tests/check_worker.mjs
```

```powershell
node tests/check_board.mjs
```

```powershell
node tests/check_admin.mjs
```

```powershell
node tests/check_flood.mjs
```

```powershell
python -m pytest -p no:cacheprovider -q tests/test_worker.py tests/test_live.py tests/test_board.py tests/test_admin.py
```

`tests/submission_cases.json` 是兩邊共用的案例。改 `tools/submission.py` 或 `src/submit.js` 的規則時，先在這裡加案例。測試用內建 SQLite 模仿 D1，不需要 wrangler。

2026-12-30 另外用 wrangler 4.177.0 在本機驗過一次：真正的 Workers 執行環境與本機 D1、頻率限制、排程刪除、匯出與刪除工具，以及 Pages 模擬器的標頭規則。即時清單與檢舉也在同樣的環境驗過，包含 1,500 人同時送出。管理員的註冊、兩種 passkey 簽章、權限、移除和操作紀錄的保護也驗過。還沒在 Cloudflare 的正式環境跑過，本機結果也不代表正式環境的容量。
