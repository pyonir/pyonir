
import base64
import json
from http.cookies import CookieError, SimpleCookie
from typing import Any, Literal

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC


class ASGISessionMiddleware:
    """Encrypted, client-side session middleware for ASGI applications."""

    DEFAULT_MAX_AGE = 14 * 24 * 60 * 60

    def __init__(
        self,
        app,
        secret_key: str,
        cookie_name: str = "granian_session",
        max_age: int | None = DEFAULT_MAX_AGE,
        path: str = "/",
        domain: str | None = None,
        same_site: Literal["lax", "strict", "none"] = "lax",
        https_only: bool = True,
        max_cookie_size: int = 3800,
    ):
        if not secret_key:
            raise ValueError("secret_key must not be empty")

        if max_age is not None and max_age < 0:
            raise ValueError("max_age must be non-negative or None")

        if same_site not in {"lax", "strict", "none"}:
            raise ValueError("same_site must be lax, strict, or none")

        if same_site == "none" and not https_only:
            raise ValueError("SameSite=None requires https_only=True")

        if max_cookie_size <= 0:
            raise ValueError("max_cookie_size must be positive")

        self.app = app
        self.cookie_name = cookie_name
        self.max_age = max_age
        self.path = path
        self.domain = domain
        self.same_site = same_site
        self.https_only = https_only
        self.max_cookie_size = max_cookie_size

        # Use a high-entropy application secret, not a user password.
        # The fixed salt and iterations must remain stable across workers.
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"pyonir_session_salt",
            iterations=600_000,
        )
        key = base64.urlsafe_b64encode(
            kdf.derive(secret_key.encode("utf-8"))
        )
        self.fernet = Fernet(key)

    @staticmethod
    def _serialize(data: dict[str, Any]) -> str:
        """Produce a stable JSON snapshot for change detection."""
        return json.dumps(
            data,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )

    def _loads(self, token: str) -> dict[str, Any] | None:
        """Return None for an invalid token; {} is a valid empty session."""
        try:
            encrypted = token.encode("ascii")

            if self.max_age is None:
                decrypted = self.fernet.decrypt(encrypted)
            else:
                decrypted = self.fernet.decrypt(
                    encrypted,
                    ttl=self.max_age,
                )

            data = json.loads(decrypted.decode("utf-8"))

            if not isinstance(data, dict):
                return None

            return data

        except (
            InvalidToken,
            ValueError,
            UnicodeDecodeError,
            json.JSONDecodeError,
        ):
            return None

    def _dumps(self, data: dict[str, Any]) -> str:
        payload = self._serialize(data).encode("utf-8")
        return self.fernet.encrypt(payload).decode("ascii")

    def _make_cookie(self, value: str, *, delete: bool = False) -> str:
        parts = [
            f"{self.cookie_name}={value}",
            f"Path={self.path}",
            f"SameSite={self.same_site.capitalize()}",
            "HttpOnly",
        ]

        if self.domain:
            parts.append(f"Domain={self.domain}")

        if self.https_only:
            parts.append("Secure")

        if delete:
            parts.extend([
                "Max-Age=0",
                "Expires=Thu, 01 Jan 1970 00:00:00 GMT",
            ])
        elif self.max_age is not None:
            parts.append(f"Max-Age={self.max_age}")

        return "; ".join(parts)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Parse the incoming cookie.
        cookie_header = b"; ".join(
            value
            for name, value in scope.get("headers", [])
            if name.lower() == b"cookie"
        ).decode("latin-1")

        cookies = SimpleCookie()

        try:
            cookies.load(cookie_header)
        except CookieError:
            cookies = SimpleCookie()

        cookie_present = self.cookie_name in cookies
        session_data: dict[str, Any] = {}
        invalid_cookie = False

        if cookie_present:
            loaded = self._loads(cookies[self.cookie_name].value)

            if loaded is None:
                invalid_cookie = True
            else:
                session_data = loaded

        initial_snapshot = self._serialize(session_data)
        scope["session"] = session_data

        async def send_wrapper(message):
            from starlette.datastructures import MutableHeaders
            if message["type"] == "http.response.start":
                session = scope["session"]

                # Detect top-level and nested in-place changes.
                current_snapshot = self._serialize(session)
                changed = current_snapshot != initial_snapshot

                headers = MutableHeaders(scope=message)
                if "cookie" not in {
                    value.strip().lower()
                    for value in headers.get("vary", "").split(",")
                }:
                    headers.add_vary_header("Cookie")

                if invalid_cookie:
                    headers.append(
                        "Set-Cookie",
                        self._make_cookie("", delete=True),
                    )

                elif changed:
                    if session:
                        token = self._dumps(session)

                        if len(token) > self.max_cookie_size:
                            raise ValueError(
                                "Session cookie exceeds the configured "
                                f"size limit ({self.max_cookie_size} bytes)."
                            )

                        headers.append(
                            "Set-Cookie",
                            self._make_cookie(token),
                        )

                    elif cookie_present:
                        # Clear an existing session cookie.
                        headers.append(
                            "Set-Cookie",
                            self._make_cookie("", delete=True),
                        )

            await send(message)

        await self.app(scope, receive, send_wrapper)

