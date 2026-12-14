"""Pydantic v2 схемы для Модуля 3 (Карты развития / траектории адаптации)."""
from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints, model_validator

PlanStatusLiteral = Literal["draft", "active", "completed", "archived"]
PlanPhaseLiteral = Literal["documents", "theory", "practice", "mentorship"]
PlanItemTypeLiteral = Literal["document", "moodle_course", "project_task", "experience"]
PlanItemStatusLiteral = Literal["pending", "in_progress", "completed", "skipped"]


class RoadmapTaskAssessmentSelection(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
    token: str = Field(min_length=1, max_length=200000)
    points: int = Field(ge=1, le=100, strict=True)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class RoadmapItemInput(BaseModel):
    phase: Optional[PlanPhaseLiteral] = None
    order_index: Optional[int] = Field(default=None, ge=0)
    competency_id: Optional[int] = Field(default=None, ge=1)
    competency_name: str = Field(default="", max_length=200)
    criterion_id: Optional[int] = Field(default=None, ge=1)
    extra_criterion_ids: list[int] = Field(default_factory=list)
    item_type: PlanItemTypeLiteral = "project_task"
    title: str = Field(..., min_length=1, max_length=255)
    description: str = ""
    is_mandatory: bool = True
    is_optional_competency: bool = False
    points: int = Field(default=0, ge=0)
    status: PlanItemStatusLiteral = "pending"
    planned_start_at: date
    due_date: date
    moodle_course_id: Optional[int] = Field(default=None, ge=1)
    moodle_course_name: Optional[str] = Field(default=None, max_length=500)
    mentor_id: Optional[int] = Field(default=None, ge=1)
    notes: str = ""
    create_task: bool = True
    assessment: Optional[RoadmapTaskAssessmentSelection] = None

    @model_validator(mode="after")
    def validate_item(self) -> "RoadmapItemInput":
        if not self.title.strip():
            raise ValueError("Название шага обязательно")
        if self.due_date < self.planned_start_at:
            raise ValueError("Дедлайн шага не может быть раньше даты начала")
        return self


class RoadmapPreviewRequest(BaseModel):
    user_id: int = Field(..., ge=1)
    target_role_id: int = Field(..., ge=1)
    start_date: Optional[date] = None
    include_optional_competencies: bool = False
    selected_optional_criterion_ids: Optional[list[int]] = None


class RoadmapCreateRequest(BaseModel):
    user_id: int = Field(..., ge=1)
    target_role_id: int = Field(..., ge=1)
    title: Optional[str] = Field(default=None, max_length=255)
    start_date: Optional[date] = None
    include_optional_competencies: bool = False
    selected_optional_criterion_ids: Optional[list[int]] = None
    notes: str = ""
    items: Optional[list[RoadmapItemInput]] = None


class RoadmapUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    start_date: Optional[date] = None
    target_date: Optional[date] = None
    notes: Optional[str] = None
    include_optional_competencies: Optional[bool] = None
    selected_optional_criterion_ids: Optional[list[int]] = None
    regenerate: bool = False
    items: Optional[list[RoadmapItemInput]] = None

    @model_validator(mode="after")
    def validate_update(self) -> "RoadmapUpdateRequest":
        if self.title is not None and not self.title.strip():
            raise ValueError("Название карты развития обязательно")
        return self


class RoadmapActivateRequest(BaseModel):
    create_tasks: bool = True
    enrol_moodle: bool = True
    assign_to_role: bool = True
    send_email: bool = True
    task_assessments: dict[int, RoadmapTaskAssessmentSelection] = Field(default_factory=dict)


class RoadmapItemPatchRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    planned_start_at: Optional[date] = None
    due_date: Optional[date] = None
    mentor_id: Optional[int] = Field(default=None, ge=1)
    notes: Optional[str] = None
    status: Optional[PlanItemStatusLiteral] = None
    assessment: Optional[RoadmapTaskAssessmentSelection] = None

    @model_validator(mode="after")
    def validate_patch(self) -> "RoadmapItemPatchRequest":
        if self.title is not None and not self.title.strip():
            raise ValueError("Название шага обязательно")
        if self.planned_start_at and self.due_date and self.due_date < self.planned_start_at:
            raise ValueError("Дедлайн шага не может быть раньше даты начала")
        return self
