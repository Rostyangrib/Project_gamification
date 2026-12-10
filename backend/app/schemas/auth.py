from pydantic import BaseModel, EmailStr, Field, field_serializer, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=72)
    name: str = Field(min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Имя не может быть пустым")
        return cleaned


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class CheckAccessRequest(BaseModel):
    email: EmailStr


class UserResponse(BaseModel):
    id: int
    email: str
    name: str
    role: str
    department: str
    clearance_level: int
    location: str
    is_active: bool
    moodle_id: int | None = None

    @field_serializer("role")
    def serialize_role(self, role: str) -> str:
        # Keep the public MCP API compatible with the original dev-auth-mcp
        # frontend. The shared database itself stores normalized lowercase roles.
        return role.upper()

    model_config = {"from_attributes": True}


class AuthCheckResponse(BaseModel):
    allowed: bool
    reason: str
