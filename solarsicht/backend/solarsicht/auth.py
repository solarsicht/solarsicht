"""Authentication for the standalone (Docker / local Python) deployment.

The Home-Assistant add-on is protected by HA ingress and therefore runs
without a login.  In standalone mode SolarSicht protects its API with a
password stored as a ``scrypt`` hash in ``data/auth.json`` and a signed,
stateless session cookie.

Everything in this module uses the Python standard library only:
``hashlib.scrypt`` for password hashing, ``hmac``/``sha256`` for cookie
signatures and API-token hashes and ``secrets`` for random values.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import math
import os
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

LOGGER = logging.getLogger("solarsicht.auth")

COOKIE_NAME = "solarsicht_session"
SESSION_DAYS = 30
MAX_FAILURES = 5
LOCK_SECONDS = 60

# scrypt parameters are stored next to every hash so they can be changed
# later without invalidating existing passwords.
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_MAXMEM = 64 * 1024 * 1024

_TRUTHY_OFF = {"off", "0", "false", "no", "disabled"}


# ----------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------
def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def client_ip(request: Any) -> str:
    """Return the peer address used for the brute-force limiter.

    ``uvicorn`` is started with ``proxy_headers=True`` and
    ``forwarded_allow_ips="*"``, so ``request.client`` already contains the
    real client address behind a trusted reverse proxy.
    """

    client = getattr(request, "client", None)
    host = getattr(client, "host", None)
    return str(host) if host else "unknown"


def request_is_https(request: Any) -> bool:
    """Detect HTTPS also when TLS is terminated by a reverse proxy."""

    forwarded = (request.headers.get("x-forwarded-proto") or "").split(",")[0]
    if forwarded.strip():
        return forwarded.strip().lower() == "https"
    return str(getattr(request.url, "scheme", "http")).lower() == "https"


def _trusted_ingress_client(request: Any) -> bool:
    """Only trust ``X-Ingress-Path`` from a local/private peer.

    The Home-Assistant ingress proxy connects from a private Docker network.
    Checking the peer prevents an internet client from disabling the login
    by simply sending the header in a standalone deployment.
    """

    host = client_ip(request)
    if host in {"testclient", "localhost", "unknown"}:
        return host == "testclient"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback


# ----------------------------------------------------------------------
# password hashing
# ----------------------------------------------------------------------
def hash_password(password: str, *, salt: bytes | None = None) -> dict[str, Any]:
    salt = salt or os.urandom(16)
    if not isinstance(password, str):
        raise TypeError("password must be a string")
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
        maxmem=SCRYPT_MAXMEM,
    )
    return {
        "algorithm": "scrypt",
        "salt": salt.hex(),
        "hash": derived.hex(),
        "n": SCRYPT_N,
        "r": SCRYPT_R,
        "p": SCRYPT_P,
        "dklen": SCRYPT_DKLEN,
        "created_at": _utc_now(),
    }


def verify_password_hash(password: str, record: Mapping[str, Any] | None) -> bool:
    if not isinstance(password, str) or not isinstance(record, Mapping):
        return False
    try:
        salt = bytes.fromhex(str(record["salt"]))
        expected = bytes.fromhex(str(record["hash"]))
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(record.get("n", SCRYPT_N)),
            r=int(record.get("r", SCRYPT_R)),
            p=int(record.get("p", SCRYPT_P)),
            dklen=int(record.get("dklen", len(expected))),
            maxmem=SCRYPT_MAXMEM,
        )
    except (KeyError, TypeError, ValueError):
        return False
    return hmac.compare_digest(derived, expected)


def hash_api_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------
# in-memory brute-force limiter
# ----------------------------------------------------------------------
@dataclass
class _Attempt:
    failures: int = 0
    locked_until: float = 0.0
    last_seen: float = 0.0


class AuthManager:
    """Password, session and API-token handling for one data directory."""

    def __init__(
        self,
        data_dir: str | Path,
        *,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self._env = os.environ if env is None else env
        self.auth_file = self.data_dir / "auth.json"
        self.secret_file = self.data_dir / "secret.key"
        self._lock = threading.RLock()
        self._attempts: dict[str, _Attempt] = {}

    # ------------------------------------------------------------------
    # environment / mode detection
    # ------------------------------------------------------------------
    def _environment_password(self) -> str | None:
        value = self._env.get("SOLARSICHT_PASSWORD")
        return value if value else None

    def desktop_mode(self) -> bool:
        """Windows-Desktop-Version: Server lauscht nur auf 127.0.0.1."""
        return str(self._env.get("SOLARSICHT_DESKTOP", "")).strip().lower() in (
            "1", "true", "yes", "on"
        )

    def auth_disabled(self) -> bool:
        if self.desktop_mode():
            return True
        return str(self._env.get("SOLARSICHT_AUTH", "")).strip().lower() in _TRUTHY_OFF

    def addon_mode(self, request: Any | None = None) -> bool:
        if self._env.get("SUPERVISOR_TOKEN"):
            return True
        # The X-Ingress-Path header is NOT trusted on its own: any client in
        # the LAN (a "private" peer) could send it and skip the login in a
        # standalone deployment. Only the add-on environment counts.
        return False

    # ------------------------------------------------------------------
    # persistent state
    # ------------------------------------------------------------------
    def _read(self) -> dict[str, Any]:
        with self._lock:
            try:
                raw = self.auth_file.read_text(encoding="utf-8")
                data = json.loads(raw)
            except FileNotFoundError:
                return {"version": 1, "tokens": []}
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                LOGGER.warning("Konnte %s nicht lesen: %s", self.auth_file, exc)
                return {"version": 1, "tokens": []}
            if not isinstance(data, dict):
                return {"version": 1, "tokens": []}
            data.setdefault("version", 1)
            if not isinstance(data.get("tokens"), list):
                data["tokens"] = []
            if not isinstance(data.get("password"), dict):
                data.pop("password", None)
            return data

    def _write(self, data: dict[str, Any]) -> None:
        with self._lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            temporary = self.auth_file.with_name(
                f".auth-{os.getpid()}-{threading.get_ident()}.tmp"
            )
            try:
                temporary.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                try:
                    temporary.chmod(0o600)
                except OSError:
                    pass
                os.replace(temporary, self.auth_file)
                try:
                    self.auth_file.chmod(0o600)
                except OSError:
                    pass
            finally:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def password_record(self) -> dict[str, Any] | None:
        record = self._read().get("password")
        return record if isinstance(record, dict) and record.get("hash") else None

    @property
    def password_configured(self) -> bool:
        return bool(self.password_record() or self._environment_password())

    def set_password(self, password: str) -> None:
        if not isinstance(password, str) or len(password) < 8:
            raise ValueError("Das Passwort muss mindestens 8 Zeichen lang sein.")
        with self._lock:
            data = self._read()
            data["version"] = 1
            data["password"] = hash_password(password)
            data["updated_at"] = _utc_now()
            self._write(data)
        LOGGER.info("SolarSicht-Passwort gespeichert (%s)", self.auth_file)

    def verify_password(self, password: str) -> bool:
        if not isinstance(password, str):
            return False
        # A password changed in the UI takes precedence over the bootstrap
        # environment variable.  The env variable only works while no hash
        # has been stored in auth.json.
        record = self.password_record()
        if record is not None:
            return verify_password_hash(password, record)
        env_password = self._environment_password()
        if env_password is not None:
            return hmac.compare_digest(
                password.encode("utf-8"), env_password.encode("utf-8")
            )
        return False

    # ------------------------------------------------------------------
    # modes
    # ------------------------------------------------------------------
    def enabled(self, request: Any | None = None) -> bool:
        if self.auth_disabled() or self.addon_mode(request):
            return False
        return self.password_configured

    def setup_required(self, request: Any | None = None) -> bool:
        if self.auth_disabled() or self.addon_mode(request):
            return False
        return not self.password_configured

    def authentication_required(self, request: Any | None = None) -> bool:
        return self.enabled(request) or self.setup_required(request)

    def status(self, request: Any) -> dict[str, Any]:
        addon = self.addon_mode(request)
        disabled = self.auth_disabled()
        enabled = self.enabled(request)
        setup_required = self.setup_required(request)
        protected = enabled or setup_required
        authenticated = (
            self.request_authenticated(request) if protected else True
        )
        warning = None
        if disabled and not self.desktop_mode():
            warning = (
                "Kein Login aktiv – diese Installation ist ohne Passwort "
                "erreichbar. Aktiviere SOLARSICHT_AUTH nicht dauerhaft in "
                "öffentlichen Netzen."
            )
        return {
            "enabled": enabled,
            "authenticated": authenticated,
            "setup_required": setup_required,
            "addon": addon,
            "auth_disabled": disabled,
            "desktop": self.desktop_mode(),
            "warning": warning,
        }

    # ------------------------------------------------------------------
    # sessions
    # ------------------------------------------------------------------
    def _secret(self) -> bytes:
        with self._lock:
            try:
                existing = self.secret_file.read_bytes()
                if len(existing) >= 16:
                    return existing
            except FileNotFoundError:
                pass
            secret = secrets.token_bytes(32)
            self.data_dir.mkdir(parents=True, exist_ok=True)
            temporary = self.secret_file.with_name(
                f".secret-{os.getpid()}-{threading.get_ident()}.tmp"
            )
            try:
                temporary.write_bytes(secret)
                try:
                    temporary.chmod(0o600)
                except OSError:
                    pass
                os.replace(temporary, self.secret_file)
                try:
                    self.secret_file.chmod(0o600)
                except OSError:
                    pass
            finally:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
            return secret

    def create_session(self, *, remember: bool = False) -> str:
        issued = int(time.time())
        payload = {
            "v": 1,
            "iat": issued,
            "exp": issued + SESSION_DAYS * 86400,
            "remember": bool(remember),
        }
        encoded = _b64encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        signature = _b64encode(
            hmac.new(
                self._secret(), encoded.encode("ascii"), hashlib.sha256
            ).digest()
        )
        return f"{encoded}.{signature}"

    def verify_session(self, token: str | None) -> bool:
        if not token or "." not in token:
            return False
        try:
            encoded, signature = token.rsplit(".", 1)
            expected = _b64encode(
                hmac.new(
                    self._secret(), encoded.encode("ascii"), hashlib.sha256
                ).digest()
            )
            if not hmac.compare_digest(signature.encode("ascii"), expected.encode("ascii")):
                return False
            payload = json.loads(_b64decode(encoded).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, OSError):
            return False
        if not isinstance(payload, dict) or payload.get("v") != 1:
            return False
        try:
            expires = int(payload.get("exp") or 0)
        except (TypeError, ValueError):
            return False
        return expires > int(time.time())

    def session_authenticated(self, request: Any) -> bool:
        return self.verify_session(request.cookies.get(COOKIE_NAME))

    # ------------------------------------------------------------------
    # API tokens
    # ------------------------------------------------------------------
    def list_tokens(self) -> list[dict[str, Any]]:
        public: list[dict[str, Any]] = []
        for token in self._read().get("tokens", []):
            if not isinstance(token, dict) or not token.get("id"):
                continue
            public.append(
                {
                    "id": str(token.get("id")),
                    "name": str(token.get("name") or "Integration"),
                    "created_at": token.get("created_at"),
                }
            )
        return public

    def create_token(self, name: str) -> tuple[dict[str, Any], str]:
        raw = "ss_" + secrets.token_urlsafe(32)
        record = {
            "id": secrets.token_hex(8),
            "name": (str(name or "").strip() or "Integration")[:80],
            "hash": hash_api_token(raw),
            "created_at": _utc_now(),
        }
        with self._lock:
            data = self._read()
            data.setdefault("tokens", []).append(record)
            data["version"] = 1
            self._write(data)
        public = {key: record[key] for key in ("id", "name", "created_at")}
        return public, raw

    def verify_api_token(self, raw: str | None) -> bool:
        if not raw:
            return False
        digest = hash_api_token(str(raw))
        for token in self._read().get("tokens", []):
            stored = str(token.get("hash") or "") if isinstance(token, dict) else ""
            if stored and hmac.compare_digest(stored, digest):
                return True
        return False

    def delete_token(self, token_id: str) -> bool:
        with self._lock:
            data = self._read()
            tokens = data.get("tokens") or []
            remaining = [
                token
                for token in tokens
                if not (isinstance(token, dict) and str(token.get("id")) == str(token_id))
            ]
            if len(remaining) == len(tokens):
                return False
            data["tokens"] = remaining
            self._write(data)
        return True

    # ------------------------------------------------------------------
    # request authentication
    # ------------------------------------------------------------------
    def request_authenticated(self, request: Any) -> bool:
        header = str(request.headers.get("authorization") or "")
        if header.lower().startswith("bearer "):
            if self.verify_api_token(header[7:].strip()):
                return True
        return self.session_authenticated(request)

    # ------------------------------------------------------------------
    # brute-force limiter (per client IP, in memory)
    # ------------------------------------------------------------------
    def locked_seconds(self, ip: str) -> int:
        with self._lock:
            attempt = self._attempts.get(ip)
            if attempt is None:
                return 0
            now = time.monotonic()
            if attempt.locked_until > now:
                return max(1, math.ceil(attempt.locked_until - now))
            if attempt.locked_until:
                attempt.locked_until = 0.0
                attempt.failures = 0
            return 0

    def record_failure(self, ip: str) -> None:
        with self._lock:
            now = time.monotonic()
            attempt = self._attempts.setdefault(ip, _Attempt())
            if attempt.locked_until > now:
                return
            attempt.failures += 1
            attempt.last_seen = now
            if attempt.failures >= MAX_FAILURES:
                attempt.locked_until = now + LOCK_SECONDS
                attempt.failures = 0
                LOGGER.warning(
                    "Zu viele fehlgeschlagene Anmeldungen von %s – Sperre für %s s",
                    ip,
                    LOCK_SECONDS,
                )
            self._prune_attempts(now)

    def reset_failures(self, ip: str) -> None:
        with self._lock:
            self._attempts.pop(ip, None)

    def _prune_attempts(self, now: float) -> None:
        if len(self._attempts) < 256:
            return
        stale = [
            key
            for key, attempt in self._attempts.items()
            if attempt.locked_until <= now and now - attempt.last_seen > 3600
        ]
        for key in stale:
            self._attempts.pop(key, None)
