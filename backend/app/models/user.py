import enum

from database import User


class UserRole(str, enum.Enum):
    """Роли общей таблицы users в формате платформы геймификации."""

    ADMIN = "admin"
    MANAGER = "manager"
    EMPLOYEE = "user"
    GUEST = "guest"


class Department(str, enum.Enum):
    IT = "IT"
    FINANCE = "FINANCE"
    HR = "HR"
    PUBLIC = "PUBLIC"


class UserLocation(str, enum.Enum):
    OFFICE = "office"
    REMOTE = "remote"
    VPN = "vpn"


__all__ = ["Department", "User", "UserLocation", "UserRole"]
