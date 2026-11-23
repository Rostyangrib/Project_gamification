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
    tasks = db.execute(text("SELECT id, title, user_id, competition_id FROM tasks;")).fetchall()
    print(f"TOTAL TASKS IN DB: {len(tasks)}")
    for t in tasks:
        print(" ", t)
finally:
    db.close()
