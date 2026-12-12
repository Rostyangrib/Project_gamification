import os

from dotenv import load_dotenv

load_dotenv()

if os.environ.get("INIT_DB", "false").lower() == "true":
    from database import init_db

    init_db()

os.execvp(
    "uvicorn",
    [
        "uvicorn",
        "main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
        *(["--reload"] if os.environ.get("DEV_RELOAD") == "true" else ["--workers", "2"]),
        "--proxy-headers",
        "--forwarded-allow-ips",
        os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1,172.30.71.1"),
    ],
)
