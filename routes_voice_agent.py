"""FastAPI-роуты для голосового/текстового агента и дообучения намерений."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from db import get_db
from dependencies import get_current_user, require_management_or_hr
from ml.voice_intent_classifier import get_voice_intent_classifier
from voice_agent_models import AgentChat, AgentIntentExample, AgentMessage
from voice_agent_service import (
    MAX_CHATS_PER_USER,
    confirm_or_cancel_pending,
    create_user_chat,
    delete_user_chat,
    get_empty_chat_suggestions,
    get_user_chat,
    list_user_chats,
    process_user_message,
    retrain_classifier_from_db,
    update_user_chat,
)

router = APIRouter(prefix="/api/voice-agent", tags=["voice-agent"])


class ChatCreateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)


class ChatUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    is_pinned: Optional[bool] = None


class MessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class ConfirmActionRequest(BaseModel):
    action: Literal["confirm", "cancel"]
    idempotency_key: Optional[str] = Field(default=None, max_length=128)


class IntentExampleCreateRequest(BaseModel):
    intent: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=2, max_length=500)


class AgentMessageOut(BaseModel):
    id: int
    role: str
    content: str
    intent: Optional[str] = None
    confidence: Optional[float] = None
    links: list[dict[str, str]] = Field(default_factory=list)
    payload: Optional[dict[str, Any]] = None
    created_at: datetime


class AgentChatSummaryOut(BaseModel):
    id: int
    title: str
    is_pinned: bool
    has_pending_action: bool
    created_at: datetime
    updated_at: datetime


class AgentChatDetailOut(AgentChatSummaryOut):
    pending_action: Optional[dict[str, Any]] = None
    messages: list[AgentMessageOut] = Field(default_factory=list)


class SendMessageOut(BaseModel):
    chat: AgentChatSummaryOut
    pending_action: Optional[dict[str, Any]] = None
    user_message: AgentMessageOut
    assistant_message: AgentMessageOut


class ConfirmActionOut(BaseModel):
    chat: AgentChatSummaryOut
    pending_action: Optional[dict[str, Any]] = None
    assistant_message: AgentMessageOut


class SuggestionOut(BaseModel):
    text: str
    source: Literal["history", "intent"]


def _serialize_message(msg: AgentMessage) -> AgentMessageOut:
    return AgentMessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        intent=msg.intent,
        confidence=msg.confidence,
        links=list(msg.links_json or []),
        payload=msg.payload_json,
        created_at=msg.created_at,
    )


def _serialize_chat_summary(chat: AgentChat) -> AgentChatSummaryOut:
    return AgentChatSummaryOut(
        id=chat.id,
        title=chat.title,
        is_pinned=bool(chat.is_pinned),
        has_pending_action=bool(chat.pending_action_json),
        created_at=chat.created_at,
        updated_at=chat.updated_at,
    )


def _serialize_chat_detail(chat: AgentChat) -> AgentChatDetailOut:
    return AgentChatDetailOut(
        id=chat.id,
        title=chat.title,
        is_pinned=bool(chat.is_pinned),
        has_pending_action=bool(chat.pending_action_json),
        pending_action=chat.pending_action_json,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        messages=[_serialize_message(m) for m in (chat.messages or [])],
    )


@router.get("/chats", response_model=dict[str, Any])
def list_chats(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chats = list_user_chats(db, current_user["user"])
    return {
        "max_chats": MAX_CHATS_PER_USER,
        "chats": [_serialize_chat_summary(c).model_dump() for c in chats],
    }


@router.post("/chats", response_model=AgentChatDetailOut, status_code=status.HTTP_201_CREATED)
def create_chat(
    body: ChatCreateRequest = ChatCreateRequest(),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = create_user_chat(db, current_user["user"], title=body.title)
    return _serialize_chat_detail(chat)


@router.get("/chats/{chat_id}", response_model=AgentChatDetailOut)
def get_chat(
    chat_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = get_user_chat(db, current_user["user"], chat_id)
    return _serialize_chat_detail(chat)


@router.patch("/chats/{chat_id}", response_model=AgentChatSummaryOut)
def patch_chat(
    chat_id: int,
    body: ChatUpdateRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = update_user_chat(
        db,
        current_user["user"],
        chat_id,
        title=body.title,
        is_pinned=body.is_pinned,
    )
    return _serialize_chat_summary(chat)


@router.delete("/chats/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_chat(
    chat_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delete_user_chat(db, current_user["user"], chat_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/chats/{chat_id}/messages", response_model=SendMessageOut)
def post_message(
    chat_id: int,
    body: MessageCreateRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = get_user_chat(db, current_user["user"], chat_id)
    user_msg, assistant_msg, updated_chat = process_user_message(
        db, current_user["user"], chat, body.content
    )
    return SendMessageOut(
        chat=_serialize_chat_summary(updated_chat),
        pending_action=updated_chat.pending_action_json,
        user_message=_serialize_message(user_msg),
        assistant_message=_serialize_message(assistant_msg),
    )


@router.post("/chats/{chat_id}/confirm", response_model=ConfirmActionOut)
def confirm_pending(
    chat_id: int,
    body: ConfirmActionRequest,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    chat = get_user_chat(db, current_user["user"], chat_id)
    assistant_msg, updated_chat = confirm_or_cancel_pending(
        db,
        current_user["user"],
        chat,
        action=body.action,
        idempotency_key=body.idempotency_key,
    )
    return ConfirmActionOut(
        chat=_serialize_chat_summary(updated_chat),
        pending_action=updated_chat.pending_action_json,
        assistant_message=_serialize_message(assistant_msg),
    )


@router.get("/suggestions", response_model=list[SuggestionOut])
def get_suggestions(
    limit: int = Query(default=3, ge=1, le=5),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return [SuggestionOut(**item) for item in get_empty_chat_suggestions(db, current_user["user"], limit=limit)]


@router.get("/intents", response_model=dict[str, Any])
def list_intents(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    del current_user
    classifier = get_voice_intent_classifier()
    classifier.ensure_trained([(r.intent, r.text) for r in db.query(AgentIntentExample).all()])
    return {
        "stats": classifier.stats,
        "intents": classifier.list_intents(),
    }


@router.post("/intents/examples", response_model=dict[str, Any], status_code=status.HTTP_201_CREATED)
def add_intent_example_and_retrain(
    body: IntentExampleCreateRequest,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    classifier = get_voice_intent_classifier()
    if body.intent not in classifier.known_intents():
        raise HTTPException(
            status_code=400,
            detail=f"Неизвестное намерение '{body.intent}'. Доступные: {', '.join(classifier.known_intents())}",
        )
    example = AgentIntentExample(
        intent=body.intent,
        text=body.text.strip(),
        created_by_id=current_user["user"].id,
    )
    db.add(example)
    db.commit()
    metrics = retrain_classifier_from_db(db, evaluate=True)
    return {
        "example_id": example.id,
        "intent": example.intent,
        "text": example.text,
        "metrics": metrics,
    }
