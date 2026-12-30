-- 留言板。內容會公開，所以只存留言本身。不存姓名、IP 或帳號，日期不記到時分。

CREATE TABLE posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  parent INTEGER NOT NULL DEFAULT 0,
  kind TEXT NOT NULL CHECK (kind IN ('', 'idea', 'bug', 'talk')),
  body TEXT NOT NULL CHECK (length(body) <= 1000),
  -- 刪除金鑰的雜湊。原本的金鑰只在留言者的裝置上，資料庫外流也不能拿來刪別人的留言
  owner TEXT NOT NULL CHECK (length(owner) IN (0, 64)),
  staff INTEGER NOT NULL DEFAULT 0 CHECK (staff IN (0, 1)),
  -- 這則回覆和主留言用同一把刪除金鑰，也就是原留言者
  author INTEGER NOT NULL DEFAULT 0 CHECK (author IN (0, 1)),
  state TEXT NOT NULL DEFAULT '' CHECK (state IN ('', 'doing', 'done', 'declined')),
  likes INTEGER NOT NULL DEFAULT 0,
  -- 檢舉的份量：個資 2、其他 1，加起來到 3 先隱藏。站長看過決定留下的，cleared 為 1，不再受檢舉影響
  weight INTEGER NOT NULL DEFAULT 0,
  cleared INTEGER NOT NULL DEFAULT 0 CHECK (cleared IN (0, 1)),
  hidden_on TEXT NOT NULL DEFAULT '',
  gone INTEGER NOT NULL DEFAULT 0 CHECK (gone IN (0, 1)),
  -- 站長看到這一串的哪一則為止
  handled INTEGER NOT NULL DEFAULT 0,
  day TEXT NOT NULL,
  active TEXT NOT NULL,
  shown INTEGER GENERATED ALWAYS AS (hidden_on = '' AND (cleared = 1 OR weight < 3)) VIRTUAL,
  -- 站長只寫回覆，而且沒有金鑰。考生的留言一定有金鑰，本人刪除後才清空
  CHECK (staff = 0 OR parent > 0),
  CHECK ((owner = '') = (staff = 1 OR gone = 1))
) STRICT;
CREATE INDEX posts_thread ON posts(parent, id);
-- 網路不穩而重送時，同一把金鑰的同一段話只收一次
CREATE UNIQUE INDEX posts_once ON posts(owner, parent, body) WHERE staff = 0 AND gone = 0;

CREATE TABLE board_flags (
  id INTEGER PRIMARY KEY,
  post INTEGER NOT NULL,
  reason TEXT NOT NULL CHECK (reason IN ('private', 'abuse', 'spam', 'other')),
  day TEXT NOT NULL
) STRICT;
CREATE INDEX board_flags_post ON board_flags(post);

-- 每天的次數：留言、同感、回報與檢舉。tag 是日期或「like 日期」時為全站總數，其餘是當天才有效的來源代號，
-- 和留言、回報都沒有共同欄位，看不出是誰送了哪一筆，隔天刪除
CREATE TABLE board_usage (
  tag TEXT PRIMARY KEY,
  day TEXT NOT NULL,
  n INTEGER NOT NULL
) STRICT;

INSERT INTO changes VALUES (2, 1);
INSERT INTO snapshot VALUES (2, 0, 0, '');
