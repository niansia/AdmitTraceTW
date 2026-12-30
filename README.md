# AdmitTraceTW

查詢大學申請入學第一階段篩選。網站收錄 111 至 115 學年度的甄選會倍率門檻，另列學生提供的超額篩選級分。可依校系、歷年代碼與學群搜尋，並在瀏覽器劃卡試算。

## 本機預覽

從專案根目錄執行，建置只需要 Python 3.10 以上版本。建置會重建 `dist/`，請把自己的檔案放在其他位置。

```powershell
python tools/build.py
python -m http.server 8787 --bind 127.0.0.1 --directory dist
```

開啟 [首頁](http://127.0.0.1:8787/)、[劃卡試算](http://127.0.0.1:8787/check/)、[落點分析](http://127.0.0.1:8787/placement/)、[校系介紹](http://127.0.0.1:8787/intro/)、[學長姐的話](http://127.0.0.1:8787/advice/) 或 [資料說明](http://127.0.0.1:8787/data/)。下載檔在 `dist/static/download/thresholds.csv`。部署範圍限 `dist/`。

[填寫超篩回報](http://127.0.0.1:8787/submit/) 提供結果截圖、欄位核對與本機下載，111～115 學年度已截止，116 學年度於臺灣時間 2027 年 3 月 30 日上午 9 點起開放產生待審檔。網站不會自動上傳。管理者可依[離線複核流程](data/README.md#離線回報與上線前複核)匯入待審檔。設定 `SITE_URL` 後，建置會檢查歷年公開核對檔是否齊備。

## 資料更新

- 在[超篩回報](http://127.0.0.1:8787/over/)依學年和可信度查詢。單筆和兩筆須通過同年倍率、檢定、分則比序和矛盾檢查，僅供參考。試算僅使用已核對比序且至少三筆一致的超篩回報。
- [各年採計與比序範例](http://127.0.0.1:8787/d/004192/?year=115#criteria)並列倍率最低級分、同分超篩順序與學生回報。[新設與首招系組](http://127.0.0.1:8787/data/#new-programs)列出能核對官方公告的系組。首次收錄與新設分開標註。

- 靜態網站使用 `data/official/<年>.csv` 和 `data/reports/published/<年>.json`。已有五年彙整，建站不需取得學生原始表。只有沒有任何年度彙整的舊專案才會使用 `data/clean/` 或示範模式。
- [資料流程與複核方法](data/README.md) 說明來源欄位、重跑比對的指令和公開條件。[歷年原表轉錄](data/official/caac/README.md) 記錄收錄範圍及重建方法。
- `tools/audit.py` 負責逐筆比對與同組交叉檢查。`tools/catalog.py` 再驗證公開項目、組合跨年校系。`tools/build.py` 與 `tools/pages.py` 產生網站。`site/static/` 存放樣式、圖像與瀏覽器程式，可重用元件見[前端說明](site/README.md)。
- 學群按系名關鍵字分類，供導覽參考。年度差異、校系改名或分組可能造成同系拆頁。請以當年校名、系名和分則確認。
- [聯絡與勘誤](http://127.0.0.1:8787/report/) 可寄信至 [niansia930202@gmail.com](mailto:niansia930202@gmail.com)。參與開發請先讀[貢獻說明](CONTRIBUTING.md)，目前僅授權成員能提出 Issue 與 PR。若這個專案對你有幫助，歡迎在 [GitHub](https://github.com/niansia/AdmitTraceTW) 按一顆 ★ Star。

## 測試

先依工作環境規範設定本次專用的暫存目錄及快取。Python 測試需要 pytest，原圖檢查使用 Pillow 與 NumPy，前端測試使用 Node.js。

```powershell
python -m pytest -p no:cacheprovider -q tests
node tests/check_frontend.mjs
node tests/check_submit.mjs
```

`tests/test_site.py` 會建一份完整網站，再用瀏覽器走過主要操作流程，需要 Playwright 與 Chromium。沒有安裝時只跑靜態檢查。

網站使用淡粉色答案卡、信封圖示與深色模式。比對結果同時以文字和圖示顯示。級分只儲存在使用者的瀏覽器。
