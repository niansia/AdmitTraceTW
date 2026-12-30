# 111 至 114 學年度最低篩選標準

原始資料來自大學甄選入學委員會「各校系篩選標準一覽表」，可查閱[111 學年度](https://www.cac.edu.tw/cacportal/apply_his_report/111/111_sieve_standard/collegeList.htm)、[112 學年度](https://www.cac.edu.tw/cacportal/apply_his_report/112/112_sieve_standard/collegeList.htm)、[113 學年度](https://www.cac.edu.tw/cacportal/apply_his_report/113/113_sieve_standard/collegeList.htm)、[114 學年度](https://www.cac.edu.tw/CacLink/apply114/114appLy_3Hd_SieVe_QueRy_9dS4cqa1g_Kp3z/html_sieve_114_Ja9z51F/Standard/collegeList.htm)。115 年沿用專案既有流程。

| 學年度 | 取用校數 | 納入校系列數 |
|---|---:|---:|
| 111 | 51 | 1,781 |
| 112 | 45 | 1,644 |
| 113 | 52 | 1,845 |
| 114 | 49 | 1,734 |

範圍以回報涉及的學校為主。197 份校表共辨識 8,289 列，採用一般 6,775 列、APCS 209 列、術科 20 列，合計 7,004 列。術科依回報選取，另有 1,285 列術科與主修樂器等分組沒有納入。若某組合未收錄，不可推定沒有超篩或門檻為零。

## 讀法

- `sources.csv` 記錄各校原圖網址、原始檔 SHA-256、辨識和納入列數。各學年度 CSV 的 `source` 與 `row` 可定位原圖與該列上緣的像素座標。術科列另列於 `art_rows`。
- `check` 是檢定，`mult` 是倍率，`steps` 是各次倍率篩選公布的最低級分或分數。`steps_raw` 是以簡寫重組的顯示文字。同級分超額篩選欄有星號才記為 `over=1`。星號沒有提供超篩的實際分數。
- 以格線切欄、筆畫比對及 OCR 轉錄，將校系名稱中的「台」統一為「臺」。再按倍率及科目組合核對分數範圍，針對辨識疑義比對原圖。`ok` 為程式檢查通過，仍可能有轉錄誤差。保留使用者驗證欄空白。
- `cells.csv` 是本批資料的格子對照表，以欄位類別及裁去留白後的筆畫雜湊辨識。檢定及倍率分別以整組格子比對。判讀結果可以重用，離線重建用於檢查輸出與既有判讀是否一致，無法獨立排除初次判讀錯誤。

## 離線重建

需要 Python、NumPy 和 Pillow。原圖依 `sources.csv` 的檔名放在 `data/official_raw/<學年度>/`，由 Git 忽略。工具不會上網下載。以下指令從專案根目錄執行。

```powershell
python tools/caac_archive.py
python tools/caac_archive.py --out "$env:TEMP/caac-rebuilt"
```

第一行比對四年的全部 CSV 欄位，第二行把重建結果另存到指定資料夾。原圖雜湊不合、格子無判讀紀錄、超篩符號不明、列數不符時會停止。新增來源或修正誤讀時應先逐格檢視原圖，更新格子對照表並檢查重建差異，尤其注意相同筆畫可能出現於不同學年。
