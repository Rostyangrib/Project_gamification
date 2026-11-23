import enum

from database import Policy


class PolicyEffect(str, enum.Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"


__all__ = ["Policy", "PolicyEffect"]
