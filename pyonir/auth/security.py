from __future__ import annotations

import base64
from abc import ABC
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class AuthMethod(StrEnum):
    BASIC = "basic"
    BODY = "body"
    SESSION = "session"
    BEARER = "bearer"
    NONE = "none"

class PasswordHasher:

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
        except (InvalidHashError, VerifyMismatchError):
            return False

class TokenService:
    MAX_LOCKOUT_TIME = 300
    """Time in seconds to lock the account after exceeding sign-in attempts."""

    @staticmethod
    def issue(iss: str,
              jwt_secret: str,
              payload: dict = None,
              sub: str = None,
              exp_time: int = None,
              **extra_claims) -> str:
        """Generates a signed JWT supporting standard and custom payload claims.

        :param jwt_secret: private secret used to encrypt jwt
        :param iss: Identify your application/API.
        :param payload: Dict of custom claims to include in the token payload.
        :param sub: Subject identifier (e.g., user ID, client ID, or token subject).
        :param exp_time: Expiration time in minutes (defaults to self.MAX_LOCKOUT_TIME).
        :param extra_claims: Additional key-value pairs to add directly to the payload.
        """
        import datetime
        now = datetime.datetime.now(datetime.UTC)
        exp_time = exp_time if exp_time is not None else TokenService.MAX_LOCKOUT_TIME

        # Calculate expiration timestamp
        exp_timestamp = (now + datetime.timedelta(minutes=exp_time)).timestamp()

        # Base standard JWT registered claims
        jwt_claims = {
            "iss": iss,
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

        return _encode_jwt(jwt_claims, jwt_secret)

    @staticmethod
    def verify(jwt_token: str, jwt_secret: str) -> dict[str, Any] | None:
        """Verify signature, expiry, issuer and audience; return claims."""
        import jwt
        try:
            return jwt.decode(
                jwt_token,
                jwt_secret,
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
    """Manages authentication"""

    DEFAULT_SESSION_TTL = 60 * 60
    REMEMBER_ME_TTL = 24 * 60 * 60
    _version = "1.0.0"

    def __init__(self, request: PyonirASGIRequest):
        self.request = request
        self.bearer_token: str | None = None
        self.basic_credentials: Creds | None = None
        self.password_service = PasswordHasher()
        self.token_service = TokenService()
        self._session_id: str | None = None
        self._set_credentials()

    @property
    def pyonir_app(self) -> Pyonir:
        return self.request.pyonir_app

    @property
    def iss(self):
        return f"{self.pyonir_app.domain}:{self.pyonir_app.version}:{self._version}"

    @property
    def env(self):
        return self.pyonir_app.env.pyonir_security

    @property
    def jwt_secret(self):
        return self.env.jwt_secret

    @property
    def uuid_secret(self):
        return self.env.user_id_secret

    @property
    def session(self) -> dict:
        session = self.request.session
        return session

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
            _jwt = decode_jwt(_session_id, self.jwt_secret)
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

    async def check_access(self, pyonir_route: PyonirRoute):
        """Checks security guards for access"""
        if pyonir_route is None or pyonir_route.security is None: return True
        return await pyonir_route.security.check(self.request)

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

    def create_user_token(self, user: PyonirAuthUser) -> str:
        ttl = (
            self.REMEMBER_ME_TTL
            if getattr(self.request.params, "remember_me", False)
            else self.DEFAULT_SESSION_TTL
        )

        token = self.token_service.issue(
            iss=self.iss,
            jwt_secret=self.jwt_secret,
            sub=str(user.uid),
            claims={"role": user.role.name},
            ttl_seconds=ttl,
        )

        return token

    def start_session(self, token: str):
        self.end_session()
        self.session[self.pyonir_app.session_key] = token

    def end_session(self) -> None:
        self.session.pop(self.pyonir_app.session_key, None)


def generate_user_id(email: str, secret: str, length: int = 16) -> str:
    import base64
    import hashlib
    import hmac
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
    except (InvalidHashError, VerifyMismatchError):
        return False