import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

from fastapi import HTTPException, Request

T = TypeVar("T")


async def _wait_for_disconnect(request: Request) -> None:
    while (await request.receive())["type"] != "http.disconnect":
        continue


async def run_until_disconnect(
    request: Request, operation: Coroutine[Any, Any, T]
) -> T:
    work = asyncio.create_task(operation)
    disconnect = asyncio.create_task(_wait_for_disconnect(request))
    tasks = (work, disconnect)
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        if work in done:
            return work.result()
        disconnect.result()
        raise HTTPException(status_code=499, detail="Client closed request")
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
