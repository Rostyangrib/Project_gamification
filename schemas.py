import re
from datetime import datetime
from pydantic import BaseModel, EmailStr, ConfigDict, Field, field_validator
from typing import Optional, List

_SITE_USERNAME_RE = re.compile(r"^[a-z0-9_.@-]+$")


class UserCreate(BaseModel):
    first_name: str
    last_name: str
    username: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=72)
    role: Optional[str] = None
    department_id: Optional[int] = None
    position: Optional[str] = Field(default=None, max_length=120)
    manager_id: Optional[int] = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Имя пользователя обязательно")
        if not _SITE_USERNAME_RE.fullmatch(s):
            raise ValueError(
                "Имя пользователя: только строчные латинские буквы, цифры и символы _ - . @"
            )
        return s

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    first_name: str
    last_name: str
    username: str
    email: str
    role: Optional[str] = None
    department_id: Optional[int] = None
    department: Optional[str] = None
    position: Optional[str] = None
    manager_id: Optional[int] = None
    current_competition_id: Optional[int] = None
    moodle_id: Optional[int] = None

class UserLeaderboard(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: Optional[int] = None
    first_name: str
    last_name: str
    score: int
    role: Optional[str] = 'user'

class MoodleCourseResponse(BaseModel):
    id: int
    fullname: str
    shortname: str


class MoodleEnrolRequest(BaseModel):
    user_id: int
    course_id: int


class MoodleCourseCompletionResponse(BaseModel):
    """Сводка по core_completion_get_course_completion_status (Moodle)."""

    completion_percent: float
    completed_criteria: int
    total_criteria: int
    moodle_completed: bool
    course_id: int
    moodle_user_id: int


class UserUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[EmailStr] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=72)
    role: Optional[str] = None
    department_id: Optional[int] = None
    position: Optional[str] = Field(default=None, max_length=120)
    manager_id: Optional[int] = None


class CompanySettingsUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    industry: str = Field(default="", max_length=160)


class CompanySettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int = 1
    name: str
    industry: str


class DepartmentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    manager_id: Optional[int] = None


class DepartmentUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    manager_id: Optional[int] = None


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    manager_id: Optional[int] = None
    manager_name: Optional[str] = None
    employees_count: int = 0

class TaskStatusCreate(BaseModel):
    code: str
    name: str

class TaskStatusUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None

class TaskStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str

class TagCreate(BaseModel):
    name: str

class TagUpdate(BaseModel):
    name: Optional[str] = None

class TagResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str

class TaskTagCreate(BaseModel):
    task_id: int
    tag_id: int

class TaskCreate(BaseModel):
    status_id: int
    title: str
    description: Optional[str] = None
    ai_analysis_metadata: Optional[dict] = None
    estimated_points: Optional[int] = 0
    due_date: Optional[datetime] = None
    competition_id: Optional[int] = None

class TaskUpdate(BaseModel):
    status_id: Optional[int] = None
    title: Optional[str] = None
    description: Optional[str] = None
    ai_analysis_metadata: Optional[dict] = None
    estimated_points: Optional[int] = None
    due_date: Optional[datetime] = None
    completed_at: Optional[datetime] = None

class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    status_id: int
    title: str
    description: Optional[str]
    ai_analysis_metadata: Optional[dict]
    estimated_points: int
    points_adjustment_reason: Optional[str] = None
    awarded_points: int
    due_date: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    competition_id: Optional[int] = None
    tags: List[TagResponse] = Field(default_factory=list)

class RewardTypeCreate(BaseModel):
    code: str
    name: str
    description: Optional[str] = None

class RewardTypeUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None

class RewardTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    description: Optional[str]

class RewardCreate(BaseModel):
    type_id: int
    points_amount: int
    reason: Optional[str] = None

class RewardUpdate(BaseModel):
    type_id: Optional[int] = None
    points_amount: Optional[int] = None
    reason: Optional[str] = None

class RewardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    type_id: int
    points_amount: int
    awarded_at: datetime
    reason: Optional[str]

class CompetitionCreate(BaseModel):
    title: str
    start_date: datetime
    end_date: datetime

class CompetitionUpdate(BaseModel):
    title: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None

class CompetitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    start_date: datetime
    end_date: datetime
    created_at: datetime
    updated_at: datetime

class CompetitionPendingTasksCount(BaseModel):
    competition_id: int
    pending_count: int

class Token(BaseModel):
    access_token: str
    token_type: str
    user: Optional[dict] = None

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class TaskTitleAndDate(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    title: str
    due_date: Optional[datetime] = None

class CompetitionDatesResponse(BaseModel):
    start_date: datetime
    end_date: datetime

class ParticipantCreate(BaseModel):
    competition_id: int
    user_id: int
    score: Optional[int] = 0

class ParticipantUpdate(BaseModel):
    score: Optional[int] = None

class ParticipantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    competition_id: int
    user_id: int
    score: int


class UserStatisticsResponse(BaseModel):
    total_competitions: int
    total_score: int
    completed_tasks_count: int
    wasted_tasks_count: int
    easy_tasks_count: int
    medium_tasks_count: int
    hard_tasks_count: int
    completed_with_tags_count: int
