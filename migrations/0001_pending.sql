-- 線上收件的待審區。這裡的資料一律未經審核，網站與公開門檻都不會讀取。
-- 只存回報內容、隨機編號和收件日期。不存 IP、姓名、本人成績或自由文字，日期不記到時分。
-- Worker 已逐項驗證，CHECK 是最後一道防線：程式寫錯時寧可寫不進去。

CREATE TABLE pending_submissions (
  id INTEGER PRIMARY KEY,
  receipt TEXT NOT NULL UNIQUE CHECK (length(receipt) = 32 AND receipt NOT GLOB '*[^0-9a-f]*'),
  year INTEGER NOT NULL CHECK (year BETWEEN 116 AND 199),
  dept TEXT NOT NULL CHECK (dept GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]*' AND length(dept) <= 40),
  step INTEGER NOT NULL CHECK (step BETWEEN 0 AND 20),
  subjects TEXT NOT NULL CHECK (length(subjects) BETWEEN 1 AND 13),
  value INTEGER NOT NULL CHECK (value BETWEEN 0 AND 90),
  received_on TEXT NOT NULL CHECK (received_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')
) STRICT;

-- 每日收件數，超過上限就暫停收件。
CREATE TABLE daily_count (
  day TEXT PRIMARY KEY,
  n INTEGER NOT NULL
) STRICT;
