"""Чистая бизнес-логика оценки компетенций и формальных требований должностей (Модуль 2 / база для Модуля 3)."""
from __future__ import annotations

from datetime import date
from typing import Any

from database import (
    Competency,
    CompetencyCriterion,
    EmployeeCriterionRecord,
    EmployeeDocument,
    MoodleEnrollment,
    StaffingRole,
    User,
)

GENDER_LABELS = {
    "male": "Мужской",
    "female": "Женский",
}


def calculate_age(birth_date: date | None, today: date | None = None) -> int | None:
    if birth_date is None:
        return None
    ref = today or date.today()
    years = ref.year - birth_date.year - ((ref.month, ref.day) < (birth_date.month, birth_date.day))
    return max(0, years)


def is_document_expired(doc: EmployeeDocument, today: date | None = None) -> bool:
    if doc.expires_at is None:
        return False
    ref = today or date.today()
    return doc.expires_at < ref


def effective_document_status(doc: EmployeeDocument, today: date | None = None) -> str:
    if doc.verification_status == "verified" and is_document_expired(doc, today):
        return "expired"
    return doc.verification_status


def _format_years(value: float) -> str:
    if float(value).is_integer():
        return f"{int(value)} г."
    return f"{value:.1f}".replace(".", ",") + " г."


def evaluate_formal_requirements(
    role: StaffingRole | None,
    user: User,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Проверяет формальные требования штатной роли по данным работника."""
    if role is None:
        return []

    checks: list[dict[str, Any]] = []

    if role.req_gender:
        req_label = GENDER_LABELS.get(role.req_gender, role.req_gender)
        if not user.gender:
            status = "missing_data"
            actual = "Не указан"
        elif user.gender == role.req_gender:
            status = "matched"
            actual = GENDER_LABELS.get(user.gender, user.gender)
        else:
            status = "mismatch"
            actual = GENDER_LABELS.get(user.gender, user.gender)
        checks.append({
            "key": "gender",
            "label": "Пол",
            "required": req_label,
            "actual": actual,
            "status": status,
        })

    if role.req_age_min is not None or role.req_age_max is not None:
        if role.req_age_min is not None and role.req_age_max is not None:
            req_text = f"{role.req_age_min}–{role.req_age_max} лет"
        elif role.req_age_min is not None:
            req_text = f"от {role.req_age_min} лет"
        else:
            req_text = f"до {role.req_age_max} лет"

        age = calculate_age(user.birth_date, today)
        if age is None:
            status = "missing_data"
            actual = "Не указан"
        else:
            actual = f"{age} лет"
            above_min = role.req_age_min is None or age >= role.req_age_min
            below_max = role.req_age_max is None or age <= role.req_age_max
            status = "matched" if (above_min and below_max) else "mismatch"
        checks.append({
            "key": "age",
            "label": "Возраст",
            "required": req_text,
            "actual": actual,
            "status": status,
        })

    if role.req_experience_years is not None:
        req_text = f"от {_format_years(role.req_experience_years)}"
        if user.experience_years is None:
            status = "missing_data"
            actual = "Не указан"
        else:
            actual = _format_years(user.experience_years)
            status = "matched" if user.experience_years >= role.req_experience_years else "mismatch"
        checks.append({
            "key": "experience",
            "label": "Стаж",
            "required": req_text,
            "actual": actual,
            "status": status,
        })

    if role.req_education and role.req_education.strip():
        actual_edu = (user.education_level or "").strip()
        checks.append({
            "key": "education",
            "label": "Образование",
            "required": role.req_education.strip(),
            "actual": actual_edu or "Не указано",
            "status": "matched" if actual_edu else "missing_data",
        })

    return checks


def _evaluate_criterion(
    criterion: CompetencyCriterion,
    record: EmployeeCriterionRecord | None,
    enrollments_by_course: dict[int, MoodleEnrollment],
    documents_by_id: dict[int, EmployeeDocument],
    today: date | None = None,
) -> dict[str, Any]:
    effective_status = "not_started"
    effective_source: str | None = None
    moodle_progress: float | None = None
    document_issue: str | None = None

    if criterion.criterion_type == "moodle_course":
        enrollment = enrollments_by_course.get(criterion.moodle_course_id) if criterion.moodle_course_id else None
        moodle_status: str | None = None
        if enrollment is not None:
            raw_progress = float(enrollment.progress) if enrollment.progress is not None else 0.0
            if enrollment.completed_at is not None or enrollment.status == "completed" or raw_progress >= 100.0:
                moodle_status = "completed"
                moodle_progress = 100.0
            elif enrollment.status in ("in_progress", "started") or raw_progress > 0.0:
                moodle_status = "in_progress"
                moodle_progress = round(raw_progress, 1)

        if moodle_status == "completed":
            effective_status = "completed"
            effective_source = "moodle"
        elif record is not None and record.status == "completed":
            effective_status = "completed"
            effective_source = record.source_type or "manual"
        elif moodle_status == "in_progress":
            effective_status = "in_progress"
            effective_source = "moodle"
        elif record is not None:
            effective_status = record.status
            effective_source = record.source_type or "manual"

    elif criterion.criterion_type == "document":
        if record is not None:
            if record.document_id is not None:
                doc = documents_by_id.get(record.document_id)
                if record.status == "completed":
                    if doc is None:
                        effective_status = "in_progress"
                        effective_source = "document"
                        document_issue = "Документ не найден"
                    elif doc.verification_status == "rejected":
                        effective_status = "in_progress"
                        effective_source = "document"
                        document_issue = "Документ отклонён"
                    elif doc.verification_status != "verified":
                        effective_status = "in_progress"
                        effective_source = "document"
                        document_issue = "Документ на проверке"
                    elif is_document_expired(doc, today):
                        effective_status = "in_progress"
                        effective_source = "document"
                        document_issue = "Срок действия документа истёк"
                    else:
                        effective_status = "completed"
                        effective_source = "document"
                else:
                    effective_status = record.status
                    effective_source = "document"
            else:
                effective_status = record.status
                effective_source = record.source_type or "manual"
    else:
        if record is not None:
            effective_status = record.status
            effective_source = record.source_type or "manual"

    return {
        "id": criterion.id,
        "criterion_type": criterion.criterion_type,
        "title": criterion.title,
        "description": criterion.description or "",
        "is_mandatory": bool(criterion.is_mandatory),
        "points": int(criterion.points or 0),
        "status": effective_status,
        "manual_status": record.status if record is not None else "not_started",
        "effective_source": effective_source,
        "moodle_course_id": criterion.moodle_course_id,
        "moodle_course_name": criterion.moodle_course_name,
        "moodle_progress": moodle_progress,
        "required_months": criterion.required_months,
        "document_type_label": criterion.document_type_label,
        "target_duration_days": criterion.target_duration_days,
        "document_id": record.document_id if record is not None else None,
        "document_issue": document_issue,
        "notes": record.notes if record is not None else "",
        "confirmed_at": record.confirmed_at.isoformat() if record is not None and record.confirmed_at else None,
    }


def evaluate_competency_for_user(
    competency: Competency,
    records_by_criterion: dict[int, EmployeeCriterionRecord],
    enrollments_by_course: dict[int, MoodleEnrollment],
    documents_by_id: dict[int, EmployeeDocument],
    *,
    is_required: bool | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Рассчитывает выполнение карточки компетенции работником с учётом жёстких и балльных правил."""
    criteria_list = list(competency.criteria or [])
    evaluated = [
        _evaluate_criterion(
            criterion,
            records_by_criterion.get(criterion.id),
            enrollments_by_course,
            documents_by_id,
            today=today,
        )
        for criterion in criteria_list
    ]

    any_activity = any(item["status"] in ("completed", "in_progress") for item in evaluated)

    if competency.rule_mode == "all_required":
        mandatory_total = len(evaluated)
        mandatory_done = sum(1 for item in evaluated if item["status"] == "completed")
        optional_total = 0
        optional_done_count = 0
        optional_points_earned = 0
        optional_points_max = 0
        min_optional_points = 0
        min_optional_count = 0
        reached = mandatory_total > 0 and mandatory_done == mandatory_total
        strength_bonus_points = 0
    else:
        mandatory_items = [item for item in evaluated if item["is_mandatory"]]
        optional_items = [item for item in evaluated if not item["is_mandatory"]]
        mandatory_total = len(mandatory_items)
        mandatory_done = sum(1 for item in mandatory_items if item["status"] == "completed")
        optional_total = len(optional_items)
        optional_done_count = sum(1 for item in optional_items if item["status"] == "completed")
        optional_points_earned = sum(item["points"] for item in optional_items if item["status"] == "completed")
        optional_points_max = sum(item["points"] for item in optional_items)
        min_optional_points = int(competency.min_optional_points or 0)
        min_optional_count = int(competency.min_optional_count or 0)

        mandatory_ok = mandatory_done == mandatory_total
        points_ok = optional_points_earned >= min_optional_points
        count_ok = optional_done_count >= min_optional_count
        reached = len(evaluated) > 0 and mandatory_ok and points_ok and count_ok
        strength_bonus_points = max(0, optional_points_earned - min_optional_points) if reached else 0

    if reached:
        comp_status = "reached"
    elif any_activity:
        comp_status = "in_progress"
    else:
        comp_status = "missing"

    return {
        "competency_id": competency.id,
        "name": competency.name,
        "grade_label": competency.grade_label or "",
        "category": competency.category or "",
        "description": competency.description or "",
        "rule_mode": competency.rule_mode,
        "is_required": is_required,
        "status": comp_status,
        "mandatory_done": mandatory_done,
        "mandatory_total": mandatory_total,
        "optional_points_earned": optional_points_earned,
        "min_optional_points": min_optional_points,
        "optional_points_max": optional_points_max,
        "optional_done_count": optional_done_count,
        "min_optional_count": min_optional_count,
        "optional_total": optional_total,
        "strength_bonus_points": strength_bonus_points,
        "criteria": evaluated,
    }
