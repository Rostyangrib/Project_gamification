import os
import re

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.external_service import ExternalService
from app.models.user import Department, User, UserLocation, UserRole
from app.schemas.auth import RegisterRequest
from app.services import moodle_client
from app.services.abac import AbacDecision, AbacEngine


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.abac = AbacEngine(db)

    @staticmethod
    def _split_name(name: str) -> tuple[str, str]:
        parts = name.strip().split(maxsplit=1)
        if not parts:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Имя не может быть пустым",
            )
        return parts[0], parts[1] if len(parts) > 1 else "-"

    def _unique_username(self, email: str) -> str:
        base = email.split("@", 1)[0].strip().lower()
        base = re.sub(r"[^a-z0-9_.-]", "_", base).strip("_.-") or "user"
        base = base[:90]
        candidate = base
        suffix = 2
        while self.db.scalar(select(User.id).where(User.username == candidate)) is not None:
            candidate = f"{base}_{suffix}"
            suffix += 1
        return candidate

    def _moodle_credentials(self) -> tuple[str, str] | None:
        if os.getenv("TESTING", "false").lower() == "true":
            return None
        url = settings.moodle_url.strip()
        token = settings.moodle_token.strip()
        if url and token:
            return url, token

        service = self.db.scalar(select(ExternalService).order_by(ExternalService.id))
        if not service:
            return None
        credential = (service.token or service.login or "").strip()
        if not credential:
            return None
        token = moodle_client.resolve_token(
            service.url,
            credential,
            service.password or "",
            service=service.service or "",
        )
        return service.url, token

    def register(self, data: RegisterRequest) -> User:
        existing = self.db.scalar(select(User).where(User.email == data.email))
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email уже зарегистрирован",
            )

        first_name, last_name = self._split_name(data.name)
        username = self._unique_username(str(data.email))
        moodle_id = None
        try:
            credentials = self._moodle_credentials()
            if credentials is not None:
                moodle_id = moodle_client.ensure_user(
                    *credentials,
                    username=username,
                    email=str(data.email),
                    password=data.password,
                    first_name=first_name,
                    last_name=last_name,
                )
        except moodle_client.MoodleClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Ошибка регистрации в Moodle: {exc}",
            ) from exc

        user = User(
            first_name=first_name,
            last_name=last_name,
            username=username,
            email=data.email,
            password_hash=hash_password(data.password),
            name=data.name.strip(),
            role=UserRole.EMPLOYEE,
            department=Department.IT,
            clearance_level=1,
            location=UserLocation.REMOTE,
            is_active=True,
            moodle_id=moodle_id,
        )
        try:
            self.db.add(user)
            self.db.commit()
            self.db.refresh(user)
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email или имя пользователя уже зарегистрированы",
            ) from exc
        return user

    def authenticate(self, email: str, password: str) -> tuple[User, str]:
        user = self.db.scalar(select(User).where(User.email == email))
        if not user or not verify_password(password, user.password_hash):
            if user:
                self.abac._write_audit(
                    user.id,
                    "login",
                    AbacDecision(False, "Неверный пароль"),
                )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Неверный email или пароль",
            )

        return user, self.authorize(user)

    def _assert_abac_access(self, user: User, action: str) -> None:
        decision = self.abac.evaluate_access(user, action)
        if not decision.allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"detail": "Вход запрещён", "reason": decision.reason},
            )

    def authorize(self, user: User) -> str:
        """Apply the common login ABAC rules to an authenticated user."""
        self._assert_abac_access(user, "login")
        return create_access_token(user.id, user.email)

    def authorize_mcp(self, user: User) -> str:
        """Apply common login rules and the MCP role policy."""
        self._assert_abac_access(user, "login")
        self._assert_abac_access(user, "mcp_access")
        return create_access_token(user.id, user.email)

    def check_access(self, email: str) -> tuple[bool, str]:
        user = self.db.scalar(select(User).where(User.email == email))
        if not user:
            return False, "Пользователь не найден"

        decision = self.abac.evaluate_access(user, "login", write_audit=False)
        return decision.allowed, decision.reason
