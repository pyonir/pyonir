from __future__ import annotations

from enum import StrEnum
from typing import Generic

from .models import PyonirAuthUser
# from .. import PyonirAuthSecurity
from ..types.common import PyonirT


class AuthProvider(StrEnum):
    GOOGLE = "google"
    MICROSOFT = "microsoft"
    OKTA = "okta"
    GITHUB = "github"


class PyonirAuthService(Generic[PyonirT]):
    USER_MODEL: any = None

    def __init__(self, app: PyonirT, **kwargs):
        PyonirAuthService.USER_MODEL = PyonirAuthUser
        self._app = app
        if 'user_model' in kwargs:
            PyonirAuthService.USER_MODEL = kwargs['user_model']

    @property
    def pyonir_app(self) -> Pyonir:
        return self._app

    def authenticate(self, request: PyonirASGIRequest) -> None | PyonirAuthUser:
        from .security import AuthMethod
        flow = request.security.flow

        if flow == AuthMethod.BASIC:
            return self._authenticate_from_credentials(request)

        if flow == AuthMethod.SESSION:
            return self._authenticate_from_session(request)

        if flow == AuthMethod.BEARER:
            return self._authenticate_bearer(request)

        return None

    def _authenticate_from_credentials(self, request: PyonirASGIRequest) -> PyonirAuthUser | None:
        user = self.get_by_email(request.security.basic_credentials.email)
        request.security.create_user_session(user)
        return user

    def _authenticate_from_session(self, request: PyonirASGIRequest) -> PyonirAuthUser | None:
        token = request.session.get(self.pyonir_app.session_key)
        if not isinstance(token, str) or not token:
            return None

        claims = request.security.token_service.verify(token)
        if not isinstance(claims, dict):
            request.security.end_session()
            return None

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            request.security.end_session()
            return None

        user = self.get_user_by_id(subject)
        if user is None:
            request.security.end_session()

        return user

    def _authenticate_bearer(self, request: PyonirASGIRequest):
        raise NotImplementedError()

    def get_by_email(self, email: str, uuid_secret: str) -> PyonirAuthUser | None:
        from .security import generate_user_id
        user_id = generate_user_id(email=email, secret=uuid_secret)
        return self.get_user_by_id(user_id=user_id)

    def get_user_by_id(self, user_id: str = None) -> PyonirAuthUser | None:
        """Pyonir queries the file system for user account based on the provided credentials"""
        from pathlib import Path
        # directory path to query a user profile from file system
        model_file_name = self.USER_MODEL.file_name() or 'auth.json'
        user_dir = self.USER_MODEL.table_name() or 'auth_users'
        user_account_path = Path(self.pyonir_app.datastore_dirpath, user_dir, user_id, model_file_name)
        user_account = self.USER_MODEL.from_file(user_account_path, app_ctx=self.pyonir_app.app_ctx) if user_account_path.exists() else None
        return user_account

    async def has_account(self, request: PyonirASGIRequest[PyonirT]):
        creds = request.security.basic_credentials
        existing_user = self.get_by_email(creds.email, uuid_secret=request.security.uuid_secret)
        return existing_user is not None

    async def create_session(self, request: PyonirASGIRequest[PyonirT]) -> bool:
        creds = request.security.basic_credentials
        has_session = request.security.session_id
        if has_session:
            return False
        existing_user = self.get_by_email(creds.email, uuid_secret=request.security.uuid_secret)
        if existing_user:
            usr_token = request.security.create_user_token(existing_user)
            request.security.start_session(usr_token)
            return True
        return False

    async def create_account(self, request: PyonirASGIRequest[PyonirT]) -> type[PyonirAuthUser] | None:
        """Establishes a new user account"""
        new_user = await request.pyonir_app.auth_services.create_user(request)
        created = request.pyonir_app.data_services.save_to_file_system(new_user, update=True)
        if created:
            return new_user

    async def create_user(self, request: PyonirASGIRequest) -> PyonirAuthUser | None:
        """Creates a user instance"""
        from .security import generate_user_id
        creds = request.security.basic_credentials
        email, password = creds.email, creds.password

        secure_password = request.security.password_service.hash(password)
        uid = generate_user_id(email=email, secret=request.security.uuid_secret)
        user_name = email.split('@')[0]
        new_usr: PyonirAuthUser = self.USER_MODEL(uid=uid, email=email, password=secure_password,
                                                       username=user_name)
        return new_usr
