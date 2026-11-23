from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.dependencies import get_current_user
from app.core.security import decode_access_token
from app.database import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthCheckResponse,
    CheckAccessRequest,
    LoginRequest,
    RegisterRequest,
    UserResponse,
)
from app.services.auth import AuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])
platform_bearer = HTTPBearer(auto_error=False)


def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=settings.jwt_expire_minutes * 60,
        secure=False,
    )


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(data: RegisterRequest, db: Session = Depends(get_db)) -> User:
    return AuthService(db).register(data)


@router.post("/login", response_model=UserResponse)
def login(data: LoginRequest, response: Response, db: Session = Depends(get_db)) -> User:
    user, token = AuthService(db).authenticate(data.email, data.password)
    _set_auth_cookie(response, token)
    return user


@router.post("/sso", response_model=UserResponse)
def sso(
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(platform_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Exchange a valid gamification session for ABAC-approved MCP access."""

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется авторизация на платформе геймификации",
        )

    payload = decode_access_token(credentials.credentials)
    if not payload or "sub" not in payload or "role" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Сессия платформы недействительна или истекла",
        )

    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Сессия платформы недействительна",
        ) from exc

    user = db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Пользователь платформы не найден",
        )

    token = AuthService(db).authorize_mcp(user)
    _set_auth_cookie(response, token)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    response.delete_cookie(key=settings.cookie_name)


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/check", response_model=AuthCheckResponse)
def check_access(data: CheckAccessRequest, db: Session = Depends(get_db)) -> AuthCheckResponse:
    allowed, reason = AuthService(db).check_access(data.email)
    return AuthCheckResponse(allowed=allowed, reason=reason)
