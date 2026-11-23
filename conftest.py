"""Set test-only environment variables before pytest imports application modules.

Some tests live outside ``pytests/`` and import the database engine during
collection.  Keeping these settings at the repository root prevents those
modules from ever binding to the development database.
"""

import os


os.environ["TESTING"] = "true"
os.environ.setdefault("TASK_CREATION_MODE", "ai")
