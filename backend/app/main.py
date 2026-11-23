from fastapi import FastAPI

from app.routers import auth, chat, manager


def include_abac_routers(app: FastAPI) -> None:
    """Подключает ABAC/Moodle API к единственному FastAPI-приложению."""

    app.include_router(auth.router)
    app.include_router(chat.router)
    app.include_router(manager.router)
