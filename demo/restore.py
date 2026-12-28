"""Load the sanitized snapshot into an empty, dedicated demo database."""

from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import sys

from sqlalchemy import inspect, text

from auth import get_password_hash
from database import Base, SEED_POLICIES, SEED_USERS
from db import engine
import moodle_activity  # noqa: F401 — registers the activity table in Base.metadata
import voice_agent_models  # noqa: F401 — registers voice agent tables in Base.metadata


def insert_rows(connection, table, rows):
    if not rows:
        return

    quote = connection.dialect.identifier_preparer.quote
    table_name = quote(table.name)
    columns = ", ".join(quote(table.c[key].name) for key in rows[0])
    connection.execute(
        text(
            f"INSERT INTO {table_name} ({columns}) "
            f"SELECT {columns} FROM jsonb_populate_recordset(NULL::{table_name}, CAST(:rows AS jsonb))"
        ),
        {"rows": json.dumps(rows)},
    )
    if "id" in table.c and table.c.id.primary_key:
        connection.execute(
            text(f"SELECT setval(pg_get_serial_sequence(:table_name, 'id'), max(id), true) FROM {table_name}"),
            {"table_name": table.name},
        )


def restore_snapshot():
    if engine.url.database != "game_industry_demo":
        raise RuntimeError("The snapshot requires the game_industry_demo database")

    tables = Base.metadata.tables
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(20811213)"))
        if inspect(connection).has_table("users"):
            Base.metadata.create_all(connection)
            return

        Base.metadata.create_all(connection)
        snapshot = json.loads(Path(__file__).with_name("snapshot.json").read_text(encoding="utf-8"))
        demo_identities = {user["username"]: user for user in SEED_USERS}
        demo_password_hash = get_password_hash("Moodle123!")
        managers = {}

        for name, rows in snapshot.items():
            if name in {"departments", "users"}:
                # Insert both sets of records before restoring their circular manager references.
                managers[name] = {}
                for row in rows:
                    manager_id = row.pop("manager_id")
                    if manager_id is not None:
                        managers[name][row["id"]] = manager_id

            if name == "users":
                for index, row in enumerate(rows):
                    identity = demo_identities[row["username"]]
                    rows[index] = {
                        **identity,
                        **row,
                        "name": f"{identity['first_name']} {identity['last_name']}",
                        "password_hash": demo_password_hash,
                    }

            insert_rows(connection, tables[name], rows)

        for name, references in managers.items():
            table = tables[name]
            for record_id, manager_id in references.items():
                connection.execute(table.update().where(table.c.id == record_id).values(manager_id=manager_id))

        connection.execute(tables["policies"].insert(), SEED_POLICIES)


if __name__ == "__main__":
    restore_snapshot()
    os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))
    os.execv(sys.executable, [sys.executable, "/app/production-start.py"])
