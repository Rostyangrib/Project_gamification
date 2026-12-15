import os
from datetime import datetime, timedelta

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, declarative_base, relationship

from auth import get_password_hash
from db import engine

Base = declarative_base()


class CompanySettings(Base):
    """Основные настройки предприятия (singleton id=1)."""

    __tablename__ = "company_settings"

    id = Column(Integer, primary_key=True, default=1)
    name = Column(String(200), nullable=False, default="", server_default="")
    industry = Column(String(160), nullable=False, default="", server_default="")
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )


class Department(Base):
    """Редактируемый справочник подразделений / цехов предприятия."""

    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False, unique=True)
    manager_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_departments_manager_id"),
        nullable=True,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    manager = relationship("User", foreign_keys=[manager_id])


class User(Base):
    """Единая учётная запись платформы геймификации и MCP/ABAC."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    first_name = Column(String(255), nullable=False)
    last_name = Column(String(255), nullable=False)
    username = Column(String(100), unique=True, nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(Text, nullable=False)

    # MCP/ABAC использует ту же строковую роль, что и платформа:
    # admin / hr / manager / user / guest.
    name = Column(String(255), nullable=False)
    role = Column(String(32), nullable=False, default="user", server_default="user")
    department_id = Column(
        Integer,
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    department = Column(String(120), nullable=False, default="", server_default="")
    clearance_level = Column(Integer, nullable=False, default=0, server_default="0")
    location = Column(String(32), nullable=False, default="office", server_default="office")
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))

    moodle_id = Column(Integer, nullable=True, index=True)
    staffing_role_id = Column(
        Integer,
        ForeignKey("staffing_roles.id", ondelete="SET NULL", use_alter=True, name="fk_users_staffing_role_id"),
        nullable=True,
        index=True,
    )
    position = Column(String(120), nullable=True)
    grade = Column(String(64), nullable=True)
    gender = Column(String(16), nullable=True)
    birth_date = Column(Date, nullable=True)
    experience_years = Column(Float, nullable=True)
    education_level = Column(String(120), nullable=True)
    hr_notes = Column(Text, nullable=False, default="", server_default="")
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    employment_started_at = Column(DateTime(timezone=True), nullable=True)
    employment_ended_at = Column(DateTime(timezone=True), nullable=True)
    absence_until = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    tasks = relationship("Task", back_populates="user")
    rewards = relationship("Reward", back_populates="user")
    participants = relationship("Participant", back_populates="user")

    def to_abac_dict(self) -> dict:
        """Представление общей учётной записи для ABAC-политик."""

        def enum_value(value):
            return getattr(value, "value", value)

        return {
            "id": self.id,
            "email": self.email,
            "name": self.name,
            "role": enum_value(self.role),
            "department": enum_value(self.department),
            "clearanceLevel": self.clearance_level,
            "location": enum_value(self.location),
            "isActive": self.is_active,
            "moodleId": self.moodle_id,
        }


class Policy(Base):
    __tablename__ = "policies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False, unique=True)
    effect = Column(String(16), nullable=False)
    priority = Column(Integer, nullable=False, default=0)
    target = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    condition = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    reason = Column(String(500), nullable=False, default="", server_default="")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action = Column(String(100), nullable=False)
    result = Column(String(20), nullable=False)
    reason = Column(Text, nullable=False, default="", server_default="")
    timestamp = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class ExternalService(Base):
    __tablename__ = "external_services"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    url = Column(String(500), nullable=False, unique=True)
    token = Column(Text, nullable=False, default="", server_default="")
    login = Column(String(255), nullable=False, default="", server_default="")
    password = Column(Text, nullable=False, default="", server_default="")
    service = Column(String(255), nullable=False, default="webservice", server_default="webservice")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class Competition(Base):
    __tablename__ = "competitions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String, nullable=False)
    start_date = Column(DateTime, nullable=False)
    end_date = Column(DateTime, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"), onupdate=text("CURRENT_TIMESTAMP"))
    participants = relationship("Participant", back_populates="competition")
    tasks = relationship("Task", back_populates="competition")


class Participant(Base):
    __tablename__ = "participants"
    id = Column(Integer, primary_key=True, autoincrement=True)
    competition_id = Column(Integer, ForeignKey("competitions.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    score = Column(Integer, default=0)
    competition = relationship("Competition", back_populates="participants")
    user = relationship("User", back_populates="participants")


class TaskStatus(Base):
    __tablename__ = "task_status"
    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=False)


class Tag(Base):
    __tablename__ = "tags"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, unique=True, nullable=False)
    tasks = relationship("Task", secondary="task_tags", back_populates="tags")


class TaskTag(Base):
    __tablename__ = "task_tags"
    task_id = Column(Integer, ForeignKey("tasks.id"), primary_key=True)
    tag_id = Column(Integer, ForeignKey("tags.id"), primary_key=True)


class Task(Base):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    competition_id = Column(Integer, ForeignKey("competitions.id"), nullable=True)
    status_id = Column(Integer, ForeignKey("task_status.id"), nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text)
    ai_analysis_metadata = Column(JSON)
    estimated_points = Column(Integer, default=0)
    points_adjustment_reason = Column(Text)
    awarded_points = Column(Integer, default=0)
    due_date = Column(DateTime)
    completed_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"), onupdate=text("CURRENT_TIMESTAMP"))
    is_archived = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    reopened_count = Column(Integer, nullable=False, default=0, server_default="0")
    started_at = Column(DateTime(timezone=True), nullable=True)
    user = relationship("User", back_populates="tasks")
    competition = relationship("Competition", back_populates="tasks")
    status = relationship("TaskStatus")
    tags = relationship("Tag", secondary="task_tags", back_populates="tasks")


class RewardType(Base):
    __tablename__ = "reward_types"
    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String, unique=True, nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    rewards = relationship("Reward", back_populates="type")


class Reward(Base):
    __tablename__ = "rewards"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    type_id = Column(Integer, ForeignKey("reward_types.id"), nullable=False)
    points_amount = Column(Integer, nullable=False)
    awarded_at = Column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    reason = Column(Text)
    user = relationship("User", back_populates="rewards")
    type = relationship("RewardType", back_populates="rewards")


class TaskStatusHistory(Base):
    __tablename__ = "task_status_history"
    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status_id = Column(Integer, ForeignKey("task_status.id"), nullable=True)
    to_status_id = Column(Integer, ForeignKey("task_status.id"), nullable=False)
    due_date_snapshot = Column(DateTime(timezone=True), nullable=True)
    changed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    changed_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"), index=True)


class TaskReview(Base):
    __tablename__ = "task_reviews"
    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    accepted = Column(Boolean, nullable=False)
    returned_for_revision = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    grade = Column(Float, nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"), index=True)


class Skill(Base):
    __tablename__ = "skills"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(160), nullable=False, unique=True)
    is_key = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    tag_id = Column(Integer, ForeignKey("tags.id"), nullable=True, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class SkillRequirement(Base):
    __tablename__ = "skill_requirements"
    id = Column(Integer, primary_key=True, autoincrement=True)
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True)
    department = Column(String(120), nullable=True)
    position = Column(String(120), nullable=True)
    grade = Column(String(64), nullable=True)
    required_level = Column(Integer, nullable=False)
    valid_from = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    valid_to = Column(DateTime(timezone=True), nullable=True)
    __table_args__ = (UniqueConstraint("skill_id", "department", "position", "grade", "valid_from", name="uq_skill_requirement_version"),)


class SkillEvidence(Base):
    __tablename__ = "skill_evidence"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True)
    source_type = Column(String(32), nullable=False)
    source_id = Column(String(100), nullable=False)
    level = Column(Integer, nullable=False)
    score = Column(Float, nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    details = Column(JSON, nullable=False, default=dict)
    __table_args__ = (UniqueConstraint("user_id", "skill_id", "source_type", "source_id", name="uq_skill_evidence_source"),)


class MoodleCourseCache(Base):
    __tablename__ = "moodle_courses_cache"
    id = Column(Integer, primary_key=True)
    fullname = Column(String(500), nullable=False)
    shortname = Column(String(255), nullable=False, default="", server_default="")
    skill_id = Column(Integer, ForeignKey("skills.id"), nullable=True)
    synced_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class MoodleEnrollment(Base):
    __tablename__ = "moodle_enrollments"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("moodle_courses_cache.id", ondelete="CASCADE"), nullable=False, index=True)
    enrolled_at = Column(DateTime(timezone=True), nullable=True)
    due_at = Column(DateTime(timezone=True), nullable=True, index=True)
    mandatory = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    status = Column(String(32), nullable=False, default="not_started", server_default="not_started")
    progress = Column(Float, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    last_activity_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    grade = Column(Float, nullable=True)
    failed_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    synced_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"), index=True)
    __table_args__ = (UniqueConstraint("user_id", "course_id", name="uq_moodle_enrollment"),)


class MoodleSyncState(Base):
    __tablename__ = "moodle_sync_state"
    id = Column(Integer, primary_key=True, default=1)
    last_started_at = Column(DateTime(timezone=True), nullable=True)
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_error_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="never", server_default="never")


class HrSignal(Base):
    __tablename__ = "hr_signals"
    id = Column(String(80), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    team_department = Column(String(120), nullable=True)
    signal_type = Column(String(64), nullable=False, index=True)
    urgency = Column(String(16), nullable=False)
    title = Column(String(255), nullable=False)
    explanation = Column(Text, nullable=False)
    trigger_values = Column(JSON, nullable=False, default=dict)
    occurred_at = Column(DateTime(timezone=True), nullable=False, index=True)
    recommended_action = Column(String(255), nullable=False)
    status = Column(String(32), nullable=False, default="open", server_default="open", index=True)
    assignee_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    snoozed_until = Column(DateTime(timezone=True), nullable=True)
    hidden_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"), onupdate=text("CURRENT_TIMESTAMP"))


class HrSignalEvent(Base):
    __tablename__ = "hr_signal_events"
    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(String(80), ForeignKey("hr_signals.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    action = Column(String(32), nullable=False)
    previous_status = Column(String(32), nullable=True)
    new_status = Column(String(32), nullable=True)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class StaffingRole(Base):
    """Штатное расписание / карточка должности."""

    __tablename__ = "staffing_roles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    department_id = Column(
        Integer,
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title = Column(String(160), nullable=False)
    headcount = Column(Integer, nullable=False, default=1, server_default="1")
    salary_min = Column(Integer, nullable=True)
    salary_max = Column(Integer, nullable=True)
    responsibilities = Column(Text, nullable=False, default="", server_default="")
    req_gender = Column(String(16), nullable=True)
    req_age_min = Column(Integer, nullable=True)
    req_age_max = Column(Integer, nullable=True)
    req_experience_years = Column(Float, nullable=True)
    req_education = Column(String(120), nullable=True)
    extra_requirements = Column(Text, nullable=False, default="", server_default="")
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    department = relationship("Department")
    role_competencies = relationship(
        "StaffingRoleCompetency",
        back_populates="staffing_role",
        cascade="all, delete-orphan",
        order_by="StaffingRoleCompetency.priority, StaffingRoleCompetency.id",
    )
    role_tests = relationship(
        "StaffingRoleTest",
        back_populates="staffing_role",
        cascade="all, delete-orphan",
        order_by="StaffingRoleTest.id",
    )


class Competency(Base):
    """Карточка компетенции с правилом зачёта условий."""

    __tablename__ = "competencies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(160), nullable=False)
    grade_label = Column(String(80), nullable=False, default="", server_default="")
    category = Column(String(80), nullable=False, default="", server_default="")
    description = Column(Text, nullable=False, default="", server_default="")
    rule_mode = Column(String(32), nullable=False, default="mandatory_and_points", server_default="mandatory_and_points")
    min_optional_points = Column(Integer, nullable=False, default=0, server_default="0")
    min_optional_count = Column(Integer, nullable=False, default=0, server_default="0")
    skill_id = Column(Integer, ForeignKey("skills.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (UniqueConstraint("name", "grade_label", name="uq_competency_name_grade"),)

    criteria = relationship(
        "CompetencyCriterion",
        back_populates="competency",
        cascade="all, delete-orphan",
        order_by="CompetencyCriterion.order_index, CompetencyCriterion.id",
    )


class CompetencyCriterion(Base):
    """Условие подтверждения компетенции (курс Moodle, проект, опыт, документ)."""

    __tablename__ = "competency_criteria"

    id = Column(Integer, primary_key=True, autoincrement=True)
    competency_id = Column(Integer, ForeignKey("competencies.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_type = Column(String(32), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False, default="", server_default="")
    is_mandatory = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    points = Column(Integer, nullable=False, default=0, server_default="0")
    moodle_course_id = Column(Integer, ForeignKey("moodle_courses_cache.id", ondelete="SET NULL"), nullable=True)
    moodle_course_name = Column(String(500), nullable=True)
    required_months = Column(Integer, nullable=True)
    document_type_label = Column(String(160), nullable=True)
    target_duration_days = Column(Integer, nullable=True)
    order_index = Column(Integer, nullable=False, default=0, server_default="0")

    competency = relationship("Competency", back_populates="criteria")


class StaffingRoleCompetency(Base):
    """Привязка компетенций к штатной должности."""

    __tablename__ = "staffing_role_competencies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    staffing_role_id = Column(Integer, ForeignKey("staffing_roles.id", ondelete="CASCADE"), nullable=False, index=True)
    competency_id = Column(Integer, ForeignKey("competencies.id", ondelete="CASCADE"), nullable=False, index=True)
    is_required = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    priority = Column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (UniqueConstraint("staffing_role_id", "competency_id", name="uq_staffing_role_competency"),)

    staffing_role = relationship("StaffingRole", back_populates="role_competencies")
    competency = relationship("Competency")


class EmployeeDocument(Base):
    """Формальный документ работника (диплом, удостоверение, допуск, сертификат)."""

    __tablename__ = "employee_documents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    doc_type = Column(String(40), nullable=False, default="certificate", server_default="certificate")
    doc_number = Column(String(120), nullable=True)
    issued_at = Column(Date, nullable=True)
    expires_at = Column(Date, nullable=True)
    verification_status = Column(String(24), nullable=False, default="pending", server_default="pending")
    verified_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=False, default="", server_default="")
    file_name = Column(String(255), nullable=True)
    file_path = Column(String(512), nullable=True)
    file_mime = Column(String(120), nullable=True)
    file_size = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    user = relationship("User", foreign_keys=[user_id])
    verified_by = relationship("User", foreign_keys=[verified_by_id])


class EmployeeCriterionRecord(Base):
    """Фактическое выполнение условия компетенции конкретным работником."""

    __tablename__ = "employee_criterion_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_id = Column(Integer, ForeignKey("competency_criteria.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="completed", server_default="completed")
    source_type = Column(String(24), nullable=False, default="manual", server_default="manual")
    document_id = Column(Integer, ForeignKey("employee_documents.id", ondelete="SET NULL"), nullable=True)
    confirmed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=False, default="", server_default="")
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    __table_args__ = (UniqueConstraint("user_id", "criterion_id", name="uq_employee_criterion_record"),)

    criterion = relationship("CompetencyCriterion")
    document = relationship("EmployeeDocument")


class DevelopmentPlan(Base):
    """Индивидуальная карта развития / траектория адаптации сотрудника."""

    __tablename__ = "development_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    target_role_id = Column(Integer, ForeignKey("staffing_roles.id", ondelete="SET NULL"), nullable=True, index=True)
    target_role_title = Column(String(160), nullable=False, default="", server_default="")
    title = Column(String(255), nullable=False)
    status = Column(String(24), nullable=False, default="draft", server_default="draft", index=True)
    start_date = Column(Date, nullable=False)
    target_date = Column(Date, nullable=True)
    initial_readiness_percent = Column(Integer, nullable=True)
    include_optional_competencies = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    activated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    activated_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=False, default="", server_default="")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    user = relationship("User", foreign_keys=[user_id])
    target_role = relationship("StaffingRole")
    created_by = relationship("User", foreign_keys=[created_by_id])
    activated_by = relationship("User", foreign_keys=[activated_by_id])
    items = relationship(
        "DevelopmentPlanItem",
        back_populates="plan",
        cascade="all, delete-orphan",
        order_by="DevelopmentPlanItem.order_index, DevelopmentPlanItem.id",
    )


class DevelopmentPlanItem(Base):
    """Шаг карты развития (документ, курс Moodle, проектная задача, стажировка)."""

    __tablename__ = "development_plan_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    plan_id = Column(Integer, ForeignKey("development_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    phase = Column(String(24), nullable=False, default="theory", server_default="theory")
    order_index = Column(Integer, nullable=False, default=0, server_default="0")
    competency_id = Column(Integer, ForeignKey("competencies.id", ondelete="SET NULL"), nullable=True)
    competency_name = Column(String(200), nullable=False, default="", server_default="")
    criterion_id = Column(Integer, ForeignKey("competency_criteria.id", ondelete="SET NULL"), nullable=True, index=True)
    extra_criterion_ids = Column(JSON, nullable=False, default=list)
    item_type = Column(String(32), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False, default="", server_default="")
    is_mandatory = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    is_optional_competency = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    points = Column(Integer, nullable=False, default=0, server_default="0")
    status = Column(String(24), nullable=False, default="pending", server_default="pending")
    planned_start_at = Column(Date, nullable=False)
    due_date = Column(Date, nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    moodle_course_id = Column(Integer, ForeignKey("moodle_courses_cache.id", ondelete="SET NULL"), nullable=True)
    moodle_course_name = Column(String(500), nullable=True)
    linked_task_id = Column(Integer, ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    mentor_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=False, default="", server_default="")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    plan = relationship("DevelopmentPlan", back_populates="items")
    competency = relationship("Competency")
    criterion = relationship("CompetencyCriterion")
    linked_task = relationship("Task", foreign_keys=[linked_task_id])
    mentor = relationship("User", foreign_keys=[mentor_id])
    confirmed_by = relationship("User", foreign_keys=[confirmed_by_id])


class AssessmentTest(Base):
    """Справочник тестов (психологических и профессиональных), опционально связанных с Moodle."""

    __tablename__ = "assessment_tests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(255), nullable=False)
    test_type = Column(String(32), nullable=False, default="psychological", server_default="psychological", index=True)
    description = Column(Text, nullable=False, default="", server_default="")
    passing_score = Column(Float, nullable=False, default=70.0, server_default="70")
    moodle_course_id = Column(Integer, ForeignKey("moodle_courses_cache.id", ondelete="SET NULL"), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
    )

    moodle_course = relationship("MoodleCourseCache")
    role_links = relationship(
        "StaffingRoleTest",
        back_populates="test",
        cascade="all, delete-orphan",
    )
    assignments = relationship(
        "EmployeeTestAssignment",
        back_populates="test",
        cascade="all, delete-orphan",
    )


class StaffingRoleTest(Base):
    """Привязка психологических и профессиональных тестов к целевой должности."""

    __tablename__ = "staffing_role_tests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    staffing_role_id = Column(Integer, ForeignKey("staffing_roles.id", ondelete="CASCADE"), nullable=False, index=True)
    test_id = Column(Integer, ForeignKey("assessment_tests.id", ondelete="CASCADE"), nullable=False, index=True)
    is_required = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    min_score = Column(Float, nullable=True)

    __table_args__ = (UniqueConstraint("staffing_role_id", "test_id", name="uq_staffing_role_test"),)

    staffing_role = relationship("StaffingRole", back_populates="role_tests")
    test = relationship("AssessmentTest", back_populates="role_links")


class EmployeeTestAssignment(Base):
    """Назначение и результат прохождения теста сотрудником."""

    __tablename__ = "employee_test_assignments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    test_id = Column(Integer, ForeignKey("assessment_tests.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="assigned", server_default="assigned", index=True)
    score = Column(Float, nullable=True)
    due_date = Column(Date, nullable=True)
    assigned_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_at = Column(DateTime(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    completed_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=False, default="", server_default="")

    __table_args__ = (UniqueConstraint("user_id", "test_id", name="uq_employee_test_assignment"),)

    user = relationship("User", foreign_keys=[user_id])
    test = relationship("AssessmentTest", back_populates="assignments")
    assigned_by = relationship("User", foreign_keys=[assigned_by_id])


DEFAULT_ASSESSMENT_TESTS = [
    {
        "title": "Тест на лидерство и управление командой",
        "test_type": "psychological",
        "description": "Оценка лидерского потенциала, стиля управления и готовности руководить командой.",
        "passing_score": 75.0,
    },
    {
        "title": "Стрессоустойчивость и командное взаимодействие",
        "test_type": "psychological",
        "description": "Диагностика устойчивости к нагрузкам, конфликтологии и коммуникации в коллективе.",
        "passing_score": 70.0,
    },
    {
        "title": "Профильное техническое тестирование",
        "test_type": "professional",
        "description": "Проверка прикладных профессиональных знаний и практических навыков по специальности.",
        "passing_score": 70.0,
    },
]


_ENSURED_ASSESSMENT_BINDS: set[int] = set()


def ensure_assessment_tables(db: Session, *, seed_defaults: bool = True) -> None:
    """Идемпотентно создаёт таблицы тестов (работает на живой БД без пересборки контейнера)."""
    if os.getenv("TESTING", "false").lower() == "true":
        return
    bind = db.get_bind()
    bind_key = id(bind)
    if bind_key not in _ENSURED_ASSESSMENT_BINDS:
        Base.metadata.create_all(
            bind=bind,
            tables=[
                AssessmentTest.__table__,
                StaffingRoleTest.__table__,
                EmployeeTestAssignment.__table__,
            ],
            checkfirst=True,
        )
        _ENSURED_ASSESSMENT_BINDS.add(bind_key)

    if seed_defaults and db.query(AssessmentTest.id).first() is None:
        for item in DEFAULT_ASSESSMENT_TESTS:
            db.add(AssessmentTest(**item))
        db.commit()


SEED_USERS = [
    dict(first_name="Admin", last_name="Admin", username="admin", email="admin@admin.com", role="admin", department="IT", clearance_level=5, location="office"),
    dict(first_name="Алексей", last_name="Козлов", username="u1", email="u1@user.com", role="user", department="IT", clearance_level=3, location="office"),
    dict(first_name="Сергей", last_name="Морозов", username="u2", email="u2@user.com", role="user", department="IT", clearance_level=3, location="vpn"),
    dict(first_name="sss", last_name="ssss", username="sss", email="sss@ss.s", role="admin", department="IT", clearance_level=5, location="office"),
    dict(first_name="Анна", last_name="Иванова", username="manager", email="manager@work.com", role="manager", department="IT", clearance_level=4, location="office"),
    dict(first_name="Ольга", last_name="Смирнова", username="hr", email="hr@work.com", role="hr", department="HR", clearance_level=4, location="office"),
    dict(first_name="Дмитрий", last_name="Сидоров", username="dmitry", email="dmitry@work.com", role="user", department="FINANCE", clearance_level=3, location="remote"),
]

SEED_POLICIES = [
    dict(name="deny-inactive", effect="DENY", priority=100, target={"action": "login"}, condition={"op": "eq", "left": "$.user.isActive", "right": False}, reason="Аккаунт деактивирован"),
    dict(name="deny-guest", effect="DENY", priority=90, target={"action": "login"}, condition={"op": "eq", "left": "$.user.role", "right": "guest"}, reason="Гостям вход запрещён"),
    dict(name="deny-remote-outside-hours", effect="DENY", priority=80, target={"action": "login"}, condition={"op": "and", "operands": [{"op": "eq", "left": "$.user.location", "right": "remote"}, {"op": "not", "operand": {"op": "and", "operands": [{"op": "gte", "left": "$.env.currentTime.hour", "right": 9}, {"op": "lt", "left": "$.env.currentTime.hour", "right": 18}]}}]}, reason="Удалённым сотрудникам вход разрешён только в рабочее время 9:00-18:00"),
    dict(name="deny-low-clearance-weekend", effect="DENY", priority=70, target={"action": "login"}, condition={"op": "and", "operands": [{"op": "lt", "left": "$.user.clearanceLevel", "right": 2}, {"op": "eq", "left": "$.env.currentTime.isWeekend", "right": True}]}, reason="Низкий уровень допуска — вход в выходные запрещён"),
    dict(name="allow-default", effect="ALLOW", priority=1, target={"action": "login"}, condition={"op": "eq", "left": True, "right": True}, reason="Доступ разрешён"),
    dict(name="deny-mcp-non-management", effect="DENY", priority=100, target={"action": "mcp_access"}, condition={"op": "not", "operand": {"op": "in", "left": "$.user.role", "right": ["admin", "hr", "manager"]}}, reason="Доступ к MCP разрешён только администраторам, HR и руководителям"),
    dict(name="allow-mcp-management", effect="ALLOW", priority=1, target={"action": "mcp_access"}, condition={"op": "in", "left": "$.user.role", "right": ["admin", "hr", "manager"]}, reason="Доступ к MCP разрешён"),
]


def _migrate_merged_users(db: Session) -> None:
    """Делает старую users платформы совместимой с MCP без потери данных."""

    statements = [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name VARCHAR(255)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name VARCHAR(255)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS username VARCHAR(100)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS name VARCHAR(255)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(32) DEFAULT 'user'",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS department VARCHAR(120) DEFAULT ''",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS clearance_level INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS location VARCHAR(32) DEFAULT 'office'",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT true",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS moodle_id INTEGER",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP",
    ]
    for statement in statements:
        db.execute(text(statement))

    db.execute(text("UPDATE users SET name = trim(concat_ws(' ', first_name, last_name)) WHERE name IS NULL OR btrim(name) = ''"))
    db.execute(text("UPDATE users SET first_name = split_part(name, ' ', 1) WHERE first_name IS NULL OR btrim(first_name) = ''"))
    db.execute(text("UPDATE users SET last_name = CASE WHEN strpos(name, ' ') > 0 THEN substring(name FROM strpos(name, ' ') + 1) ELSE '-' END WHERE last_name IS NULL OR btrim(last_name) = ''"))
    db.execute(text("UPDATE users SET username = 'user_' || id WHERE username IS NULL OR btrim(username) = ''"))
    db.execute(text("UPDATE users SET role = lower(role) WHERE role IS NOT NULL"))
    db.execute(text("UPDATE users SET role = 'user' WHERE role IN ('employee', '') OR role IS NULL"))
    db.execute(text("UPDATE users SET department = '' WHERE department IS NULL"))
    db.execute(text("UPDATE users SET clearance_level = 0 WHERE clearance_level IS NULL"))
    db.execute(text("UPDATE users SET location = 'office' WHERE location IS NULL"))
    db.execute(text("UPDATE users SET is_active = true WHERE is_active IS NULL"))
    db.execute(text("ALTER TABLE users ALTER COLUMN first_name SET NOT NULL"))
    db.execute(text("ALTER TABLE users ALTER COLUMN last_name SET NOT NULL"))
    db.execute(text("ALTER TABLE users ALTER COLUMN username SET NOT NULL"))
    db.execute(text("ALTER TABLE users ALTER COLUMN name SET NOT NULL"))
    db.execute(text("ALTER TABLE users ALTER COLUMN role SET DEFAULT 'user'"))
    db.execute(text("ALTER TABLE users ALTER COLUMN department SET DEFAULT ''"))
    db.execute(text("ALTER TABLE users ALTER COLUMN clearance_level SET DEFAULT 0"))
    db.execute(text("ALTER TABLE users ALTER COLUMN location SET DEFAULT 'office'"))
    db.execute(text("ALTER TABLE users ALTER COLUMN is_active SET DEFAULT true"))
    db.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)"))
    db.execute(text("CREATE INDEX IF NOT EXISTS ix_users_moodle_id ON users (moodle_id)"))
    db.commit()


def _migrate_hr_analytics(db: Session) -> None:
    """Idempotent migration for deployments that predate HR analytics tables."""
    statements = [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS position VARCHAR(120)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS grade VARCHAR(64)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS manager_id INTEGER REFERENCES users(id)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS employment_started_at TIMESTAMPTZ",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS employment_ended_at TIMESTAMPTZ",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS absence_until TIMESTAMPTZ",
        "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS is_archived BOOLEAN NOT NULL DEFAULT false",
        "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS reopened_count INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ",
        "CREATE INDEX IF NOT EXISTS ix_users_manager_id ON users(manager_id)",
        "CREATE INDEX IF NOT EXISTS ix_users_hr_scope ON users(department, position, grade) WHERE is_active = true",
        "CREATE INDEX IF NOT EXISTS ix_tasks_hr_period ON tasks(due_date, user_id, status_id) WHERE is_archived = false",
        "CREATE INDEX IF NOT EXISTS ix_tasks_completed_at ON tasks(completed_at)",
    ]
    for statement in statements:
        db.execute(text(statement))
    db.commit()


def _migrate_organization(db: Session) -> None:
    """Идемпотентная миграция для произвольных отделов и настроек предприятия."""
    statements = [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS department_id INTEGER REFERENCES departments(id) ON DELETE SET NULL",
        "ALTER TABLE users ALTER COLUMN department TYPE VARCHAR(120)",
        "ALTER TABLE users ALTER COLUMN department SET DEFAULT ''",
        "ALTER TABLE skill_requirements ALTER COLUMN department TYPE VARCHAR(120)",
        "ALTER TABLE hr_signals ALTER COLUMN team_department TYPE VARCHAR(120)",
        "CREATE INDEX IF NOT EXISTS ix_users_department_id ON users(department_id)",
    ]
    for statement in statements:
        db.execute(text(statement))
    db.commit()


def _migrate_hr_competencies(db: Session) -> None:
    """Идемпотентная миграция кадровых полей users для Модуля 2."""
    statements = [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS staffing_role_id INTEGER REFERENCES staffing_roles(id) ON DELETE SET NULL",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS gender VARCHAR(16)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS birth_date DATE",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS experience_years DOUBLE PRECISION",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS education_level VARCHAR(120)",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS hr_notes TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE employee_documents ADD COLUMN IF NOT EXISTS file_name VARCHAR(255)",
        "ALTER TABLE employee_documents ADD COLUMN IF NOT EXISTS file_path VARCHAR(512)",
        "ALTER TABLE employee_documents ADD COLUMN IF NOT EXISTS file_mime VARCHAR(120)",
        "ALTER TABLE employee_documents ADD COLUMN IF NOT EXISTS file_size INTEGER",
        "CREATE INDEX IF NOT EXISTS ix_users_staffing_role_id ON users(staffing_role_id)",
    ]
    for statement in statements:
        db.execute(text(statement))
    db.commit()


def _migrate_development_plans(db: Session) -> None:
    """Идемпотентная миграция индексов Модуля 3 (карты развития)."""
    statements = [
        "CREATE INDEX IF NOT EXISTS ix_dev_plans_user_status ON development_plans(user_id, status)",
        "CREATE INDEX IF NOT EXISTS ix_dev_plan_items_plan_phase ON development_plan_items(plan_id, phase)",
    ]
    for statement in statements:
        db.execute(text(statement))
    db.commit()


def _sync_departments_and_company(db: Session) -> None:
    """Создаёт настройки предприятия по умолчанию и связывает существующие строки users.department со справочником."""
    if db.query(CompanySettings).filter(CompanySettings.id == 1).first() is None:
        db.add(CompanySettings(id=1, name="Демо-предприятие", industry="Производство и ИТ"))
        db.flush()

    existing_by_name = {d.name.strip().casefold(): d for d in db.query(Department).all()}
    users = db.query(User).all()
    for user in users:
        raw_name = (user.department or "").strip()
        if not raw_name or raw_name.upper() == "PUBLIC":
            if raw_name.upper() == "PUBLIC" and user.department_id is None:
                user.department = ""
            continue
        if user.department_id is None:
            key = raw_name.casefold()
            dept = existing_by_name.get(key)
            if dept is None:
                dept = Department(name=raw_name)
                db.add(dept)
                db.flush()
                existing_by_name[key] = dept
            user.department_id = dept.id
            user.department = dept.name

    it_dept = existing_by_name.get("it")
    manager = db.query(User).filter(User.username == "manager").first()
    if it_dept is not None and it_dept.manager_id is None and manager is not None:
        it_dept.manager_id = manager.id

    db.commit()


def _seed(db: Session) -> None:
    password_hash = get_password_hash("Moodle123!")
    for data in SEED_USERS:
        user = db.query(User).filter(User.email == data["email"]).first()
        if user is None:
            db.add(User(**data, name=f"{data['first_name']} {data['last_name']}", password_hash=password_hash, is_active=True))
        else:
            # Существующие строки платформы получают обязательные MCP/ABAC-поля,
            # при этом их пароль, id, отдел (если уже назначен) и Moodle-привязка сохраняются.
            user.name = f"{user.first_name} {user.last_name}".strip()
            user.role = data["role"]
            if not user.department_id and not (user.department or "").strip():
                user.department = data["department"]
            user.clearance_level = data["clearance_level"]
            user.location = data["location"]
            user.is_active = True

    for code, name in [("todo", "К выполнению"), ("in_progress", "В работе"), ("hold done", "Ожидает подтверждения"), ("done", "Выполнено"), ("wasted", "Просрочено")]:
        if db.query(TaskStatus).filter(TaskStatus.code == code).first() is None:
            db.add(TaskStatus(code=code, name=name))

    for name in ["SoftSkills", "HardSkills", "Creativity", "Management"]:
        if db.query(Tag).filter(Tag.name == name).first() is None:
            db.add(Tag(name=name))

    for code in ["bonus1", "bonus2", "bonus3"]:
        if db.query(RewardType).filter(RewardType.code == code).first() is None:
            db.add(RewardType(code=code, name=code))

    _MCP_POLICY_NAMES = {"deny-mcp-non-management", "allow-mcp-management"}
    for data in SEED_POLICIES:
        policy = db.query(Policy).filter(Policy.name == data["name"]).first()
        if policy is None:
            db.add(Policy(**data, is_active=True))
        elif data["name"] in _MCP_POLICY_NAMES:
            # Идемпотентно обновляем MCP-политики на существующих БД, чтобы роль hr получила доступ к MCP.
            policy.condition = data["condition"]
            policy.reason = data["reason"]

    db.commit()
    _sync_departments_and_company(db)

    competition_seeds = [
        ("Ирниту марафон 2025", datetime(2025, 6, 1), datetime(2025, 8, 31, 23, 59, 59)),
        ("Кучка умников", datetime(2025, 1, 15), datetime(2025, 3, 15, 23, 59, 59)),
        ("Майский марафон", datetime(2025, 4, 20), datetime(2025, 5, 31, 23, 59, 59)),
        ("Годовой марафон 2026", datetime(2026, 1, 1), datetime(2026, 12, 31, 23, 59, 59)),
        ("Годовой марафон 2027", datetime(2027, 1, 1), datetime(2027, 12, 31, 23, 59, 59)),
    ]
    for title, start_date, end_date in competition_seeds:
        competition = db.query(Competition).filter(Competition.title == title).first()
        if competition is None:
            db.add(Competition(title=title, start_date=start_date, end_date=end_date))
        else:
            competition.start_date = start_date
            competition.end_date = end_date
    db.commit()

    _seed_tasks(db)


def _seed_tasks(db: Session) -> None:
    status_map = {ts.code: ts for ts in db.query(TaskStatus).all()}
    if not all(code in status_map for code in ("todo", "done", "wasted")):
        return

    tag_map = {tag.name: tag for tag in db.query(Tag).all()}
    competition = db.query(Competition).filter(Competition.title == "Годовой марафон 2026").one()

    manager = db.query(User).filter(User.username == "manager").first()
    manager_id = manager.id if manager else None

    employee_configs = [
        ("u1", "Frontend Developer", "Middle", datetime(2026, 1, 10, 9, 0, 0)),
        ("u2", "Backend Developer", "Senior", datetime(2026, 1, 10, 9, 0, 0)),
        ("dmitry", "Financial Analyst", "Middle", datetime(2026, 2, 1, 9, 0, 0)),
    ]
    for uname, pos, grd, emp_start in employee_configs:
        user = db.query(User).filter(User.username == uname).first()
        if user:
            user.position = user.position or pos
            user.grade = user.grade or grd
            user.manager_id = user.manager_id or manager_id
            user.employment_started_at = user.employment_started_at or emp_start
    db.commit()

    task_templates = [
        {
            "title": "Составить план развития", "status": "todo", "tag": "Management",
            "due_date": datetime(2026, 10, 2, 18), "started_at": None, "completed_at": None,
            "points": 5, "created_at": datetime(2026, 10, 1, 9),
        },
        {
            "title": "Подготовить презентацию проекта", "status": "done", "tag": "Creativity",
            "due_date": datetime(2026, 10, 4, 18), "started_at": datetime(2026, 10, 2, 10),
            "completed_at": datetime(2026, 10, 4, 12), "points": 10, "created_at": datetime(2026, 10, 1, 10),
        },
        {
            "title": "Обновить техническую документацию", "status": "wasted", "tag": "HardSkills",
            "due_date": datetime(2026, 9, 5, 18), "started_at": datetime(2026, 9, 2, 10),
            "completed_at": None, "points": 15, "created_at": datetime(2026, 9, 1, 11),
        },
        {
            "title": "Провести встречу с командой", "status": "todo", "tag": "SoftSkills",
            "due_date": datetime(2026, 10, 8, 18), "started_at": None, "completed_at": None,
            "points": 20, "created_at": datetime(2026, 10, 1, 12),
        },
        {
            "title": "Оптимизировать рабочий процесс", "status": "done", "tag": "Management",
            "due_date": datetime(2026, 10, 10, 18), "started_at": datetime(2026, 10, 7, 10),
            "completed_at": datetime(2026, 10, 10, 12), "points": 25, "created_at": datetime(2026, 10, 2, 9),
        },
        {
            "title": "Разобрать накопившиеся ошибки", "status": "wasted", "tag": "HardSkills",
            "due_date": datetime(2026, 9, 10, 18), "started_at": None, "completed_at": None,
            "points": 30, "created_at": datetime(2026, 9, 3, 10),
        },
        {
            "title": "Предложить идею для улучшения продукта", "status": "todo", "tag": "Creativity",
            "due_date": datetime(2026, 10, 14, 18), "started_at": None, "completed_at": None,
            "points": 35, "created_at": datetime(2026, 10, 2, 11),
        },
        {
            "title": "Провести обмен обратной связью", "status": "done", "tag": "SoftSkills",
            "due_date": datetime(2026, 10, 16, 18), "started_at": datetime(2026, 10, 13, 10),
            "completed_at": datetime(2026, 10, 16, 12), "points": 40, "created_at": datetime(2026, 10, 2, 12),
        },
        {
            "title": "Настроить автоматизацию отчётов", "status": "wasted", "tag": "HardSkills",
            "due_date": datetime(2026, 9, 15, 18), "started_at": datetime(2026, 9, 12, 10),
            "completed_at": None, "points": 45, "created_at": datetime(2026, 9, 5, 9),
        },
        {
            "title": "Согласовать цели на квартал", "status": "todo", "tag": "Management",
            "due_date": datetime(2026, 10, 20, 18), "started_at": None, "completed_at": None,
            "points": 50, "created_at": datetime(2026, 10, 3, 10),
        },
        {
            "title": "Подготовить прототип новой функции", "status": "done", "tag": "Creativity",
            "due_date": datetime(2026, 10, 22, 18), "started_at": datetime(2026, 10, 19, 10),
            "completed_at": datetime(2026, 10, 22, 12), "points": 55, "created_at": datetime(2026, 10, 3, 11),
        },
        {
            "title": "Завершить обязательное обучение", "status": "wasted", "tag": "SoftSkills",
            "due_date": datetime(2026, 9, 19, 18), "started_at": None, "completed_at": None,
            "points": 60, "created_at": datetime(2026, 9, 7, 12),
        },
    ]

    target_users = db.query(User).filter(User.username.in_(["u1", "u2", "dmitry"])).all()
    for user in target_users:
        participant = db.query(Participant).filter(
            Participant.user_id == user.id,
            Participant.competition_id == competition.id,
        ).first()
        completed_score = sum(t_def["points"] for t_def in task_templates if t_def["status"] == "done")
        if participant is None:
            db.add(Participant(user_id=user.id, competition_id=competition.id, score=completed_score))
        else:
            participant.score = completed_score

        for t_def in task_templates:
            task = db.query(Task).filter(
                Task.user_id == user.id,
                Task.competition_id == competition.id,
                Task.title == t_def["title"],
            ).first()
            status_obj = status_map[t_def["status"]]
            if task is None:
                task = Task(
                    user_id=user.id,
                    competition_id=competition.id,
                    status_id=status_obj.id,
                    title=t_def["title"],
                    description=f"{t_def['title']} для {user.first_name}",
                    estimated_points=t_def["points"],
                    awarded_points=t_def["points"] if t_def["status"] == "done" else 0,
                    due_date=t_def["due_date"],
                    started_at=t_def["started_at"],
                    completed_at=t_def["completed_at"],
                    created_at=t_def["created_at"],
                    is_archived=False,
                )
                db.add(task)
                db.flush()
            else:
                task.status_id = status_obj.id
                task.due_date = t_def["due_date"]
                task.started_at = t_def["started_at"]
                task.completed_at = t_def["completed_at"]
                task.estimated_points = t_def["points"]
                task.awarded_points = t_def["points"] if t_def["status"] == "done" else 0
                task.is_archived = False
                db.flush()

            task.tags = [tag_map[t_def["tag"]]]

            db.query(TaskStatusHistory).filter(TaskStatusHistory.task_id == task.id).delete()
            db.add(TaskStatusHistory(
                task_id=task.id,
                from_status_id=None,
                to_status_id=status_map["todo"].id,
                due_date_snapshot=task.due_date,
                changed_by_id=user.id,
                changed_at=t_def["created_at"],
            ))
            if t_def["status"] in {"in_progress", "hold done", "done"} and t_def["started_at"]:
                db.add(TaskStatusHistory(
                    task_id=task.id,
                    from_status_id=status_map["todo"].id,
                    to_status_id=status_map["in_progress"].id,
                    due_date_snapshot=task.due_date,
                    changed_by_id=user.id,
                    changed_at=t_def["started_at"],
                ))
            if t_def["status"] in {"hold done", "done"} and t_def["completed_at"]:
                db.add(TaskStatusHistory(
                    task_id=task.id,
                    from_status_id=status_map["in_progress"].id,
                    to_status_id=status_map["hold done"].id,
                    due_date_snapshot=task.due_date,
                    changed_by_id=user.id,
                    changed_at=t_def["completed_at"],
                ))
            if t_def["status"] == "done" and t_def["completed_at"]:
                db.add(TaskStatusHistory(
                    task_id=task.id,
                    from_status_id=status_map["hold done"].id,
                    to_status_id=status_map["done"].id,
                    due_date_snapshot=task.due_date,
                    changed_by_id=manager_id or user.id,
                    changed_at=t_def["completed_at"] + timedelta(minutes=15),
                ))
            if t_def["status"] == "wasted" and t_def["due_date"]:
                db.add(TaskStatusHistory(
                    task_id=task.id,
                    from_status_id=status_map["in_progress"].id if t_def["started_at"] else status_map["todo"].id,
                    to_status_id=status_map["wasted"].id,
                    due_date_snapshot=task.due_date,
                    changed_by_id=None,
                    changed_at=t_def["due_date"] + timedelta(hours=1),
                ))

            db.query(TaskReview).filter(TaskReview.task_id == task.id).delete()
            if t_def["status"] == "done" and t_def["completed_at"]:
                db.add(TaskReview(
                    task_id=task.id,
                    reviewer_id=manager_id,
                    accepted=True,
                    returned_for_revision=False,
                    grade=5.0,
                    reviewed_at=t_def["completed_at"] + timedelta(minutes=30),
                ))

    db.commit()


def sync_moodle_ids(db: Session) -> int:
    """Заполняет moodle_id существующих пользователей одним запросом к Moodle."""

    from moodle_api import MoodleAPIError, find_moodle_user_ids_by_email, moodle_sync_enabled

    if not moodle_sync_enabled():
        print("Moodle ID sync skipped: MOODLE_URL/MOODLE_TOKEN are not configured.")
        return 0

    users = db.query(User).order_by(User.id).all()
    try:
        ids = find_moodle_user_ids_by_email([user.email for user in users])
    except MoodleAPIError as exc:
        print(f"WARNING: Moodle ID sync failed: {exc}")
        return 0

    updated = 0
    for user in users:
        moodle_id = ids.get(user.email.strip().casefold())
        if moodle_id is not None and user.moodle_id != moodle_id:
            user.moodle_id = moodle_id
            updated += 1
    db.commit()
    print(f"Moodle IDs synchronized: matched={len(ids)}, updated={updated}, total={len(users)}.")
    return updated


def _configure_overdue_job(db: Session) -> None:
    try:
        db.execute(text("CREATE EXTENSION IF NOT EXISTS pg_cron"))
        db.commit()
    except Exception as exc:
        db.rollback()
        print(f"Skipping pg_cron overdue job setup: {exc}")
        return
    db.execute(text("""
        CREATE OR REPLACE FUNCTION mark_overdue_tasks() RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE tasks t SET status_id = ts.id, updated_at = now()
            FROM task_status ts
            WHERE ts.code = 'wasted'
              AND COALESCE(t.is_archived, false) = false
              AND t.due_date IS NOT NULL
              AND t.due_date < now()
              AND t.status_id NOT IN (
                  SELECT id FROM task_status WHERE code IN ('done', 'hold done', 'wasted')
              );
        END;
        $$;
    """))
    db.execute(text("""
        SELECT cron.schedule('mark_overdue_tasks_job', '*/30 * * * *', 'SELECT mark_overdue_tasks();')
        WHERE NOT EXISTS (SELECT 1 FROM cron.job WHERE jobname = 'mark_overdue_tasks_job');
    """))
    db.commit()


def migrate_task_points_adjustment(connection: Connection) -> None:
    connection.execute(text("ALTER TABLE tasks ADD COLUMN IF NOT EXISTS points_adjustment_reason TEXT"))


def init_db() -> None:
    import moodle_activity  # noqa: F401 — регистрирует таблицу moodle_activity_completions в Base.metadata

    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        migrate_task_points_adjustment(connection)
    with Session(engine) as db:
        _migrate_merged_users(db)
        _migrate_hr_analytics(db)
        _migrate_organization(db)
        _migrate_hr_competencies(db)
        _migrate_development_plans(db)
        ensure_assessment_tables(db)
        _configure_overdue_job(db)

        if os.getenv("RESET_DB_ON_START", "false").lower() == "true":
            db.execute(text("TRUNCATE TABLE development_plan_items, development_plans, employee_criterion_records, employee_documents, staffing_role_competencies, competency_criteria, competencies, staffing_roles, moodle_activity_completions, hr_signal_events, hr_signals, moodle_sync_state, moodle_enrollments, moodle_courses_cache, skill_evidence, skill_requirements, skills, task_reviews, task_status_history, audit_logs, policies, external_services, reward_types, tasks, task_status, tags, task_tags, rewards, competitions, participants, departments, company_settings, users RESTART IDENTITY CASCADE"))
            db.commit()

        _seed(db)
        sync_moodle_ids(db)
