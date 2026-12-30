-- 全站共用一列，第一次造訪才建立。重新套用結構不會歸零。
CREATE TABLE IF NOT EXISTS visits (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  day TEXT NOT NULL,
  today INTEGER NOT NULL CHECK (today >= 0),
  total INTEGER NOT NULL CHECK (total >= today)
);
