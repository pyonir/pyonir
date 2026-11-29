from __future__ import annotations

import base64
from abc import ABC
from dataclasses import dataclass
from typing import Any, Optional
from enum import StrEnum
# from pyonir.auth.service import PyonirAuthUser


class AuthMethod(StrEnum):
    BASIC = "basic"
    BODY = "body"
    SESSION = "session"
    BEARER = "bearer"
    NONE = "none"

class PasswordHasher(ABC):

    @staticmethod
    def hash(password: str) -> str:
        """Hashes a password string using Argon2."""
        from argon2 import PasswordHasher
        ph = PasswordHasher()
        return ph.hash(password.strip())

    @staticmethod
    def verify(password: str, encoded_hash: str) -> bool:
        """Verify user password"""
        from argon2 import PasswordHasher
        from argon2.exceptions import InvalidHashError, VerifyMismatchError

        ph = PasswordHasher()
        try:
            return ph.verify(hash=encoded_hash, password=password)
        except (InvalidHashError, VerifyMismatchError) as e:
            return False


class TokenService(ABC):
    MAX_LOCKOUT_TIME = 300
    """Time in seconds to lock the account after exceeding sign-in attempts."""

    def __init__(self, request: PyonirASGIRequest):
        self.request = request

    @property
    def pyonir_app(self) -> Pyonir:
        return self.request.pyonir_app

    def issue(self,
              payload: dict = None,
              sub: str = None,
              exp_time: int = None,
              **extra_claims) -> str:
        """Generates a signed JWT supporting standard and custom payload claims.

        :param payload: Dict of custom claims to include in the token payload.
        :param sub: Subject identifier (e.g., user ID, client ID, or token subject).
        :param exp_time: Expiration time in minutes (defaults to self.MAX_LOCKOUT_TIME).
        :param extra_claims: Additional key-value pairs to add directly to the payload.
        """
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc)
        exp_time = exp_time if exp_time is not None else self.MAX_LOCKOUT_TIME

        # Calculate expiration timestamp
        exp_timestamp = (now + datetime.timedelta(minutes=exp_time)).timestamp()

        # Base standard JWT registered claims
        jwt_claims = {
            "iss": self.pyonir_app.domain,
            "iat": now.timestamp(),
            "exp": exp_timestamp,
            "remember_for": exp_time,
        }

        # Include subject claim if provided
        if sub is not None:
            jwt_claims["sub"] = sub

        # Merge custom payload dictionaries and keyword claims
        if payload:
            jwt_claims.update(payload)
        if extra_claims:
            jwt_claims.update(extra_claims)

        return _encode_jwt(jwt_claims, self.pyonir_app.salt)

    def verify(self, jwt_token: str) -> Optional[dict[str, Any]]:
        """Verify signature, expiry, issuer and audience; return claims."""
        import jwt
        try:
            return jwt.decode(
                jwt_token,
                self.pyonir_app.salt,
                algorithms=["HS256"],
            )
        except jwt.InvalidTokenError:
            return None

@dataclass
class Creds:
    email: str | None = None
    password: str | None = None

    def is_valid(self) -> bool:
        if not isinstance(self.email, str) or not self.email:
            return False
        if not isinstance(self.password, str) or not self.password:
            return False
        return True

class PyonirAuthSecurity:
    DEFAULT_SESSION_TTL = 60 * 60
    REMEMBER_ME_TTL = 24 * 60 * 60

    def __init__(self, request: PyonirASGIRequest):
        self.request = request
        self.bearer_token: str | None = None
        self.basic_credentials: Creds | None = None
        self.password_service = PasswordHasher()
        self.token_service = TokenService(request)
        self._session_id: str | None = None
        self._set_credentials()

    @property
    def pyonir_app(self) -> Pyonir:
        return self.request.pyonir_app

    @property
    def session(self) -> dict:
        session = self.request.session.get(self.pyonir_app.session_key)
        return session or {}

    @property
    def is_denied(self) -> bool:
        return self._route_requires_auth()

    @property
    def authorization(self) -> str | None:
        return self.request.headers.get("authorization")

    @property
    def session_id(self) -> str | None:

        if self._session_id is None:
            session_key = self.pyonir_app.session_key
            _session_id = self.session.get(session_key)
            _jwt = decode_jwt(_session_id, self.pyonir_app.salt)
            if _jwt:
                _session_id = _jwt.get("sub")
            else:
                _session_id = None
            self._session_id = _session_id

        return self._session_id

    @property
    def flow(self) -> AuthMethod:

        if self.basic_credentials.is_valid():
            return AuthMethod.BASIC

        if self.bearer_token:
            return AuthMethod.BEARER

        if self.session_id:
            return AuthMethod.SESSION

        return AuthMethod.NONE

    def _route_requires_auth(self) -> bool:
        config = self.request.file_route_security
        return config.get("type") == AuthMethod.BASIC

    def _set_credentials(self):
        creds = Creds()
        auth = self.authorization
        if auth:
            auth_type, auth_value = auth.split(" ", 1)
            if auth_type.lower() == AuthMethod.BASIC:
                decoded = base64.b64decode(auth_value).decode("utf-8")
                creds.email, creds.password = decoded.split(":", 1)
                self.basic_credentials = creds
            if auth_type.lower() == AuthMethod.BEARER:
                self.bearer_token = auth_value
            return

        _params = self.request.params
        email = _params.get("email")
        password = _params.get("password")
        creds.email, creds.password = email, password
        self.basic_credentials = creds

    def create_user_session(self, user: PyonirAuthUser) -> str:
        ttl = (
            self.REMEMBER_ME_TTL
            if getattr(self.request.params, "remember_me", False)
            else self.DEFAULT_SESSION_TTL
        )

        token = self.token_service.issue(
            subject=str(user.uid),
            claims={"role": user.role.name},
            ttl_seconds=ttl,
        )

        # Replace the prior authentication token.
        self.session[self.pyonir_app.session_key] = token
        return token

    def end_session(self) -> None:
        self.session.pop(self.pyonir_app.session_key, None)


def generate_user_id(email: str, secret: str, length: int = 16) -> str:
    import hmac, hashlib, base64
    normalized_email = email.strip().lower()

    digest = hmac.new(
        bytes(secret.encode("utf-8")),
        normalized_email.encode(),
        hashlib.sha256
    ).digest()

    return base64.urlsafe_b64encode(
        digest
    ).decode().rstrip("=")[:length]

def decode_jwt(jwt_token: str, salt: str) -> dict | None:
    """Return the decoded JWT payload, or None if the token is invalid."""
    import jwt
    try:
        return jwt.decode(
            jwt_token,
            salt,
            algorithms=["HS256"],
        )
    except jwt.InvalidTokenError:
        return None

def _encode_jwt(jwt_data: dict, secret: str):
    """Encode a JWT using the application's signing secret."""
    import jwt
    enc_jwt = jwt.encode(jwt_data, secret, algorithm='HS256')
    return enc_jwt

def check_pass(protected_hash: str, password_str: str) -> bool:
    """Verifies a password against a protected hash using Argon2."""
    from argon2 import PasswordHasher
    from argon2.exceptions import InvalidHashError, VerifyMismatchError

    ph = PasswordHasher()
    try:
        return ph.verify(hash=protected_hash, password=password_str)
    except (InvalidHashError, VerifyMismatchError) as e:
        return False