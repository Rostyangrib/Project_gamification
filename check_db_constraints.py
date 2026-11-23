import os
os.environ["DB_PORT"] = "5433"
os.environ["DB_HOST"] = "localhost"
os.environ["DB_USER"] = "postgres"
os.environ["DB_PASSWORD"] = "71856"
os.environ["DB_NAME"] = "postgres"

from db import SessionLocal
from sqlalchemy import text

db = SessionLocal()
try:
    constraints = db.execute(text("""
        SELECT conname, pg_get_constraintdef(c.oid)
        FROM pg_constraint c
        WHERE conrelid = 'tasks'::regclass;
    """)).fetchall()
    print("CONSTRAINTS ON TASKS:")
    for c in constraints:
        print(" ", c[0], ":", c[1])

    triggers = db.execute(text("""
        SELECT tgname, proname, prosrc
        FROM pg_trigger
        JOIN pg_proc ON pg_proc.oid = pg_trigger.tgfoid
        WHERE tgrelid = 'tasks'::regclass;
    """)).fetchall()
    print("TRIGGERS ON TASKS:")
    for t in triggers:
        print(" ", t[0], ":", t[1], ":", t[2])
finally:
    db.close()
