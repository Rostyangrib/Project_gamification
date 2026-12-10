"""Set test-only environment variables before pytest imports application modules.

Some tests import root application modules directly during collection. Keeping
these defaults at the repository root prevents binding to the production
database and ensures `backend/app` imports resolve consistently.
"""

import os
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

os.environ["TESTING"] = "true"
os.environ.setdefault("TASK_CREATION_MODE", "ai")
os.environ.setdefault("TASK_EVALUATION_MODE", "disabled")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest-only")
os.environ.setdefault("JWT_SECRET", os.environ["SECRET_KEY"])
os.environ.setdefault("DB_USER", "postgres")
os.environ.setdefault("DB_PASSWORD", "postgres")
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5432")
os.environ.setdefault("DB_NAME_TEST", "tests")
