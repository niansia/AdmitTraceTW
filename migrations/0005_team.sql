-- 只新增網頁邀請及管理員密碼，不改既有站長、裝置、本機邀請或登入紀錄。
-- 裝置邀請只能給發出邀請的站長，重設只能給原本的管理員。
CREATE TABLE team_invites (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  token TEXT NOT NULL UNIQUE CHECK (length(token) = 64),
  pin_mac TEXT NOT NULL CHECK (length(pin_mac) = 64),
  salt TEXT NOT NULL CHECK (length(salt) = 32),
  issuer INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('helper', 'device', 'reset')),
  target INTEGER NOT NULL,
  reports INTEGER NOT NULL CHECK (reports IN (0, 1)),
  until INTEGER NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
  CHECK ((kind = 'helper' AND target = 0) OR (kind = 'device' AND target = issuer) OR
         (kind = 'reset' AND target > 0 AND target <> issuer))
) STRICT;

-- 只存依帳號獨立加鹽、經瀏覽器 PBKDF2 和收件端 HMAC 的驗證值。
-- admin_sessions.passkey = '' 代表密碼登入，不可能是裝置編號。
CREATE TABLE admin_passwords (
  admin INTEGER PRIMARY KEY,
  salt TEXT NOT NULL UNIQUE CHECK (length(salt) = 32),
  verifier TEXT NOT NULL CHECK (length(verifier) = 64),
  failures INTEGER NOT NULL DEFAULT 0 CHECK (failures BETWEEN 0 AND 5),
  blocked_until INTEGER NOT NULL DEFAULT 0,
  used_on TEXT NOT NULL
) STRICT;

CREATE TRIGGER team_replace_reset AFTER INSERT ON team_invites WHEN NEW.kind = 'reset'
BEGIN
  DELETE FROM team_invites WHERE kind = 'reset' AND target = NEW.target AND id <> NEW.id;
END;

-- 重設時只登出密碼工作階段，通行金鑰和其他人的登入保持原狀。
CREATE TRIGGER team_password_changed AFTER UPDATE OF verifier ON admin_passwords
BEGIN
  DELETE FROM admin_sessions WHERE admin = NEW.admin AND passkey = '';
END;

-- 網站和站長電腦上的工具都可移除管理員，清理規則一致。
CREATE TRIGGER team_removed AFTER UPDATE OF state ON admins WHEN NEW.state = 'off'
BEGIN
  DELETE FROM team_invites WHERE issuer = NEW.id OR target = NEW.id;
  DELETE FROM admin_passwords WHERE admin = NEW.id;
END;

CREATE TRIGGER team_deleted AFTER DELETE ON admins
BEGIN
  DELETE FROM team_invites WHERE issuer = OLD.id OR target = OLD.id;
  DELETE FROM admin_passwords WHERE admin = OLD.id;
END;
