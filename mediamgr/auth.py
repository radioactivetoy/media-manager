"""Login for the web UI: one account, password stored as a salted PBKDF2 hash in /config/auth.json,
sessions in an HMAC-signed cookie. MM_AUTH_USER/MM_AUTH_PASSWORD override the stored account;
MM_AUTH_DISABLED=1 turns login off (only behind a proxy that already authenticates)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

COOKIE = "mm_session"
SESSION_DAYS = 30
ITERATIONS = 240_000


def _hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS).hex()


class Auth:
    def __init__(self, config_dir: str):
        self.dir = Path(config_dir)
        self.disabled = os.environ.get("MM_AUTH_DISABLED", "").lower() in ("1", "true", "yes")
        self._fails: dict[str, list[float]] = {}
        env_user, env_pw = os.environ.get("MM_AUTH_USER"), os.environ.get("MM_AUTH_PASSWORD")
        self._env = None
        if env_user and env_pw:
            salt = secrets.token_bytes(16)
            self._env = {"user": env_user, "salt": salt.hex(), "hash": _hash(env_pw, salt), "from_env": True}

    # ------------------------------------------------------------- account
    @property
    def _file(self) -> Path:
        return self.dir / "auth.json"

    def account(self) -> dict | None:
        if self._env:
            return self._env
        try:
            return json.loads(self._file.read_text())
        except (OSError, ValueError):
            return None

    def needs_setup(self) -> bool:
        return not self.disabled and self.account() is None

    def set_password(self, user: str, password: str) -> None:
        if len(password) < 8:
            raise ValueError("Use at least 8 characters.")
        if not user.strip():
            raise ValueError("Choose a user name.")
        salt = secrets.token_bytes(16)
        self.dir.mkdir(parents=True, exist_ok=True)
        data = {"user": user.strip(), "salt": salt.hex(), "hash": _hash(password, salt)}
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)
        self._secret_path().unlink(missing_ok=True)  # a new password signs everyone out

    def check(self, user: str, password: str, client: str = "") -> bool:
        now = time.time()
        recent = [t for t in self._fails.get(client, []) if now - t < 300]
        if len(recent) >= 8:
            raise PermissionError("Too many attempts. Wait a few minutes and try again.")
        acc = self.account()
        ok = bool(acc) and hmac.compare_digest(user.strip(), acc["user"]) and hmac.compare_digest(
            _hash(password, bytes.fromhex(acc["salt"])), acc["hash"])
        if not ok:
            self._fails[client] = recent + [now]
            time.sleep(0.5)
        else:
            self._fails.pop(client, None)
        return ok

    # ------------------------------------------------------------- sessions
    def _secret_path(self) -> Path:
        return self.dir / "session.key"

    def _secret(self) -> bytes:
        p = self._secret_path()
        try:
            return bytes.fromhex(p.read_text().strip())
        except (OSError, ValueError):
            key = secrets.token_bytes(32)
            self.dir.mkdir(parents=True, exist_ok=True)
            p.write_text(key.hex())
            os.chmod(p, 0o600)
            return key

    def make_session(self, user: str) -> str:
        payload = f"{user}|{int(time.time()) + SESSION_DAYS * 86400}".encode()
        sig = hmac.new(self._secret(), payload, hashlib.sha256).hexdigest()
        return base64.urlsafe_b64encode(payload).decode() + "." + sig

    def session_user(self, token: str | None) -> str | None:
        if self.disabled:
            return "guest"
        if not token or "." not in token:
            return None
        b64, sig = token.rsplit(".", 1)
        try:
            payload = base64.urlsafe_b64decode(b64.encode())
            if not hmac.compare_digest(hmac.new(self._secret(), payload, hashlib.sha256).hexdigest(), sig):
                return None
            user, _, exp = payload.decode().rpartition("|")
        except (ValueError, TypeError):  # a damaged or hand-made cookie (also non-ASCII) is just "signed out"
            return None
        acc = self.account()
        if not exp.isdigit() or int(exp) < time.time() or not acc or user != acc["user"]:
            return None
        return user
