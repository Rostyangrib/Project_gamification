import os
from typing import Any


def agent_runtime_settings() -> dict[str, Any]:
    """Keep inference threads within the deployment's CPU allocation."""
    options: dict[str, int] = {}
    threads = os.getenv("OLLAMA_NUM_THREADS", "").strip()
    if threads:
        count = int(threads)
        if count < 1:
            raise ValueError("OLLAMA_NUM_THREADS must be a positive integer")
        options["num_thread"] = count
    return {
        "chat_options": options,
        "keep_alive": os.getenv("OLLAMA_KEEP_ALIVE", "30m"),
    }
