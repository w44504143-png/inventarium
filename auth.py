"""Local authentication and role-based access control for Inventarium."""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone


ROLES = ("admin", "operator", "viewer")
ROLE_LABELS = {"admin": "管理员", "operator": "操作员", "viewer": "只读用户"}
PBKDF2_ITERATIONS = 240_000


def new_salt() -> str:
    return os.urandom(16).hex()


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ITERATIONS
    ).hex()


def validate_password(password: str) -> None:
    if len(password) < 8:
        raise ValueError("密码至少需要 8 个字符。")
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        raise ValueError("密码必须同时包含字母和数字。")


class AuthService:
    """Authenticate users, manage accounts, and record security events."""

    def __init__(self, connection):
        self.con = connection

    def _audit(self, username: str, action: str, success: bool, detail: str = "") -> None:
        self.con.execute(
            "INSERT INTO auth_audit(username,action,success,detail) VALUES(?,?,?,?)",
            (username, action, 1 if success else 0, detail[:500]),
        )

    def authenticate(self, username: str, password: str) -> dict | None:
        username = username.strip()
        row = self.con.execute(
            "SELECT * FROM app_users WHERE username=? COLLATE NOCASE", (username,)
        ).fetchone()
        if not row or not row["active"]:
            self._audit(username, "login", False, "账号不存在或已停用")
            return None

        now = datetime.now(timezone.utc)
        if row.get("locked_until"):
            try:
                if datetime.fromisoformat(row["locked_until"]) > now:
                    self._audit(username, "login", False, "账号暂时锁定")
                    return None
            except ValueError:
                pass

        candidate = hash_password(password, row["salt"])
        if not hmac.compare_digest(candidate, row["password_hash"]):
            failures = int(row.get("failed_attempts") or 0) + 1
            locked_until = (now + timedelta(minutes=5)).isoformat() if failures >= 5 else None
            self.con.execute(
                "UPDATE app_users SET failed_attempts=?,locked_until=?,updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
                (failures, locked_until, row["user_id"]),
            )
            self._audit(username, "login", False, "密码错误")
            return None

        self.con.execute(
            "UPDATE app_users SET failed_attempts=0,locked_until=NULL,last_login=CURRENT_TIMESTAMP WHERE user_id=?",
            (row["user_id"],),
        )
        self._audit(username, "login", True)
        return {
            "user_id": row["user_id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
            "must_change_password": bool(row["must_change_password"]),
        }

    def list_users(self) -> list[dict]:
        return self.con.execute(
            "SELECT user_id,username,display_name,role,active,must_change_password,last_login,created_at "
            "FROM app_users ORDER BY username COLLATE NOCASE"
        ).fetchall()

    def create_user(self, username: str, display_name: str, role: str, password: str) -> int:
        username = username.strip()
        display_name = display_name.strip()
        if not username or not display_name:
            raise ValueError("用户名和姓名不能为空。")
        if role not in ROLES:
            raise ValueError("用户角色无效。")
        validate_password(password)
        salt = new_salt()
        cur = self.con.execute(
            "INSERT INTO app_users(username,display_name,password_hash,salt,role,must_change_password) "
            "VALUES(?,?,?,?,?,1)",
            (username, display_name, hash_password(password, salt), salt, role),
        )
        self._audit(username, "create_user", True, role)
        return cur.lastrowid

    def set_active(self, user_id: int, active: bool) -> None:
        self.con.execute(
            "UPDATE app_users SET active=?,updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
            (1 if active else 0, user_id),
        )

    def reset_password(self, user_id: int, password: str, require_change: bool = True) -> None:
        validate_password(password)
        salt = new_salt()
        self.con.execute(
            "UPDATE app_users SET password_hash=?,salt=?,must_change_password=?,failed_attempts=0," 
            "locked_until=NULL,updated_at=CURRENT_TIMESTAMP WHERE user_id=?",
            (hash_password(password, salt), salt, 1 if require_change else 0, user_id),
        )

    def change_password(self, user_id: int, password: str) -> None:
        self.reset_password(user_id, password, require_change=False)

