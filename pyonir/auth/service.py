from __future__ import annotations

from abc import ABC
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from ..schemas.column_types import unique, index, fk
from ..schemas.schema_base import PyonirSchema


class PermissionLevel(str):
    NONE = 'none'
    """Defines the permission levels for users"""

    READ = 'read'
    """Permission to read data"""

    WRITE = 'write'
    """Permission to write data"""

    UPDATE = 'update'
    """Permission to update data"""

    DELETE = 'delete'
    """Permission to delete data"""

    ADMIN = 'admin'
    """Permission to perform administrative actions"""


@dataclass
class PyonirRole:
    """Defines the permissions for each role"""
    name: str
    perms: list[str]

    def to_dict(self, **kwargs) -> str:
        return self.name

    @classmethod
    def from_string(cls, role_name: str) -> "PyonirRole":
        """
        Create a Role instance from a string definition.

        Format: "RoleName:perm1,perm2,perm3"
        - RoleName is required.
        - Permissions are optional; defaults to [].

        Example:
            Role.from_string("Admin:read,write")
            -> Role(name="Admin", perms=["read", "write"])
        """
        role_name, perms = role_name.split(':')
        return cls(name=role_name.strip(), perms=perms.strip().split(',') if perms else [])


class PyonirRoles:
    """Defines the user roles and their permissions"""

    SUPER = PyonirRole(name='super', perms=[
        PermissionLevel.READ,
        PermissionLevel.WRITE,
        PermissionLevel.UPDATE,
        PermissionLevel.DELETE,
        PermissionLevel.ADMIN
    ])
    """Super user with all permissions"""
    ADMIN = PyonirRole(name='admin', perms=[
        PermissionLevel.READ,
        PermissionLevel.WRITE,
        PermissionLevel.UPDATE,
        PermissionLevel.DELETE
    ])
    """Admin user with most permissions"""
    AUTHOR = PyonirRole(name='author', perms=[
        PermissionLevel.READ,
        PermissionLevel.WRITE,
        PermissionLevel.UPDATE
    ])
    """Author user with permissions to create and edit content"""
    CONTRIBUTOR = PyonirRole(name='contributor', perms=[
        PermissionLevel.READ,
        PermissionLevel.WRITE
    ])
    """Contributor user with permissions to contribute content"""
    GUEST = PyonirRole(name='guest', perms=[
        PermissionLevel.READ
    ])
    """Contributor user with permissions to contribute content"""

    @classmethod
    def all_roles(cls):
        return [cls.SUPER, cls.ADMIN, cls.AUTHOR, cls.CONTRIBUTOR, cls.GUEST]

class AuthProvider(StrEnum):
    GOOGLE = "google"
    MICROSOFT = "microsoft"
    OKTA = "okta"
    GITHUB = "github"

@dataclass
class Job(PyonirSchema, table_name="jobs", lookup_key='label', file_name="{job.key}.json"):
    label: str

    @property
    def key(self):
        return self.formated_filename(self.label)

    @classmethod
    def sql_after_create(cls, dbc: PyonirDatabaseService):
        """Sets up the database with the report types"""
        import os
        for report_cat in Jobs.all():
            # dbc.insert(report_cat)
            _file_dirpath = str(os.path.join(dbc.datastore_path, report_cat._table_name))
            report_cat.set_file_path(os.path.join(_file_dirpath, report_cat.key+'.json'))
            if not report_cat._file_path.exists():
                report_cat.save_to_file()

    def formated_filename(self, filename: str = None):
        return (filename or self.label).lower().replace(',','').replace(' ','_')

class Jobs:
    SOFTWARE_DEV = Job(label="Software Dev")
    PROJECT_MANAGER = Job(label="Project Manager")

    @classmethod
    def all(cls):
        # Return all class attributes that are instances of ContentCategory
        return [
            value for name, value in cls.__dict__.items()
            if isinstance(value, Job)
        ]

@dataclass
class PyonirAuthUser(PyonirSchema, file_name="account.json"):
    """Represents a user identity used by Pyonir's security system."""

    uid: index[str]
    email: unique[str] | None = None
    password: str | None = None
    username: str | None = None
    metadata: dict = field(default_factory=dict)
    auth_provider: AuthProvider | None = None
    job: fk[Job] = None

    def __post_init__(self):
        self.set_file_path(self.account_dirpath / self._file_name)
        if not self.job:
            self.job = Jobs.PROJECT_MANAGER

    @property
    def role(self) -> PyonirRole | None:
        _role = getattr(PyonirRoles,self.metadata.get('role',''), None)
        return _role

    @property
    def account_dirpath(self) -> Path:
        """Relative path to user personal directory"""
        _path = self.pyonir_app.datastore_dirpath / self._table_name / self.uid
        return _path

    @property
    def account_sqlite_path(self) -> str:
        """Relative path to user sqlite db file"""
        return f'sqlite://{self.account_dirpath}/{self.uid}.db'

    @property
    def static_dirpath(self) -> Path:
        """Full directory path to user files"""
        return self.account_dirpath / 'static'

    def has_role(self, role: str) -> bool:
        """Return whether this user has the specified role."""
        raise NotImplementedError

    def has_permission(self, permission: str) -> bool:
        """Return whether this user has the specified permission."""
        raise NotImplementedError

    def to_dict(self, **kwargs) -> dict[str, Any]:
        """Serialize the user, excluding sensitive fields by default."""
        from ..utils import to_dict
        kwargs['exclude'] = ['password']
        return to_dict(self, **kwargs)


class PyonirAuthService(ABC):
    USER_MODEL: any = None

    def __init__(self, app: Pyonir):
        PyonirAuthService.USER_MODEL = PyonirAuthUser
        self._app = app

    @property
    def pyonir_app(self) -> Pyonir:
        return self._app

    @property
    def db_service(self):
        return self.pyonir_app.data_services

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

    def get_by_email(self, email: str) -> PyonirAuthUser | None:
        from .security import generate_user_id
        user_id = generate_user_id(email=email, secret=self.pyonir_app.salt)
        return self.get_user_by_id(user_id=user_id)

    def get_user_by_id(self, user_id: str = None) -> PyonirAuthUser | None:
        """Pyonir queries the file system for user account based on the provided credentials"""
        from pathlib import Path
        # directory path to query a user profile from file system
        model_file_name = getattr(self.USER_MODEL, '_file_name', 'auth.json')
        user_dir = getattr(self.USER_MODEL, '__table_name__', 'auth_users')
        user_account_path = Path(self.pyonir_app.datastore_dirpath, user_dir, user_id, model_file_name)
        user_account = self.USER_MODEL.from_file(user_account_path, app_ctx=self.pyonir_app.app_ctx) if user_account_path.exists() else None
        return user_account

    async def create_user(self, request: PyonirASGIRequest) -> PyonirAuthUser | None:
        """Creates a user instance"""
        from .security import generate_user_id
        creds = request.security.basic_credentials
        email, password = creds.email, creds.password
        existing_user = self.get_by_email(creds.email)
        if existing_user: return None

        secure_password = request.security.password_service.hash(password)
        uid = generate_user_id(email=email, secret=self.pyonir_app.salt)
        user_name = email.split('@')[0]
        new_usr_acct: PyonirAuthUser = self.USER_MODEL(uid=uid, email=email, password=secure_password,
                                                       username=user_name)
        app_db: PyonirDatabaseService = self.pyonir_app.data_services
        app_db.save_to_file_system(new_usr_acct, update=True)
        eusr = PyonirAuthUser.from_file(new_usr_acct.file_path, app_ctx=self.pyonir_app.app_ctx)
        return new_usr_acct
