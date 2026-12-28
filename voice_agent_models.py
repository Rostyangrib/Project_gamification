from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text, text as sql_text
from sqlalchemy.orm import relationship

from database import Base


class AgentChat(Base):
    """Сессия чата голосового/текстового агента (привязана к конкретному пользователю)."""

    __tablename__ = "agent_chats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False, default="Новый чат", server_default="Новый чат")
    is_pinned = Column(Boolean, nullable=False, default=False, server_default=sql_text("false"))
    context_json = Column(JSON, nullable=False, default=dict)
    pending_action_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sql_text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=sql_text("CURRENT_TIMESTAMP"),
        onupdate=sql_text("CURRENT_TIMESTAMP"),
        index=True,
    )

    messages = relationship(
        "AgentMessage",
        back_populates="chat",
        cascade="all, delete-orphan",
        order_by="AgentMessage.id",
    )


class AgentMessage(Base):
    """Сообщение в чате агента с метаданными намерения и ссылками на изменённые страницы."""

    __tablename__ = "agent_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(Integer, ForeignKey("agent_chats.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(16), nullable=False)  # "user" | "assistant"
    content = Column(Text, nullable=False)
    intent = Column(String(64), nullable=True, index=True)
    confidence = Column(Float, nullable=True)
    links_json = Column(JSON, nullable=False, default=list)
    payload_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sql_text("CURRENT_TIMESTAMP"))

    chat = relationship("AgentChat", back_populates="messages")


class AgentActionLog(Base):
    """Журнал выполненных мутаций и рассылок для аудита и идемпотентности."""

    __tablename__ = "agent_action_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    chat_id = Column(Integer, ForeignKey("agent_chats.id", ondelete="SET NULL"), nullable=True, index=True)
    idempotency_key = Column(String(128), nullable=False, unique=True, index=True)
    intent = Column(String(64), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="succeeded", server_default="succeeded")
    result_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sql_text("CURRENT_TIMESTAMP"))


class AgentIntentExample(Base):
    """Пользовательские/админские примеры промптов для дообучения классификатора намерений."""

    __tablename__ = "agent_intent_examples"

    id = Column(Integer, primary_key=True, autoincrement=True)
    intent = Column(String(64), nullable=False, index=True)
    text = Column(Text, nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=sql_text("CURRENT_TIMESTAMP"))
