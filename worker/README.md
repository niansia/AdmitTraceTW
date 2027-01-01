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
| `src/team.js` | 站長發邀請、啟用碼、新增站長裝置及管理員密碼 |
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

要試網頁後台，網址用 `http://localhost:8791/admin/`。這裡的 passkey 要用 `localhost`，不能用 `127.0.0.1`。第一次試用時，另開一個終端機建立本機站長，按下方「管理員」的步驟註冊。之後可以直接從網頁邀請管理員。

```powershell
python tools/online_submissions.py --local worker/.wrangler/local.sqlite3 admins
```

試完重新執行 `python tools/build.py`，`dist/` 才會回到只能下載的版本。

## 上線步驟

### 既有站台更新管理員功能

這次更新沿用現有資料庫、站長帳號和已確認的裝置。**先更新 D1，再部署 Worker，最後發布 Pages。** 下方從零建站的步驟不用重做，也不要重新產生 `RATE_SALT`。

1. 在 `worker/` 登入 Wrangler，核對 `wrangler.toml` 的資料庫是原本的 `admittrace-submit`，並確認 `database_id`。執行 `npx wrangler d1 migrations list admittrace-submit --remote`。已套用前四版的站台，這次應只會列出 [`0005_team.sql`](../migrations/0005_team.sql)。
2. 執行 `npx wrangler d1 migrations apply admittrace-submit --remote`。確認成功後，執行 `npm run deploy` 更新 Worker。任何一步失敗都先停下來，保留舊版頁面。
3. 確認原來的站長裝置仍能登入、看留言，再讓 Pages 發布新版網頁。正式站的 `main` 更新就會觸發發布，所以前兩步要在合併前完成。
4. 用既有站長裝置打開「管理員」。看到「邀請管理員」和新增自己裝置的選項後，才開始使用下方的新邀請流程。

### 第一次建站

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
| 留言，每分鐘 | 全站 10 則、同一個網路 5 則。站長和管理員的回覆不算 | `board.js` 的 `PER_MINUTE`、`NETWORK_PER_MINUTE` |
| 同一個網路，每天 | 回報 200 筆、檢舉回報 30 次、留言 30 則、檢舉留言 20 次 | `submit.js`、`board.js` 的 `PER_NETWORK` |
| 一個機房 | 不必驗證真人的讀取、寫入，每分鐘各 600 次 | `wrangler.toml` 的 `ALL_RATE` |
| 全站，每天 | 回報 5,000 筆、留言 1,000 則、同感 5,000 次 | `DAILY_LIMIT`、`BOARD_LIMIT`、`board.js` |
| 即時清單 | 10,000 項。超過時先留兩筆以上一致的 | `submit.js` 的 `ROWS_KEPT` |

- 每個網路先算自己的額度，沒超過才算進全站，一個人用不完大家的份。
- 不對的刪除金鑰、重複的同感只查不寫。亂編的登入憑證看標記就擋下，不查資料庫。
- 資料庫忙不過來時，讀取先給十分鐘內的舊內容。
- 同一管理員帳號密碼連錯 5 次，暫停密碼登入 15 分鐘。站長只用通行金鑰（passkey）登入，不受這個限制。邀請連結的啟用碼輸錯 5 次，該連結就失效。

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

**放榜前一天**產生待填表。填寫頁、檢舉清單與待填表都使用 `changes_116.json` 的 2,240 組校系。填寫頁顯示的簡章比序只供對照，實際門檻仍須核對當年官表和個人結果備註。

```powershell
python tools/minimums.py template
```

- `steps` 預填可確認的學測關卡，一格寫完各關，例如 `社=10;英=10;國=15`。含 APCS、術科或只看檢定時會留空，請對照當年官表，不能從簡章比序推算最低級分。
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

已註冊的站長或管理員可以直接開[網頁後台的留言板](https://admittracetw.com/admin/#board)，登入後點「待處理」，選一則留言回覆。找不到舊留言時切到「全部」。手機和電腦都能用，不用先開本機工具。

站長想使用本機工具時，在專案根目錄執行以下指令。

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

日常使用請把[網頁後台](https://admittracetw.com/admin/)加入書籤。**已確認的手機和電腦可以直接登入，不用重新註冊。** 站長按「用通行金鑰登入」，照常用指紋、臉部或 PIN 解鎖。管理員原有的通行金鑰也能繼續用。

### 站長邀請朋友

1. 登入後開[管理員](https://admittracetw.com/admin/#team)。預設只開放留言管理。要讓對方處理回報檢舉才勾選額外權限，對方將能看到考生附的截圖。
2. 按「產生連結和啟用碼」，再用站長的通行金鑰確認一次。**邀請連結**和 **8 位啟用碼**預設會遮住，可直接分開複製。一次只能顯示其中一項，按「完成」後就無法再查看。
3. 把連結私訊給本人，另用電話告訴對方啟用碼。不要把兩者貼在同一個聊天室或截圖。對方完成設定後就能登入，不必再比對確認碼。

連結 24 小時內有效，只能用一次。傳錯人、遺失或不小心截圖分享時，先到「管理員」將那一筆未用的邀請作廢，再重新發送。如果已經有人使用，先核對名單與操作紀錄，移除不認識的管理員。

### 收到邀請的人

1. 確認網址是 `https://admittracetw.com/admin/`，開啟連結，填入站長另外給的 8 位啟用碼。
2. 新加入的人自選暱稱，回覆時考生會看到「暱稱-管理」。已經有帳號的人沿用原暱稱。設定一組 15 至 128 字的專用密碼，只有自己需要知道。
3. 在自己的裝置上可勾選「在這個瀏覽器記住暱稱」，再按「設定密碼並登入」。下次用同一個瀏覽器只需輸入密碼。換裝置或清除網站資料後，輸入原本的暱稱和密碼即可。共用電腦請不要勾選，用完記得登出。

**忘記密碼或原本只用通行金鑰**時，請找站長。站長先核對本人，再從「管理員」名單選擇該帳號的設定或重設密碼功能，用站長通行金鑰確認，分開傳送新連結和啟用碼。重發後僅最新的重設連結有效。對方設定完成時，舊密碼才會失效，用舊密碼登入的裝置會登出。原來的通行金鑰仍能用。

### 站長加一台自己的裝置

在已登入的裝置打開「管理員」，按「加我的裝置」，再用站長通行金鑰確認。在新裝置上開啟連結，輸入啟用碼，依提示建立通行金鑰，再按登入。原來的裝置不受影響。**這組連結和啟用碼能新增站長裝置，只能自己用。**

### 第一次建立站長、處理舊邀請或撤銷裝置

這些操作保留在站長的本機工具。使用自己的 Cloudflare 帳號登入 Wrangler 後，在專案根目錄執行以下指令。

```powershell
python tools/online_submissions.py admins
```

- **還沒有站長**時，按「產生站長的註冊連結」，自己開啟連結，取暱稱，用指紋、臉部或 PIN 註冊。
- **顯示「這台裝置還在等站長確認」**時，回到本機工具按「對方註冊好了，重新讀取」。比對註冊畫面和本機工具的確認碼，完全相同才按「確認碼相同，確認」，然後回註冊畫面登入。這一步只用於本機工具產生的舊式通行金鑰邀請。
- **遺失裝置**時，在名單找到那台裝置，按「撤銷」。若還有其他站長裝置可登入，用「加我的裝置」補一台。否則從本機工具的站長名單按「加一台裝置」，依上一步核對確認碼。

### 權限與移除

| 身分 | 可以做 |
|---|---|
| 管理 | 回覆、標示處理結果、隱藏與恢復留言、收回自己的回覆 |
| 管理，另外開放檢舉 | 再加上處理回報檢舉，看得到考生附的截圖 |
| 站長 | 以上全部，邀請或移除管理員、發出重設密碼連結、收回任何人的回覆、看操作紀錄 |

截圖可能有考生沒塗乾淨的個資，只開給你信得過、而且真的要幫忙核對的人。

**停止授權**時，在本機工具或網頁後台按該管理員的「移除」。對方會立刻被登出，先前的回覆會留著，只顯示「管理」。如果只想取消檢舉權限，請在本機工具按「收回檢舉權限」。

### 怎麼保護

這個倉庫公開後，任何人都讀得到收件端的程式，所以下面每一項都假設對方已經看過程式。

- **站長只用通行金鑰。** 伺服器保存公開金鑰。網頁發出邀請、新增站長裝置或重設管理員密碼，都要再次驗證站長的通行金鑰。一般管理員不能邀請別人。
- **管理員密碼。** 每次設定都會產生新的隨機鹽。瀏覽器用 PBKDF2-HMAC-SHA256 執行 600,000 次，透過 HTTPS 傳送 32 位元組的衍生值。Worker 以 `RATE_SALT` 和密碼專用的用途標記計算 HMAC，再將驗證值存入 D1。衍生值也能用來登入，請像保護密碼一樣保護它，不要分享登入請求或記錄內容。
- **更換 `RATE_SALT`** 會使既有密碼驗證值失效。站長須用通行金鑰重新登入，為使用密碼的管理員逐一發出重設連結。
- **每個動作都重新檢查**身分和權限，畫面上看不到按鈕不算數。越權一律拒絕。
- **登入憑證**是 256 位元的隨機值加上防偽標記，放在程式讀不到的 `__Host-` cookie，資料庫只存雜湊。閒置 2 小時或滿 12 小時要重新登入。邀請碼也只存雜湊，放在網址的 `#` 後面，不會進伺服器紀錄。
- **通行金鑰的簽章只能用一次**，每次登入都要重新簽名。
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
- 任何一分鐘內全站最多 10 則、同一個網路最多 5 則。換很多 IP 一起洗版也一樣擋。計次記在 `board_usage`，用另一個代號。下一則留言送來時會刪掉一分多鐘前的，其餘隔天清晨刪除。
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
