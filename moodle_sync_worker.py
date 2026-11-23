"""Periodic Moodle cache worker. Configure with MOODLE_SYNC_INTERVAL_SECONDS."""
import os
import time

from db import SessionLocal
from hr_moodle_sync import sync_moodle_analytics


def main() -> None:
    interval = max(300, int(os.getenv("MOODLE_SYNC_INTERVAL_SECONDS", "3600")))
    while True:
        with SessionLocal() as db:
            result = sync_moodle_analytics(db)
            print(f"Moodle HR sync: {result}", flush=True)
        time.sleep(interval)


if __name__ == "__main__":
    main()
