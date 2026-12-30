# 正式網域與 GitHub 公開檢查

網站、GitHub 倉庫、線上收件是三個獨立的開關。可先用私人倉庫建置靜態網站，確認公開範圍後再開放社群投稿。未完成收件驗收前，Pages 不設定 `SUBMIT_SITEKEY`，也不綁定收件端路由。

## 一、確認準備發布的內容

1. 在獨立的發布副本將 GitHub 遠端命名為 `github`，由維護者更新本機的 GitHub 遠端紀錄。只在獨立的發布歷史準備程式與公開資料。整理資料用的本機分支與 GitHub 分支同名時，請用完整提交識別碼辨認，勿直接合併歷史或強制推送。
2. 在可信任的發布副本完成候選提交後，執行下方檢查。第一行檢查工作區的公開檔案。第二行比對候選提交和本機的 `github/main`，核對發布歷史、歷來檔名和已提交內容。更新候選版本後要重跑，記下通過的完整 SHA。這是手動的本機檢查，不會攔截其他推送。

   ```sh
   python tools/check_public.py
   python tools/check_publish_ref.py HEAD
   ```

3. 只在乾淨的發布副本執行外部貢獻的建置或測試。原始回報、備份、工作簿、待審資料、管理員邀請及部署憑證都留在副本外。格式檢查無法判定文字是否足以識別個人，需另看留言、圖檔、提交作者、提交訊息、舊版附件和下載內容。
4. 公開前核對所有遠端分支、標籤、Release、Issue、PR、Actions 紀錄和附件。[切換可見性](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)也會公開既有 Actions 歷史。若有疑慮，先維持私人並停止發布。

## 二、把網域接到靜態網站

- [ ] 註冊商、復原信箱、[GitHub](https://docs.github.com/en/authentication/securing-your-account-with-two-factor-authentication-2fa/configuring-two-factor-authentication) 與 [Cloudflare](https://developers.cloudflare.com/fundamentals/account/account-security/2fa/) 開啟雙重驗證，分開保管復原碼。啟用網域移轉鎖並確認到期提醒。確認 DNS 代管後再依[註冊商與 DNS 供應商流程](https://developers.cloudflare.com/dns/dnssec/)核對 DNSSEC。
- [ ] Pages 只建置核准的發布版本，指令為 `python tools/build.py`，發布目錄為 `dist`。正式站設定 `SITE_URL=https://admittracetw.com`。來源目錄、資料夾和維護工具皆不應作為發布目錄。
- [ ] [預覽分支](https://developers.cloudflare.com/pages/configuration/branch-build-controls/)先設為 None。額外的預覽如有需要，單獨使用測試資料、隔離的環境與 [Access](https://developers.cloudflare.com/pages/configuration/preview-deployments/)，也要檢查已建立的舊預覽。勿將正式資料庫或部署金鑰交給外部 PR。
- [ ] 在 Pages [綁定正式網域](https://developers.cloudflare.com/pages/configuration/custom-domains/)後，確認憑證有效、HTTP 正確導向主站的 HTTPS，且其他子網域可支援預期的 [HTTPS 設定](https://developers.cloudflare.com/ssl/edge-certificates/additional-options/always-use-https/)。核對主站、別名與預設 pages.dev 的公開範圍。
- [ ] 用瀏覽器查看正式站首頁、校系頁、落點頁、填寫頁、下載檔及 404 的實際回應，確認 [Pages 標頭](https://developers.cloudflare.com/pages/configuration/headers/)有套用。核對 CSP、HSTS、防嵌入、內容類型與來源政策。使用合成級分操作，確認級分不在網址、分享連結和網路請求內。檢查 `/.well-known/security.txt` 的聯絡地址、期限與網址。
- [ ] 在 [Google Search Console](https://search.google.com/search-console/) 新增 `admittracetw.com` 網域資源，驗證成功後保留 DNS 驗證紀錄。提交 [sitemap.xml](https://admittracetw.com/sitemap.xml) 並確認 Google 能讀取。使用網址審查檢查首頁、校系頁和落點分析頁是否可供索引。
- [ ] 防止別人冒用 `@admittracetw.com` 寄信。這個網域不寄信也不收信，在 DNS 加四筆紀錄：`TXT @ "v=spf1 -all"`、`TXT _dmarc "v=DMARC1; p=reject; adkim=s; aspf=s"`、`TXT *._domainkey "v=DKIM1; p="`、`MX @ 0 .`。日後要用這個網域收發信時，要先改掉這四筆。
- [ ] Pages 的 Settings → Runtime 確認是 [Fail open](https://developers.cloudflare.com/pages/functions/routing/)。免費額度用完時，靜態頁才會照常。
- [ ] 建好 [worker/README.md](../worker/README.md)「上線前設定一次」的頻率規則與自訂規則。造訪計數 `/api/visits` 已經上線，這些規則現在就用得到。
- CAA 不必設。[Cloudflare 只建議](https://developers.cloudflare.com/ssl/edge-certificates/caa-records/)自備憑證等情況使用，設錯反而會讓憑證換不了。
- [x] 關掉 Cloudflare 自動插入的流量分析。2026-12-31 複查時已不再插入。若日後又出現，到 Web Analytics 找到 `admittracetw.com`，按 Manage site，把自動設定改成 [Disable](https://developers.cloudflare.com/web-analytics/get-started/)。插入的 `static.cloudflareinsights.com` 程式雖然會被 CSP 擋下，仍和「沒有流量分析程式」的隱私說明不符，也會在主控台留下錯誤。
- [ ] 準備上一個通過檢查的靜態版本，記錄可回復的部署編號。驗收不通過就暫緩切換。

## 三、開放 GitHub 社群投稿

- [ ] 在[倉庫設定](https://github.com/niansia/AdmitTraceTW/settings)核對寫入者、GitHub Apps、Webhook 與部署權限。一般使用者經由公開倉庫提交 Issue、從 fork 提 PR 或按 Star，無須給寫入權限。
- [ ] 確認 [SECURITY.md](../SECURITY.md) 和 Issue 表單上的私下聯絡入口已出現在預設分支。公開後開啟[私密資安回報](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)並核對[金鑰掃描與推送保護](https://docs.github.com/en/code-security/getting-started/github-security-features)。若有人誤貼，先限制曝光，涉及憑證時撤銷及更換，不在留言中轉貼。
- [ ] 在 [Actions 設定](https://github.com/niansia/AdmitTraceTW/settings/actions)維持預設唯讀、禁止代核准 PR、只允許核定的 Actions 並要求固定完整 SHA。公開後將所有外部貢獻者設成需核准才執行。先看程式差異再核准工作流程。只用 GitHub 提供的臨時執行環境。詳見 [GitHub Actions 權限](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository)。
- [ ] 在[分支設定](https://github.com/niansia/AdmitTraceTW/settings/branches)為 `main` 要求 PR 與最新 `Build and test` 通過，禁止強制推送與刪除，核對管理員是否能略過。公開後儘快完成設定，再接受外部變更。若僅一位維護者，先確認本人開的 PR 有可行的獨立核准流程。詳見[保護分支](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)。
- [ ] 核對 [Codex 自動審查](https://developers.openai.com/codex/integrations/github/)是否在此倉庫啟用。AI 只給建議。維持自動合併關閉，由 @niansia 本人按[貢獻說明](../CONTRIBUTING.md)確認最新提交、CI 與 LGTM，手動合併。留言與 CODEOWNERS 不能單獨強制執行這個流程。

## 四、日後啟用收件時另驗

- [ ] 上線前確認立即公開、待審及撤回規則與頁面說明一致，明確區分使用者回報與正式門檻。先使用合成資料驗證，不能用考生資料測試。
- [ ] 比對 Pages 的網域與 Worker 的正式來源，正式環境不使用[測試金鑰](https://developers.cloudflare.com/turnstile/troubleshooting/testing/)。網站只放公開網站金鑰，密鑰僅供 Worker [伺服器端驗證](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/)。在測試環境核對拒收、重送、本人刪除及停收流程。
- [ ] 確認正式及測試資料庫分開、備份還原、截圖可見範圍、保存期限、刪除排程、管理員權限、撤銷裝置與異常處理。Worker 與靜態頁分別驗收，不假定 Pages 的標頭會自動套用到 API。
