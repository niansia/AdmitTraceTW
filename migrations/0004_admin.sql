-- 管理員。只用 passkey 登入，這裡沒有密碼，也沒有信箱或電話。
-- 存的是公開金鑰，以及登入憑證與邀請碼的雜湊，整份外流也不能拿來登入。
-- 新增管理員只能從站長的電腦做（tools/admin_desk.py），收件端沒有給予權限的功能。

CREATE TABLE admins (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  -- 交給 passkey 辨認帳號用的隨機代號，不含個人資料
  handle TEXT NOT NULL UNIQUE CHECK (length(handle) = 32),
  name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 24),
  role TEXT NOT NULL CHECK (role IN ('chief', 'helper')),
  -- 能不能處理回報檢舉，包含看考生附的截圖
  reports INTEGER NOT NULL DEFAULT 0 CHECK (reports IN (0, 1)),
  state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'off')),
  day TEXT NOT NULL
) STRICT;
CREATE UNIQUE INDEX admins_name ON admins(lower(name)) WHERE state = 'active';
-- 站長只有一位
CREATE UNIQUE INDEX admins_chief ON admins(role) WHERE role = 'chief' AND state = 'active';

CREATE TABLE passkeys (
  id TEXT PRIMARY KEY CHECK (length(id) BETWEEN 16 AND 1400),
  admin INTEGER NOT NULL,
  alg INTEGER NOT NULL CHECK (alg IN (-7, -257)),
  key TEXT NOT NULL CHECK (length(key) <= 1000),
  counter INTEGER NOT NULL DEFAULT 0,
  -- 站長核對確認碼之後才能登入
  ready INTEGER NOT NULL DEFAULT 0 CHECK (ready IN (0, 1)),
  code TEXT NOT NULL CHECK (length(code) = 9),
  day TEXT NOT NULL,
  used_on TEXT NOT NULL DEFAULT ''
) STRICT;
CREATE INDEX passkeys_admin ON passkeys(admin);

-- 邀請只能用一次，用過就刪。admin 不是 0 時，表示替那位管理員多加一台裝置
CREATE TABLE admin_invites (
  token TEXT PRIMARY KEY CHECK (length(token) = 64),
  role TEXT NOT NULL CHECK (role IN ('chief', 'helper')),
  reports INTEGER NOT NULL CHECK (reports IN (0, 1)),
  admin INTEGER NOT NULL DEFAULT 0,
  until INTEGER NOT NULL
) STRICT;

CREATE TABLE admin_sessions (
  token TEXT PRIMARY KEY CHECK (length(token) = 64),
  admin INTEGER NOT NULL,
  passkey TEXT NOT NULL,
  made INTEGER NOT NULL,
  seen INTEGER NOT NULL
) STRICT;

-- 用過的登入題目，同一份簽章不能再用一次
CREATE TABLE admin_challenges (
  id TEXT PRIMARY KEY CHECK (length(id) = 32),
  until INTEGER NOT NULL,
  session TEXT NOT NULL
) STRICT;

-- 操作紀錄。admin 是 0 時，表示站長在自己的電腦上操作
CREATE TABLE admin_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  admin INTEGER NOT NULL,
  act TEXT NOT NULL,
  target TEXT NOT NULL CHECK (length(target) <= 80)
) STRICT;
CREATE INDEX admin_log_who ON admin_log(admin, act);
-- 寫下去就不能改，滿一年才能刪
CREATE TRIGGER admin_log_fixed BEFORE UPDATE ON admin_log
BEGIN
  SELECT RAISE(ABORT, 'admin_log');
END;
CREATE TRIGGER admin_log_kept BEFORE DELETE ON admin_log WHEN OLD.at > (strftime('%s', 'now') - 31536000) * 1000
BEGIN
  SELECT RAISE(ABORT, 'admin_log');
END;

-- 哪一位管理員回覆的。0 是站長在自己的電腦上回的，當時還沒有註冊管理員
ALTER TABLE posts ADD COLUMN admin INTEGER NOT NULL DEFAULT 0;
