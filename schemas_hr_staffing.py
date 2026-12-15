"""Pydantic v2 схемы для Модуля 2 (штатное расписание, карточки компетенций, профили сотрудников)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

GenderLiteral = Literal["male", "female"]
RuleModeLiteral = Literal["all_required", "mandatory_and_points"]
CriterionTypeLiteral = Literal["moodle_course", "project_task", "experience", "document"]
DocTypeLiteral = Literal["diploma", "certificate", "permit", "license", "other"]
VerificationStatusLiteral = Literal["pending", "verified", "rejected"]
CriterionStatusLiteral = Literal["not_started", "in_progress", "completed"]
TestTypeLiteral = Literal["psychological", "professional"]
TestAssignmentStatusLiteral = Literal["assigned", "in_progress", "completed", "overdue"]


class StaffingRoleCompetencyInput(BaseModel):
    competency_id: int = Field(..., ge=1)
    is_required: bool = True
    priority: int = Field(default=0, ge=0)


class StaffingRoleTestInput(BaseModel):
    test_id: int = Field(..., ge=1)
    is_required: bool = True
    min_score: Optional[float] = Field(default=None, ge=0, le=100)


class AssessmentTestCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    test_type: TestTypeLiteral = "psychological"
    description: str = ""
    passing_score: float = Field(default=70.0, ge=0, le=100)
    moodle_course_id: Optional[int] = Field(default=None, ge=1)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_title(self) -> "AssessmentTestCreate":
        if not self.title.strip():
            raise ValueError("Название теста обязательно")
        return self


class AssessmentTestUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    test_type: Optional[TestTypeLiteral] = None
    description: Optional[str] = None
    passing_score: Optional[float] = Field(default=None, ge=0, le=100)
    moodle_course_id: Optional[int] = Field(default=None, ge=1)
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def validate_title(self) -> "AssessmentTestUpdate":
        if self.title is not None and not self.title.strip():
            raise ValueError("Название теста обязательно")
        return self


class TestAssignRequest(BaseModel):
    user_ids: list[int] = Field(..., min_length=1)
    due_date: Optional[date] = None
    notes: str = ""
    enrol_moodle: bool = True


class TestAssignmentPatchRequest(BaseModel):
    status: Optional[TestAssignmentStatusLiteral] = None
    score: Optional[float] = Field(default=None, ge=0, le=100)
    due_date: Optional[date] = None
    notes: Optional[str] = None


class StaffingRoleCreate(BaseModel):
    department_id: Optional[int] = None
    title: str = Field(..., min_length=1, max_length=160)
    headcount: int = Field(default=1, ge=1)
    salary_min: Optional[int] = Field(default=None, ge=0)
    salary_max: Optional[int] = Field(default=None, ge=0)
    responsibilities: str = ""
    req_gender: Optional[GenderLiteral] = None
    req_age_min: Optional[int] = Field(default=None, ge=14, le=100)
    req_age_max: Optional[int] = Field(default=None, ge=14, le=100)
    req_experience_years: Optional[float] = Field(default=None, ge=0, le=80)
    req_education: Optional[str] = Field(default=None, max_length=120)
    extra_requirements: str = ""
    is_active: bool = True
    competencies: list[StaffingRoleCompetencyInput] = Field(default_factory=list)
    tests: list[StaffingRoleTestInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_ranges(self) -> "StaffingRoleCreate":
        if not self.title.strip():
            raise ValueError("Название должности обязательно")
        if self.salary_min is not None and self.salary_max is not None and self.salary_max < self.salary_min:
            raise ValueError("Максимальная зарплата не может быть меньше минимальной")
        if self.req_age_min is not None and self.req_age_max is not None and self.req_age_max < self.req_age_min:
            raise ValueError("Максимальный возраст не может быть меньше минимального")
        return self


class StaffingRoleUpdate(BaseModel):
    department_id: Optional[int] = None
    title: Optional[str] = Field(default=None, min_length=1, max_length=160)
    headcount: Optional[int] = Field(default=None, ge=1)
    salary_min: Optional[int] = Field(default=None, ge=0)
    salary_max: Optional[int] = Field(default=None, ge=0)
    responsibilities: Optional[str] = None
    req_gender: Optional[GenderLiteral] = None
    req_age_min: Optional[int] = Field(default=None, ge=14, le=100)
    req_age_max: Optional[int] = Field(default=None, ge=14, le=100)
    req_experience_years: Optional[float] = Field(default=None, ge=0, le=80)
    req_education: Optional[str] = Field(default=None, max_length=120)
    extra_requirements: Optional[str] = None
    is_active: Optional[bool] = None
    competencies: Optional[list[StaffingRoleCompetencyInput]] = None
    tests: Optional[list[StaffingRoleTestInput]] = None

    @model_validator(mode="after")
    def validate_ranges(self) -> "StaffingRoleUpdate":
        if self.title is not None and not self.title.strip():
            raise ValueError("Название должности обязательно")
        if self.salary_min is not None and self.salary_max is not None and self.salary_max < self.salary_min:
            raise ValueError("Максимальная зарплата не может быть меньше минимальной")
        if self.req_age_min is not None and self.req_age_max is not None and self.req_age_max < self.req_age_min:
            raise ValueError("Максимальный возраст не может быть меньше минимального")
        return self


class CompetencyCriterionInput(BaseModel):
    id: Optional[int] = Field(default=None, ge=1)
    criterion_type: CriterionTypeLiteral
    title: str = Field(..., min_length=1, max_length=255)
    description: str = ""
    is_mandatory: bool = True
    points: int = Field(default=0, ge=0)
    moodle_course_id: Optional[int] = Field(default=None, ge=1)
    moodle_course_name: Optional[str] = Field(default=None, max_length=500)
    required_months: Optional[int] = Field(default=None, ge=1, le=600)
    document_type_label: Optional[str] = Field(default=None, max_length=160)
    target_duration_days: Optional[int] = Field(default=None, ge=1, le=3650)
    order_index: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_title(self) -> "CompetencyCriterionInput":
        if not self.title.strip():
            raise ValueError("Название условия компетенции обязательно")
        return self


def _validate_competency_rules(
    rule_mode: str,
    min_optional_points: int,
    min_optional_count: int,
    criteria: list[CompetencyCriterionInput],
) -> None:
    if rule_mode != "mandatory_and_points":
        return
    optional = [c for c in criteria if not c.is_mandatory]
    optional_points_sum = sum(c.points for c in optional)
    if min_optional_points > optional_points_sum:
        raise ValueError(
            f"Порог баллов ({min_optional_points}) превышает сумму баллов дополнительных условий ({optional_points_sum})"
        )
    if min_optional_count > len(optional):
        raise ValueError(
            f"Минимум дополнительных условий ({min_optional_count}) превышает их количество ({len(optional)})"
        )


class CompetencyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    grade_label: str = Field(default="", max_length=80)
    category: str = Field(default="", max_length=80)
    description: str = ""
    rule_mode: RuleModeLiteral = "mandatory_and_points"
    min_optional_points: int = Field(default=0, ge=0)
    min_optional_count: int = Field(default=0, ge=0)
    skill_id: Optional[int] = None
    criteria: list[CompetencyCriterionInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_payload(self) -> "CompetencyCreate":
        if not self.name.strip():
            raise ValueError("Название компетенции обязательно")
        _validate_competency_rules(
            self.rule_mode, self.min_optional_points, self.min_optional_count, self.criteria
        )
        return self


class CompetencyUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    grade_label: Optional[str] = Field(default=None, max_length=80)
    category: Optional[str] = Field(default=None, max_length=80)
    description: Optional[str] = None
    rule_mode: Optional[RuleModeLiteral] = None
    min_optional_points: Optional[int] = Field(default=None, ge=0)
    min_optional_count: Optional[int] = Field(default=None, ge=0)
    skill_id: Optional[int] = None
    criteria: Optional[list[CompetencyCriterionInput]] = None

    @model_validator(mode="after")
    def validate_payload(self) -> "CompetencyUpdate":
        if self.name is not None and not self.name.strip():
            raise ValueError("Название компетенции обязательно")
        return self


class EmployeeProfileUpdate(BaseModel):
    department_id: Optional[int] = None
    staffing_role_id: Optional[int] = None
    position: Optional[str] = Field(default=None, max_length=120)
    grade: Optional[str] = Field(default=None, max_length=64)
    manager_id: Optional[int] = None
    gender: Optional[GenderLiteral] = None
    birth_date: Optional[date] = None
    experience_years: Optional[float] = Field(default=None, ge=0, le=80)
    education_level: Optional[str] = Field(default=None, max_length=120)
    employment_started_at: Optional[datetime] = None
    hr_notes: Optional[str] = None


class EmployeeDocumentCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    doc_type: DocTypeLiteral = "certificate"
    doc_number: Optional[str] = Field(default=None, max_length=120)
    issued_at: Optional[date] = None
    expires_at: Optional[date] = None
    verification_status: VerificationStatusLiteral = "pending"
    notes: str = ""

    @model_validator(mode="after")
    def validate_dates(self) -> "EmployeeDocumentCreate":
        if not self.title.strip():
            raise ValueError("Название документа обязательно")
        if self.issued_at and self.expires_at and self.expires_at < self.issued_at:
            raise ValueError("Дата окончания срока действия не может быть раньше даты выдачи")
        return self


class EmployeeDocumentUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    doc_type: Optional[DocTypeLiteral] = None
    doc_number: Optional[str] = Field(default=None, max_length=120)
    issued_at: Optional[date] = None
    expires_at: Optional[date] = None
    verification_status: Optional[VerificationStatusLiteral] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_dates(self) -> "EmployeeDocumentUpdate":
        if self.title is not None and not self.title.strip():
            raise ValueError("Название документа обязательно")
        if self.issued_at and self.expires_at and self.expires_at < self.issued_at:
            raise ValueError("Дата окончания срока действия не может быть раньше даты выдачи")
        return self


class EmployeeCriterionUpdate(BaseModel):
    status: CriterionStatusLiteral
    document_id: Optional[int] = None
    notes: Optional[str] = None


class MoodleCourseOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    fullname: str
    shortname: str = ""
