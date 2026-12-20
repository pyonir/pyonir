from __future__ import annotations
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from ..schemas import PyonirSchema
from ..schemas.column_types import index, unique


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


@dataclass(slots=True, frozen=True)
class PyonirRole:
    """Defines the permissions for each role."""

    name: str
    perms: frozenset[str] | list[str] = frozenset()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "perms": list(self.perms),
        }

    @classmethod
    def from_string(cls, role_name: str) -> "PyonirRole":
        """
        Create a Role instance from a string definition.

        Format: "RoleName:perm1,perm2,perm3"
        """
        name, _, permissions = role_name.partition(":")

        perms = frozenset(
            p.strip()
            for p in permissions.split(",")
            if p.strip()
        )

        return cls(name=name.strip(), perms=perms)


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
class PyonirAuthUser(PyonirSchema, file_name="account.json"):
    """Represents a user identity used by Pyonir's security system."""

    uid: index[str]
    email: unique[str] | None = None
    password: str | None = None
    username: str | None = None
    metadata: dict = field(default_factory=dict)
    auth_provider: AuthProvider | None = None

    def __post_init__(self):
        if not self.file_name(): return
        self.set_file_path(self.account_dirpath / self.file_name())

    @property
    def role(self) -> PyonirRole:
        _role = getattr(PyonirRoles,self.metadata.get('role',''), PyonirRoles.GUEST)
        return _role

    @property
    def account_dirpath(self) -> Path:
        """Relative path to user personal directory"""
        _path = self.pyonir_app.datastore_dirpath / self.table_name() / self.uid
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

