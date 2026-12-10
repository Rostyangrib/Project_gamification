from typing import Any

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    service_id: int = Field(ge=1, description="ID сохранённого Moodle-сервиса")

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Сообщение не может быть пустым")
        return cleaned


class ChatResponse(BaseModel):
    result: Any
    tools_used: list[str] = Field(default_factory=list)
