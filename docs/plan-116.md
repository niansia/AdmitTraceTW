# 116 學年度六志願與二階分則

入口在 `/placement/#plan`。校系頁和落點共用口袋名單的頁面識別碼。規劃順序另外存在裝置的 `at.plan.116`，最多六個。只有分則、尚無一階預測的校系使用 `116-stage-六碼`，留在六志願裡。清空口袋可在當頁復原，分則限定的項目要在六志願裡移除。

## 資料怎麼核對

- [南科實中](https://k12.nnkieh.tn.edu.tw/modules/tadnews/index.php?nsn=1383) 公布的「116_申請入學校系資料.xlsx」與[御藍教育](https://www.royalblue-education.com/second-stage)的 64 校清單，逐筆對照 2,240 個招生代碼、校名、系組、甄試日期集合、一般生二階費用與審查資料截止日。兩份彙整都取自簡章，可能同源。336 組未列甄試日，仍可能另行通知。19 組明載免收甄試費。
- 另對照 [University TW](https://university-tw.ldkrsi.men/caac/) 的 2,008 個當年設定系組，1,741 組有列日期。網站未列費用，不作為費用佐證。
- 19 校共 640 個系組另有校方資料。日期 640 組、費用 547 組、繳件截止 465 組、榜示日 413 組。每筆的 `verified` 列明校方能直接比對的欄位。其餘榜示日只有一份資料，保留空白。靜宜 018402 校方公告缺「學程」兩字，僅採兩份全國表。
- [三重高中公布的 116 年簡章與附件](https://www3.schs.ntpc.edu.tw/p/405-1000-14678,c861.php) 提供各校限填數、120 群互斥選項、3 組資格限制及音樂主修項目。提醒不能涵蓋所有報考資格。甄試日期區間以逐日集合比對，分列日期不補中間空檔。匯出的全天行事曆不推測個人應試時段。
- 名稱以全半形、台臺、分隔符及「覧／覽」正規化。[政大](https://www.cs.nccu.edu.tw/web/about/about.jsp?lang=tw)及[北市大](https://cs.utaipei.edu.tw/p/405-1081-134714%2Cc5012.php?Lang=zh-tw)的資科系更名資工系，僅對應同校 APCS 組。男女或主修分列共用今年一個招生代碼時，六志願只可擇一。嚴禁利用舊頁碼直接查今年分則。
- 2,114 筆一階預估中 2,104 筆可對應 2,095 個當年代碼。其餘 10 筆保留舊設定與待核對標示，無法自動計入日期或金額。另有 145 個當年代碼只有二階分則，從「全部分則」搜尋加入。

## 建置和維護

建置只讀 `data/placement/second_stage_116.json`。以 `python tools/build.py` 生成 `dist/static/data/second-stage.json`，只有打開六志願或展開落點明細才讀取。靜態站不需額外套件。跨年換版時需更換資料、檢查逐筆對照與年份限制，同時更新口袋移除事件的年度及分則專用前綴。

本機核對檔留在不進版控的 `data/review/plan-116/`。八份 JSON 分別為 nk、royal、uni、official、bulletin、limits、exclusive、special。可用 `python tools/plan_import.py data/review/plan-116` 離線重建，任一欄衝突先查分則。取得新年度 Excel、限制表及校系頁時參閱 `tools/plan_university.py`。校方公告的 PDF 頁碼與出處可由各筆 refs 查回 sources。請勿自動存取甄選會。

執行 `python -m pytest -p no:cacheprovider -q tests/test_plan_ui.py tests/test_plan_data.py` 與 `node tests/check_frontend.mjs` 核對資料、手機桌機、跨分頁、級分同步、撞期及匯出。
