# 參與 AdmitTraceTW

只有 @niansia 有 `niansia/AdmitTraceTW` 的寫入權限。其他人可以在 GitHub 提交 Issue，或從自己的 fork 提出 Pull Request。以下說明投稿方式與審查流程。

## 回報問題

先搜尋相近的 Issue 和 PR。操作異常請選「網站問題」，附站內路徑、重現步驟、實際及預期結果。資料勘誤請選「公開資料勘誤」，列出學年度、六碼校系代碼、完整系組、分列及同年公開來源。想改進某段操作流程可選「功能建議」。

不要將成績單、甄選結果截圖、原始問卷、回報檔、私人試算表或任何可識別個人的內容放進 Issue、PR、提交紀錄及測試輸出。請用合成資料重現。學生超篩回報的審查方式見[資料說明](data/README.md)。

發現可以被利用的漏洞，或看到外洩的個資與金鑰，請照 [SECURITY.md](SECURITY.md) 私下回報，不要開公開的 Issue。

## 準備 PR

從最新的 `main` 開分支，集中處理一項問題，附上能驗證修正的測試。遵循現有程式與繁體中文用語。資料變更請區分甄選會公布的倍率最低級分、校系分則的超篩順序和學生回報的分界。先檢查同名異組與跨年換碼，再核對網站、下載表與試算是否一致。

網站使用版控內的公開彙整，無須取得原始表單、下載甄選會資料或重新訓練模型。請在獨立工作目錄，依本機規範設定專用暫存及快取。建置會重建該工作目錄的 `dist/`。

### 測試

建站需要 Python 3.10 以上。CI 使用 Python 3.12、Node.js 22，安裝 pytest、NumPy、Pillow、Playwright 和對應 Chromium。套件版本見 [CI 設定](.github/workflows/ci.yml)。前端測試使用 Node.js 內建模組。

```sh
python -m pip install pytest numpy Pillow playwright
python -m playwright install chromium
python tools/build.py
python -m pytest -p no:cacheprovider -q -rs tests
node tests/check_frontend.mjs
node tests/check_worker.mjs
node tests/check_board.mjs
node tests/check_admin.mjs
node tests/check_flood.mjs
node tests/check_visits.mjs
python tools/check_public.py
```

`check_frontend.mjs` 也會執行回報表單與收件端測試。若只驗證該表單，可執行 `node tests/check_submit.mjs`。沒有原圖時，原圖比對測試會跳過。缺少 Playwright 或 Chromium 時，瀏覽器操作測試也會跳過。請在 PR 描述中列出實測範圍、跳過的檢查與原因。

### 審查與合併

1. PR 更新時，CI 以唯讀權限執行建置、pytest 與 Node.js 測試。此流程不部署、不上傳測試產物，也不需要學生原始回報。CI 通過只表示該次檢查成功。
2. `.github/CODEOWNERS` 將所有路徑指定給 @niansia。AI 只能提供建議，不能代表擁有者核准。維持自動合併關閉，由 @niansia 本人決定並手動合併。
3. 合併前，@niansia 本人比對 PR 最新提交的完整 SHA、實際差異及對應 CI 結果，留下 `LGTM <完整的 PR head SHA>`。CI 執行標題顯示 PR 編號和該次的 head SHA，請勿誤用暫時合併的提交識別碼。若有新推送、重整或強制推送，先前的確認失效，須重新審查。
4. `main` 有強制規則：PR 要通過最新版本的 `Build and test`、由 @niansia 核准、解決所有審查留言後才能合併，核准後再推新提交就要重新核准。任何人都不能強制推送或刪除 `main`。@niansia 無法核准自己開的 PR，可以略過這條規則自行合併或發布。
5. 外部貢獻者的 PR 要等 @niansia 按下核准，CI 才會執行。
6. 另有四種自動檢查：機密掃描會直接擋下誤傳的金鑰。CodeQL 找程式漏洞、`Check new dependencies` 找有漏洞的套件、Dependabot 每月開 PR 更新套件，這三種只給意見。
