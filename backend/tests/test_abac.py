import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.abac import AbacEngine
from database import SEED_POLICIES


def test_condition_operators():
    db = MagicMock()
    engine = AbacEngine(db)
    ctx = {
        "user": {
            "role": "GUEST",
            "isActive": True,
            "clearanceLevel": 1,
            "location": "remote",
        },
        "env": {"currentTime": {"hour": 20, "isWeekend": False}},
    }

    assert engine._evaluate_condition({"op": "eq", "left": "$.user.role", "right": "GUEST"}, ctx)
    assert engine._evaluate_condition({"op": "neq", "left": "$.user.role", "right": "ADMIN"}, ctx)
    assert engine._evaluate_condition({"op": "lt", "left": "$.user.clearanceLevel", "right": 2}, ctx)
    assert engine._evaluate_condition(
        {
            "op": "and",
            "operands": [
                {"op": "eq", "left": "$.user.location", "right": "remote"},
                {"op": "gte", "left": "$.env.currentTime.hour", "right": 18},
            ],
        },
        ctx,
    )
    assert engine._evaluate_condition(
        {"op": "not", "operand": {"op": "eq", "left": "$.user.isActive", "right": True}},
        ctx,
    ) is False


def test_mcp_policy_allows_only_managers_and_admins():
    policies = [
        SimpleNamespace(**policy)
        for policy in SEED_POLICIES
        if policy["target"].get("action") == "mcp_access"
    ]
    db = MagicMock()
    db.scalars.return_value.all.return_value = policies
    engine = AbacEngine(db)
    environment = {"currentTime": {"hour": 12, "isWeekend": False}}

    def user_with_role(role: str):
        return SimpleNamespace(
            id=1,
            to_abac_dict=lambda: {
                "role": role,
                "isActive": True,
                "clearanceLevel": 5,
                "location": "office",
            },
        )

    employee = engine.evaluate_access(
        user_with_role("user"),
        "mcp_access",
        environment,
        write_audit=False,
    )
    manager = engine.evaluate_access(
        user_with_role("manager"),
        "mcp_access",
        environment,
        write_audit=False,
    )
    admin = engine.evaluate_access(
        user_with_role("admin"),
        "mcp_access",
        environment,
        write_audit=False,
    )

    assert employee.allowed is False
    assert "только менеджерам и администраторам" in employee.reason
    assert manager.allowed is True
    assert admin.allowed is True


if __name__ == "__main__":
    test_condition_operators()
    print("ABAC unit tests passed")
