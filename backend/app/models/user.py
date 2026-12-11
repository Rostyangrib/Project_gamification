import enum

from database import User


class UserRole(str, enum.Enum):
    """Роли общей таблицы users в формате платформы геймификации."""

    ADMIN = "admin"
    HR = "hr"
    MANAGER = "manager"
    EMPLOYEE = "user"
    GUEST = "guest"


class UserLocation(str, enum.Enum):
    OFFICE = "office"
    REMOTE = "remote"
    VPN = "vpn"


__all__ = ["User", "UserLocation", "UserRole"]
