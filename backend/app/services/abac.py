from datetime import datetime
import os
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.policy import Policy, PolicyEffect
from app.models.user import User


def _default_abac_timezone() -> str:
    return (os.getenv("ABAC_TIMEZONE") or os.getenv("TZ") or "Europe/Moscow").strip()


class AbacDecision:
    def __init__(self, allowed: bool, reason: str, policy_name: str | None = None):
        self.allowed = allowed
        self.reason = reason
        self.policy_name = policy_name


class AbacEngine:
    def __init__(self, db: Session):
        self.db = db

    def build_environment(self, tz_name: str | None = None) -> dict[str, Any]:
        resolved_tz = tz_name or _default_abac_timezone()
        try:
            zone = ZoneInfo(resolved_tz)
        except ZoneInfoNotFoundError:
            resolved_tz = "UTC"
            zone = ZoneInfo("UTC")
        now = datetime.now(zone)
        return {
            "currentTime": {
                "hour": now.hour,
                "minute": now.minute,
                "dayOfWeek": now.weekday(),
                "isWeekend": now.weekday() >= 5,
                "iso": now.isoformat(),
            },
            "timezone": resolved_tz,
        }

    def evaluate_access(
        self,
        user: User,
        action: str,
        environment: dict[str, Any] | None = None,
        *,
        write_audit: bool = True,
    ) -> AbacDecision:
        env = environment or self.build_environment()
        context = {"user": user.to_abac_dict(), "env": env, "action": action}

        policies = self.db.scalars(
            select(Policy)
            .where(Policy.is_active.is_(True))
            .order_by(Policy.priority.desc(), Policy.id.asc())
        ).all()

        matching = [p for p in policies if self._target_matches(p.target, action)]
        decision = AbacDecision(False, "Доступ запрещён: не найдено подходящей политики")

        for policy in matching:
            if self._evaluate_condition(policy.condition, context):
                allowed = policy.effect == PolicyEffect.ALLOW
                reason = policy.reason or (
                    "Доступ разрешён" if allowed else "Доступ запрещён политикой"
                )
                decision = AbacDecision(allowed, reason, policy.name)
                break

        if write_audit:
            self._write_audit(user.id, action, decision)

        return decision

    def _target_matches(self, target: dict, action: str) -> bool:
        if not isinstance(target, dict):
            return False
        target_action = target.get("action")
        if target_action is None:
            return True
        if isinstance(target_action, list):
            return action in target_action
        return target_action == action

    def _resolve_path(self, path: str, context: dict) -> Any:
        if not path.startswith("$."):
            return path
        parts = path[2:].split(".")
        current: Any = context
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None
        return current

    def _evaluate_condition(self, condition: dict, context: dict) -> bool:
        if not isinstance(condition, dict):
            return False
        op = condition.get("op")
        if op is None:
            return True

        if op == "and":
            operands = condition.get("operands")
            return isinstance(operands, list) and all(self._evaluate_condition(c, context) for c in operands)
        if op == "or":
            operands = condition.get("operands")
            return isinstance(operands, list) and any(self._evaluate_condition(c, context) for c in operands)
        if op == "not":
            operand = condition.get("operand")
            return isinstance(operand, dict) and not self._evaluate_condition(operand, context)

        left = condition.get("left")
        right = condition.get("right")
        left_val = self._resolve_path(left, context) if isinstance(left, str) and left.startswith("$.") else left
        right_val = (
            self._resolve_path(right, context) if isinstance(right, str) and right.startswith("$.") else right
        )

        if op == "eq":
            return left_val == right_val
        if op == "neq":
            return left_val != right_val
        try:
            if op == "gt":
                return left_val is not None and right_val is not None and left_val > right_val
            if op == "gte":
                return left_val is not None and right_val is not None and left_val >= right_val
            if op == "lt":
                return left_val is not None and right_val is not None and left_val < right_val
            if op == "lte":
                return left_val is not None and right_val is not None and left_val <= right_val
            if op == "in":
                return isinstance(right_val, (list, tuple, set)) and left_val in right_val
            if op == "between":
                if not isinstance(right_val, (list, tuple)) or len(right_val) != 2:
                    return False
                low, high = right_val
                return left_val is not None and low <= left_val <= high
        except TypeError:
            return False

        return False

    def _write_audit(self, user_id: int, action: str, decision: AbacDecision) -> None:
        log = AuditLog(
            user_id=user_id,
            action=action,
            result="ALLOW" if decision.allowed else "DENY",
            reason=decision.reason,
        )
        self.db.add(log)
        self.db.commit()
