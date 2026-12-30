-- 即時回報與檢舉。公開的只有系組、科目、級分、筆數和有沒有人檢舉，回報編號不會公開。

-- 同一個網路同一天對同一系組只算一筆，其餘照收但不計入筆數。
ALTER TABLE pending_submissions ADD COLUMN counted INTEGER NOT NULL DEFAULT 1 CHECK (counted IN (0, 1));

-- 判斷是否重複用的代號，由 IP、日期和系組單向換算。和回報分開存放，隔天清晨刪除。
CREATE TABLE seen_sources (
  tag TEXT PRIMARY KEY CHECK (length(tag) = 32),
  day TEXT NOT NULL
) STRICT;

-- 檢舉的對象是「某系組的某個科目與級分」，不是某位考生。只能選原因和附截圖，沒有自由文字。
CREATE TABLE flags (
  id INTEGER PRIMARY KEY,
  year INTEGER NOT NULL,
  dept TEXT NOT NULL,
  subjects TEXT NOT NULL,
  value INTEGER NOT NULL,
  reason TEXT NOT NULL CHECK (reason IN ('note', 'floor', 'subject', 'fake')),
  day TEXT NOT NULL,
  -- 考生附的結果截圖（JPEG 的 base64）。只有站長讀得到，決定後就清空，沒處理的 14 天後清空。
  image TEXT CHECK (length(image) <= 400000)
) STRICT;
CREATE INDEX flags_target ON flags (year, dept, subjects, value);
CREATE INDEX flags_image ON flags (day) WHERE image IS NOT NULL;
CREATE TABLE flag_count (
  day TEXT PRIMARY KEY,
  n INTEGER NOT NULL
) STRICT;

-- 站長的決定優先於檢舉。source 為 rule 的，是和官方最低級分矛盾而自動移除。
CREATE TABLE decisions (
  year INTEGER NOT NULL,
  dept TEXT NOT NULL,
  subjects TEXT NOT NULL,
  value INTEGER NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('keep', 'remove')),
  source TEXT NOT NULL CHECK (source IN ('owner', 'rule')),
  day TEXT NOT NULL,
  PRIMARY KEY (year, dept, subjects, value)
) STRICT;

-- 公開清單的快照。有變動才重算，瀏覽再多也不會每次都掃過全部資料。編號 1 是即時回報，2 是留言板。
CREATE TABLE changes (
  id INTEGER PRIMARY KEY,
  n INTEGER NOT NULL
) STRICT;
INSERT INTO changes VALUES (1, 1);
CREATE TABLE snapshot (
  id INTEGER PRIMARY KEY,
  n INTEGER NOT NULL,
  made INTEGER NOT NULL,
  body TEXT NOT NULL
) STRICT;
INSERT INTO snapshot VALUES (1, 0, 0, '');
