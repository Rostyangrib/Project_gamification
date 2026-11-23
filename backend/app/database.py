"""Единая SQLAlchemy-конфигурация всего web-бэкенда."""

from database import Base
from db import SessionLocal, engine, get_db

__all__ = ["Base", "SessionLocal", "engine", "get_db"]
