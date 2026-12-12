"""Оценка компетенций, формальных требований и пробелов по штатной должности."""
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


def _criterion_weight_progress(crit: dict) -> float:
    if crit["status"] == "completed":
        return 1.0
    if crit["status"] == "in_progress":
        progress = float(crit.get("moodle_progress") or 0)
        return min(0.95, progress / 100) if progress > 0 else 0.35
    return 0.0


def calculate_competency_progress_percent(evaluated_comp: dict) -> int:
    comp = evaluated_comp
    criteria = comp["criteria"]
    if comp["status"] == "reached" or not criteria:
        return 100

    if comp["rule_mode"] == "all_required":
        ratio = sum(map(_criterion_weight_progress, criteria)) / len(criteria)
    else:
        mandatory = [c for c in criteria if c["is_mandatory"]]
        done = sum(map(_criterion_weight_progress, mandatory))
        points, count = comp["min_optional_points"], comp["min_optional_count"]
        if points or count:
            # Обе цели должны выполняться одновременно.
            optional_ratio = min(
                1.0,
                comp["optional_points_earned"] / points if points else 1.0,
                comp["optional_done_count"] / count if count else 1.0,
            )
            weight = max(1, count)
            ratio = (done + optional_ratio * weight) / (len(mandatory) + weight)
        else:
            ratio = done / len(mandatory) if mandatory else 0.0
    return min(99, round(ratio * 100))


def _build_criterion_gap_reason(crit: dict) -> str:
    if crit.get("document_issue"):
        return crit["document_issue"]
    kind = crit["criterion_type"]
    started = crit["status"] == "in_progress"
    if kind == "moodle_course":
        if started and crit.get("moodle_progress") is not None:
            return f"Курс в процессе ({crit['moodle_progress']:g}%)"
        return "Не пройден обязательный курс Moodle"
    if kind == "project_task":
        return "Задание в работе" if started else "Не сдано проектное задание"
    if kind == "experience":
        return "Не подтверждён требуемый опыт / стажировка"
    return "Не подтверждён обязательный документ"


def _gap_option(crit: dict) -> dict:
    return {
        "criterion_id": crit["id"],
        "criterion_type": crit["criterion_type"],
        "title": crit["title"],
        "current_status": crit["status"],
        "points": crit.get("points") or 0,
        "moodle_course_id": crit.get("moodle_course_id"),
        "moodle_course_name": crit.get("moodle_course_name"),
        "moodle_progress": crit.get("moodle_progress"),
        "target_duration_days": crit.get("target_duration_days"),
    }


def extract_competency_gaps(evaluated_comp: dict) -> list[dict]:
    comp = evaluated_comp
    if comp["status"] == "reached" or not comp["criteria"]:
        return []
    common = {
        "competency_id": comp["competency_id"],
        "competency_name": comp["name"],
        "competency_grade": comp["grade_label"],
        "is_required_competency": bool(comp.get("is_required", True)),
    }
    gaps, options = [], []
    for crit in comp["criteria"]:
        if crit["status"] == "completed":
            continue
        if comp["rule_mode"] == "all_required" or crit["is_mandatory"]:
            gaps.append({
                **common,
                "gap_kind": "mandatory_criterion",
                **_gap_option(crit),
                "document_issue": crit.get("document_issue"),
                "reason": _build_criterion_gap_reason(crit),
            })
        else:
            options.append(_gap_option(crit))

    if comp["rule_mode"] == "mandatory_and_points":
        points = max(0, comp["min_optional_points"] - comp["optional_points_earned"])
        count = max(0, comp["min_optional_count"] - comp["optional_done_count"])
        reasons = []
        if points:
            reasons.append(f"Не хватает {points} б. по дополнительным условиям")
        if count:
            reasons.append(f"Осталось выполнить дополнительных условий — {count}")
        if reasons:
            gaps.append({
                **common,
                "gap_kind": "optional_threshold",
                "points_missing": points,
                "count_missing": count,
                "available_options": sorted(options, key=lambda x: (-x["points"], x["criterion_id"])),
                "reason": ". ".join(reasons),
            })
    return gaps


def _summarize_gaps(gaps: list[dict]) -> dict:
    durations = []
    mandatory = 0
    for gap in gaps:
        if gap["gap_kind"] == "mandatory_criterion":
            mandatory += 1
            days = gap["target_duration_days"]
        else:
            days = min((o["target_duration_days"] for o in gap["available_options"]
                        if o["target_duration_days"] is not None), default=None)
        if days is not None:
            durations.append(days)
    return {
        "mandatory_gaps_count": mandatory,
        "optional_threshold_gaps_count": len(gaps) - mandatory,
        "total_blocking_gaps": len(gaps),
        "estimated_days": sum(durations) if durations else None,
    }


def evaluate_role_gap(
    role: StaffingRole,
    user: User,
    records_by_criterion: dict[int, EmployeeCriterionRecord],
    enrollments_by_course: dict[int, MoodleEnrollment],
    documents_by_id: dict[int, EmployeeDocument],
    *,
    today: date | None = None,
) -> dict[str, Any]:
    checks = evaluate_formal_requirements(role, user, today=today)
    mismatch = [ch["label"] for ch in checks if ch["status"] == "mismatch"]
    missing = [ch["label"] for ch in checks if ch["status"] == "missing_data"]
    formal = {
        "checks": checks,
        "matched": len(checks) - len(mismatch) - len(missing),
        "mismatch": len(mismatch),
        "missing_data": len(missing),
        "total": len(checks),
        "fits_criteria": not mismatch,
        "mismatch_reasons": mismatch,
        "missing_reasons": missing,
    }

    comps = []
    for link in role.role_competencies:
        if link.competency is None:
            continue
        comp = evaluate_competency_for_user(
            link.competency, records_by_criterion, enrollments_by_course, documents_by_id,
            is_required=bool(link.is_required), today=today,
        )
        # В матрице пустая карточка не создаёт пробел и не блокирует готовность.
        if not comp["criteria"]:
            comp["status"] = "reached"
        comp["progress_percent"] = calculate_competency_progress_percent(comp)
        comp["gaps"] = extract_competency_gaps(comp)
        comps.append(comp)

    required = [c for c in comps if c["is_required"]]
    optional = [c for c in comps if not c["is_required"]]
    base = required or optional
    percent = None
    if not base:
        readiness = "ready" if formal["fits_criteria"] else "gap"
    else:
        percent = round(sum(c["progress_percent"] for c in base) / len(base))
        if all(c["status"] == "reached" for c in base):
            readiness = "ready"
        elif percent >= 50 or any(c["status"] in ("reached", "in_progress") for c in base):
            readiness = "partial"
        else:
            readiness = "gap"

    gaps = [gap for c in base for gap in c["gaps"]]
    return {
        "formal": formal,
        "readiness_percent": percent,
        "readiness_status": readiness,
        "required_competencies_reached": sum(c["status"] == "reached" for c in required),
        "required_competencies_total": len(required),
        "optional_competencies_reached": sum(c["status"] == "reached" for c in optional),
        "optional_competencies_total": len(optional),
        "strength_bonus_points": sum(c["strength_bonus_points"] for c in comps),
        "competencies": comps,
        "gaps": gaps,
        "optional_gaps": [gap for c in optional for gap in c["gaps"]] if required else [],
        "gaps_summary": _summarize_gaps(gaps),
    }
