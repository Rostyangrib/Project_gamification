"""REST API штатного расписания, компетенций, кадровых профилей и сравнения кандидатов."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
import os
from pathlib import Path
import re
from typing import Any, Literal
from urllib.parse import quote, unquote
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from database import (
    AssessmentTest,
    Competency,
    CompetencyCriterion,
    Department,
    DevelopmentPlan,
    DevelopmentPlanItem,
    EmployeeCriterionRecord,
    EmployeeDocument,
    EmployeeTestAssignment,
    MoodleCourseCache,
    MoodleEnrollment,
    Skill,
    StaffingRole,
    StaffingRoleCompetency,
    StaffingRoleTest,
    User,
    ensure_assessment_tables,
)
from db import get_db
from dependencies import get_current_user, require_hr_or_admin, require_management_or_hr
from hr_competencies_service import (
    calculate_age,
    effective_document_status,
    evaluate_competency_for_user,
    evaluate_formal_requirements,
    evaluate_role_gap,
    is_document_expired,
)
from moodle_api import MoodleAPIError, enrol_user_in_moodle_course, list_moodle_courses, moodle_sync_enabled
from schemas_hr_staffing import (
    AssessmentTestCreate,
    AssessmentTestUpdate,
    CompetencyCreate,
    CompetencyCriterionInput,
    CompetencyUpdate,
    EmployeeCriterionUpdate,
    EmployeeDocumentCreate,
    EmployeeDocumentUpdate,
    EmployeeProfileUpdate,
    StaffingRoleCreate,
    StaffingRoleUpdate,
    TestAssignRequest,
    TestAssignmentPatchRequest,
    _validate_competency_rules,
)

router = APIRouter(prefix="/hr", tags=["hr-staffing"])

MAX_DOCUMENT_FILE_BYTES = 15 * 1024 * 1024  # 15 MB


def _hr_documents_root() -> Path:
    raw = os.environ.get("HR_DOCUMENTS_DIR", "backend_data/hr_documents")
    root = Path(raw).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sanitize_filename(raw_name: str | None) -> str:
    decoded = unquote(raw_name or "").strip()
    base = Path(decoded.replace("\\", "/")).name
    cleaned = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", "_", base).strip(" .")
    if not cleaned:
        return "document.bin"
    return cleaned[:200]


def _resolve_stored_file(rel_path: str | None) -> Path | None:
    if not rel_path:
        return None
    root = _hr_documents_root()
    candidate = (root / rel_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _delete_stored_file(rel_path: str | None) -> None:
    target = _resolve_stored_file(rel_path)
    if target and target.is_file():
        try:
            target.unlink()
        except OSError:
            pass


def _user_display_name(user: User | None) -> str | None:
    if user is None:
        return None
    full = f"{user.first_name} {user.last_name}".strip()
    return full or user.name or user.username


def _managed_department_ids(db: Session, manager_id: int) -> list[int]:
    return [did for (did,) in db.query(Department.id).filter(Department.manager_id == manager_id).all()]


def _can_manager_view_user(db: Session, manager: User, target: User) -> bool:
    if target.id == manager.id:
        return True
    if target.manager_id == manager.id:
        return True
    managed_depts = _managed_department_ids(db, manager.id)
    return bool(managed_depts and target.department_id in managed_depts)


def _serialize_criterion(c: CompetencyCriterion) -> dict[str, Any]:
    return {
        "id": c.id,
        "competency_id": c.competency_id,
        "criterion_type": c.criterion_type,
        "title": c.title,
        "description": c.description or "",
        "is_mandatory": bool(c.is_mandatory),
        "points": int(c.points or 0),
        "moodle_course_id": c.moodle_course_id,
        "moodle_course_name": c.moodle_course_name,
        "required_months": c.required_months,
        "document_type_label": c.document_type_label,
        "target_duration_days": c.target_duration_days,
        "order_index": int(c.order_index or 0),
    }


def _serialize_competency(comp: Competency, roles_count: int = 0) -> dict[str, Any]:
    criteria = list(comp.criteria or [])
    mandatory_count = sum(1 for c in criteria if c.is_mandatory)
    optional_items = [c for c in criteria if not c.is_mandatory]
    optional_points_sum = sum(int(c.points or 0) for c in optional_items)
    by_type: dict[str, int] = defaultdict(int)
    for c in criteria:
        by_type[c.criterion_type] += 1
    return {
        "id": comp.id,
        "name": comp.name,
        "grade_label": comp.grade_label or "",
        "category": comp.category or "",
        "description": comp.description or "",
        "rule_mode": comp.rule_mode,
        "min_optional_points": int(comp.min_optional_points or 0),
        "min_optional_count": int(comp.min_optional_count or 0),
        "skill_id": comp.skill_id,
        "criteria_count": len(criteria),
        "mandatory_count": mandatory_count,
        "optional_count": len(optional_items),
        "optional_points_sum": optional_points_sum,
        "criteria_by_type": dict(by_type),
        "roles_count": roles_count,
        "criteria": [_serialize_criterion(c) for c in criteria],
        "created_at": comp.created_at.isoformat() if comp.created_at else None,
        "updated_at": comp.updated_at.isoformat() if comp.updated_at else None,
    }


def _serialize_staffing_role(role: StaffingRole, filled_count: int = 0) -> dict[str, Any]:
    headcount = int(role.headcount or 1)
    return {
        "id": role.id,
        "department_id": role.department_id,
        "department_name": role.department.name if role.department else None,
        "title": role.title,
        "headcount": headcount,
        "filled_count": filled_count,
        "vacancy_count": max(0, headcount - filled_count),
        "salary_min": role.salary_min,
        "salary_max": role.salary_max,
        "responsibilities": role.responsibilities or "",
        "req_gender": role.req_gender,
        "req_age_min": role.req_age_min,
        "req_age_max": role.req_age_max,
        "req_experience_years": role.req_experience_years,
        "req_education": role.req_education,
        "extra_requirements": role.extra_requirements or "",
        "is_active": bool(role.is_active),
        "competencies": [
            {
                "id": link.id,
                "competency_id": link.competency_id,
                "name": link.competency.name if link.competency else "",
                "grade_label": (link.competency.grade_label or "") if link.competency else "",
                "category": (link.competency.category or "") if link.competency else "",
                "is_required": bool(link.is_required),
                "priority": int(link.priority or 0),
            }
            for link in (role.role_competencies or [])
        ],
        "tests": [
            {
                "id": link.id,
                "test_id": link.test_id,
                "title": link.test.title if link.test else "",
                "test_type": link.test.test_type if link.test else "psychological",
                "passing_score": float(link.test.passing_score) if link.test else 70.0,
                "min_score": float(link.min_score) if link.min_score is not None else None,
                "effective_min_score": (
                    float(link.min_score)
                    if link.min_score is not None
                    else (float(link.test.passing_score) if link.test else 70.0)
                ),
                "is_required": bool(link.is_required),
                "moodle_course_id": link.test.moodle_course_id if link.test else None,
            }
            for link in (role.role_tests or [])
            if link.test is not None
        ],
        "created_at": role.created_at.isoformat() if role.created_at else None,
        "updated_at": role.updated_at.isoformat() if role.updated_at else None,
    }


def _serialize_document(doc: EmployeeDocument) -> dict[str, Any]:
    expired = is_document_expired(doc)
    return {
        "id": doc.id,
        "user_id": doc.user_id,
        "title": doc.title,
        "doc_type": doc.doc_type,
        "doc_number": doc.doc_number,
        "issued_at": doc.issued_at.isoformat() if doc.issued_at else None,
        "expires_at": doc.expires_at.isoformat() if doc.expires_at else None,
        "verification_status": doc.verification_status,
        "effective_status": effective_document_status(doc),
        "is_expired": expired,
        "verified_by_id": doc.verified_by_id,
        "verified_by_name": _user_display_name(doc.verified_by),
        "verified_at": doc.verified_at.isoformat() if doc.verified_at else None,
        "notes": doc.notes or "",
        "has_file": bool(doc.file_path and doc.file_name),
        "file_name": doc.file_name,
        "file_mime": doc.file_mime,
        "file_size": doc.file_size,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


def _competency_duplicate_exists(
    db: Session,
    name: str,
    grade_label: str,
    *,
    exclude_id: int | None = None,
) -> bool:
    target = (name.strip().casefold(), grade_label.strip().casefold())
    query = db.query(Competency.id, Competency.name, Competency.grade_label)
    if exclude_id is not None:
        query = query.filter(Competency.id != exclude_id)
    return any(
        ((n or "").strip().casefold(), (g or "").strip().casefold()) == target
        for _, n, g in query.all()
    )


def _resolve_moodle_course_snapshot(
    db: Session,
    item: CompetencyCriterionInput,
) -> tuple[int | None, str | None]:
    course_id = item.moodle_course_id
    course_name = (item.moodle_course_name or "").strip() or None
    if course_id is not None:
        cached = db.query(MoodleCourseCache).filter(MoodleCourseCache.id == course_id).first()
        if not cached:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Курс Moodle #{course_id} не найден в кэше",
            )
        course_name = cached.fullname or course_name
    return course_id, course_name


def _build_employee_profile(db: Session, user: User) -> dict[str, Any]:
    role: StaffingRole | None = None
    if user.staffing_role_id is not None:
        role = (
            db.query(StaffingRole)
            .options(
                joinedload(StaffingRole.department),
                joinedload(StaffingRole.role_competencies)
                .joinedload(StaffingRoleCompetency.competency)
                .joinedload(Competency.criteria),
            )
            .filter(StaffingRole.id == user.staffing_role_id)
            .first()
        )

    manager = db.query(User).filter(User.id == user.manager_id).first() if user.manager_id else None
    dept_obj = db.query(Department).filter(Department.id == user.department_id).first() if user.department_id else None

    documents = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.user_id == user.id)
        .order_by(EmployeeDocument.created_at.desc(), EmployeeDocument.id.desc())
        .all()
    )
    documents_by_id = {d.id: d for d in documents}

    records = (
        db.query(EmployeeCriterionRecord)
        .options(joinedload(EmployeeCriterionRecord.criterion))
        .filter(EmployeeCriterionRecord.user_id == user.id)
        .all()
    )
    records_by_criterion = {r.criterion_id: r for r in records}

    enrollments = (
        db.query(MoodleEnrollment)
        .filter(MoodleEnrollment.user_id == user.id)
        .order_by(MoodleEnrollment.synced_at.desc(), MoodleEnrollment.id.desc())
        .all()
    )
    enrollments_by_course = {e.course_id: e for e in enrollments}
    course_ids = list(enrollments_by_course.keys())
    courses_by_id = (
        {c.id: c for c in db.query(MoodleCourseCache).filter(MoodleCourseCache.id.in_(course_ids)).all()}
        if course_ids
        else {}
    )

    competencies_eval: list[dict[str, Any]] = []
    seen_comp_ids: set[int] = set()

    if role is not None:
        for link in role.role_competencies or []:
            if link.competency is None or link.competency_id in seen_comp_ids:
                continue
            seen_comp_ids.add(link.competency_id)
            competencies_eval.append(
                evaluate_competency_for_user(
                    link.competency,
                    records_by_criterion,
                    enrollments_by_course,
                    documents_by_id,
                    is_required=bool(link.is_required),
                )
            )

    recorded_comp_ids = {
        r.criterion.competency_id
        for r in records
        if r.criterion is not None and r.criterion.competency_id not in seen_comp_ids
    }
    if recorded_comp_ids or course_ids:
        extra_comps = (
            db.query(Competency)
            .options(joinedload(Competency.criteria))
            .filter(
                Competency.id.notin_(seen_comp_ids),
                or_(
                    Competency.id.in_(recorded_comp_ids),
                    Competency.criteria.any(and_(
                        CompetencyCriterion.criterion_type == "moodle_course",
                        CompetencyCriterion.moodle_course_id.in_(course_ids),
                    )),
                ),
            )
            .order_by(Competency.name.asc(), Competency.grade_label.asc())
            .all()
        )
        for comp in extra_comps:
            evaluated = evaluate_competency_for_user(
                comp,
                records_by_criterion,
                enrollments_by_course,
                documents_by_id,
            )
            if comp.id in recorded_comp_ids or evaluated["status"] != "missing":
                competencies_eval.append(evaluated)

    role_comps_only = [c for c in competencies_eval if c["is_required"] is not None]
    reached_role_comps = sum(1 for c in role_comps_only if c["status"] == "reached")

    moodle_courses = [
        {
            "course_id": enr.course_id,
            "course_name": courses_by_id[enr.course_id].fullname if enr.course_id in courses_by_id else f"Курс #{enr.course_id}",
            "shortname": courses_by_id[enr.course_id].shortname if enr.course_id in courses_by_id else "",
            "status": enr.status,
            "progress": enr.progress,
            "mandatory": bool(enr.mandatory),
            "completed_at": enr.completed_at.isoformat() if enr.completed_at else None,
            "grade": enr.grade,
        }
        for enr in enrollments
    ]

    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "name": _user_display_name(user),
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "is_active": bool(user.is_active),
        "moodle_id": user.moodle_id,
        "department_id": user.department_id,
        "department": dept_obj.name if dept_obj else (user.department or ""),
        "staffing_role_id": user.staffing_role_id,
        "staffing_role": (
            {
                "id": role.id,
                "title": role.title,
                "department_id": role.department_id,
                "department_name": role.department.name if role.department else None,
            }
            if role
            else None
        ),
        "position": user.position,
        "grade": user.grade,
        "manager_id": user.manager_id,
        "manager_name": _user_display_name(manager),
        "gender": user.gender,
        "birth_date": user.birth_date.isoformat() if user.birth_date else None,
        "age": calculate_age(user.birth_date),
        "experience_years": user.experience_years,
        "education_level": user.education_level,
        "employment_started_at": user.employment_started_at.isoformat() if user.employment_started_at else None,
        "hr_notes": user.hr_notes or "",
        "formal_checks": evaluate_formal_requirements(role, user),
        "documents": [_serialize_document(d) for d in documents],
        "moodle_courses": moodle_courses,
        "competencies": competencies_eval,
        "summary": {
            "role_competencies_reached": reached_role_comps,
            "role_competencies_total": len(role_comps_only),
            "documents_total": len(documents),
            "documents_verified": sum(1 for d in documents if effective_document_status(d) == "verified"),
        },
    }


# ========================== MOODLE COURSES CATALOG ==========================


@router.get("/moodle-courses")
def get_hr_moodle_courses(
    refresh: bool = Query(default=False),
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    del current_user
    cached = db.query(MoodleCourseCache).order_by(MoodleCourseCache.fullname.asc()).all()
    warning: str | None = None
    moodle_available = moodle_sync_enabled()

    if moodle_available and (refresh or not cached):
        try:
            remote_courses = list_moodle_courses()
            existing_by_id = {c.id: c for c in cached}
            now = datetime.now(timezone.utc)
            for course in remote_courses:
                cid = int(course["id"])
                if cid == 1:
                    continue
                fullname = (course.get("fullname") or "").strip() or f"Курс #{cid}"
                shortname = (course.get("shortname") or "").strip()
                if cid in existing_by_id:
                    existing_by_id[cid].fullname = fullname
                    existing_by_id[cid].shortname = shortname
                    existing_by_id[cid].synced_at = now
                else:
                    db.add(MoodleCourseCache(id=cid, fullname=fullname, shortname=shortname, synced_at=now))
            db.commit()
            cached = db.query(MoodleCourseCache).order_by(MoodleCourseCache.fullname.asc()).all()
        except MoodleAPIError as exc:
            moodle_available = False
            warning = str(exc)
    elif not moodle_available and not cached:
        warning = "Moodle не настроен — можно указать курс вручную"

    return {
        "items": [
            {"id": c.id, "fullname": c.fullname, "shortname": c.shortname or ""}
            for c in cached
        ],
        "moodle_available": moodle_available,
        "warning": warning,
    }


# ============================= STAFFING ROLES ===============================


@router.get("/staffing-roles")
def list_staffing_roles(
    department_id: int | None = None,
    search: str | None = None,
    include_inactive: bool = False,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    query = (
        db.query(StaffingRole)
        .options(
            joinedload(StaffingRole.department),
            joinedload(StaffingRole.role_competencies).joinedload(StaffingRoleCompetency.competency),
            joinedload(StaffingRole.role_tests).joinedload(StaffingRoleTest.test),
        )
        .order_by(StaffingRole.title.asc(), StaffingRole.id.asc())
    )
    if not include_inactive:
        query = query.filter(StaffingRole.is_active.is_(True))
    if department_id is not None:
        query = query.filter(StaffingRole.department_id == department_id)

    roles = query.all()
    if search and search.strip():
        needle = search.strip().casefold()
        roles = [
            r
            for r in roles
            if needle in (r.title or "").casefold()
            or needle in ((r.department.name if r.department else "") or "").casefold()
            or needle in (r.responsibilities or "").casefold()
        ]

    filled_counts = dict(
        db.query(User.staffing_role_id, func.count(User.id))
        .filter(User.staffing_role_id.isnot(None), User.is_active.is_(True))
        .group_by(User.staffing_role_id)
        .all()
    )
    return [_serialize_staffing_role(r, int(filled_counts.get(r.id, 0))) for r in roles]


@router.get("/staffing-roles/{role_id}")
def get_staffing_role(
    role_id: int,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    ensure_assessment_tables(db)
    actor: User = current_user["user"]
    role = (
        db.query(StaffingRole)
        .options(
            joinedload(StaffingRole.department),
            joinedload(StaffingRole.role_competencies).joinedload(StaffingRoleCompetency.competency),
            joinedload(StaffingRole.role_tests).joinedload(StaffingRoleTest.test),
        )
        .filter(StaffingRole.id == role_id)
        .first()
    )
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Штатная должность не найдена")

    emp_query = db.query(User).filter(User.staffing_role_id == role.id, User.is_active.is_(True))
    all_assigned = emp_query.order_by(User.last_name.asc(), User.first_name.asc()).all()
    visible_employees = (
        [u for u in all_assigned if _can_manager_view_user(db, actor, u)]
        if actor.role == "manager"
        else all_assigned
    )
    data = _serialize_staffing_role(role, len(all_assigned))
    data["employees"] = [
        {
            "id": u.id,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "name": _user_display_name(u),
            "email": u.email,
            "department": u.department or "",
            "position": u.position,
            "experience_years": u.experience_years,
        }
        for u in visible_employees
    ]
    return data


def _sync_role_competencies(
    db: Session,
    role: StaffingRole,
    items: list,
) -> None:
    deduped: list = []
    seen: set[int] = set()
    for item in items:
        if item.competency_id in seen:
            continue
        seen.add(item.competency_id)
        deduped.append(item)

    if deduped:
        existing_ids = {
            cid
            for (cid,) in db.query(Competency.id).filter(Competency.id.in_(list(seen))).all()
        }
        missing = [cid for cid in seen if cid not in existing_ids]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Компетенция не найдена (id={missing[0]})",
            )

    role.role_competencies.clear()
    db.flush()
    for idx, item in enumerate(deduped):
        role.role_competencies.append(
            StaffingRoleCompetency(
                competency_id=item.competency_id,
                is_required=bool(item.is_required),
                priority=item.priority if item.priority else idx,
            )
        )


def _sync_role_tests(
    db: Session,
    role: StaffingRole,
    items: list,
) -> None:
    deduped: list = []
    seen: set[int] = set()
    for item in items:
        if item.test_id in seen:
            continue
        seen.add(item.test_id)
        deduped.append(item)

    if deduped:
        existing_ids = {
            tid
            for (tid,) in db.query(AssessmentTest.id).filter(AssessmentTest.id.in_(list(seen))).all()
        }
        missing = [tid for tid in seen if tid not in existing_ids]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Тест не найден (id={missing[0]})",
            )

    role.role_tests.clear()
    db.flush()
    for item in deduped:
        role.role_tests.append(
            StaffingRoleTest(
                test_id=item.test_id,
                is_required=bool(item.is_required),
                min_score=item.min_score,
            )
        )


@router.post("/staffing-roles", status_code=status.HTTP_201_CREATED)
def create_staffing_role(
    payload: StaffingRoleCreate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    if payload.department_id is not None:
        if not db.query(Department).filter(Department.id == payload.department_id).first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Подразделение не найдено")

    role = StaffingRole(
        department_id=payload.department_id,
        title=payload.title.strip(),
        headcount=payload.headcount,
        salary_min=payload.salary_min,
        salary_max=payload.salary_max,
        responsibilities=(payload.responsibilities or "").strip(),
        req_gender=payload.req_gender,
        req_age_min=payload.req_age_min,
        req_age_max=payload.req_age_max,
        req_experience_years=payload.req_experience_years,
        req_education=(payload.req_education or "").strip() or None,
        extra_requirements=(payload.extra_requirements or "").strip(),
        is_active=payload.is_active,
    )
    db.add(role)
    db.flush()
    _sync_role_competencies(db, role, payload.competencies)
    _sync_role_tests(db, role, payload.tests)
    db.commit()

    loaded = (
        db.query(StaffingRole)
        .options(
            joinedload(StaffingRole.department),
            joinedload(StaffingRole.role_competencies).joinedload(StaffingRoleCompetency.competency),
            joinedload(StaffingRole.role_tests).joinedload(StaffingRoleTest.test),
        )
        .filter(StaffingRole.id == role.id)
        .first()
    )
    return _serialize_staffing_role(loaded, 0)


@router.put("/staffing-roles/{role_id}")
def update_staffing_role(
    role_id: int,
    payload: StaffingRoleUpdate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    role = (
        db.query(StaffingRole)
        .options(
            joinedload(StaffingRole.department),
            joinedload(StaffingRole.role_competencies).joinedload(StaffingRoleCompetency.competency),
            joinedload(StaffingRole.role_tests).joinedload(StaffingRoleTest.test),
        )
        .filter(StaffingRole.id == role_id)
        .first()
    )
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Штатная должность не найдена")

    fields = payload.model_fields_set
    old_title = role.title

    if "department_id" in fields:
        if payload.department_id is not None:
            if not db.query(Department).filter(Department.id == payload.department_id).first():
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Подразделение не найдено")
        role.department_id = payload.department_id

    if "title" in fields and payload.title is not None:
        role.title = payload.title.strip()
    if "headcount" in fields and payload.headcount is not None:
        role.headcount = payload.headcount
    if "salary_min" in fields:
        role.salary_min = payload.salary_min
    if "salary_max" in fields:
        role.salary_max = payload.salary_max
    if "responsibilities" in fields and payload.responsibilities is not None:
        role.responsibilities = payload.responsibilities.strip()
    if "req_gender" in fields:
        role.req_gender = payload.req_gender
    if "req_age_min" in fields:
        role.req_age_min = payload.req_age_min
    if "req_age_max" in fields:
        role.req_age_max = payload.req_age_max
    if "req_experience_years" in fields:
        role.req_experience_years = payload.req_experience_years
    if "req_education" in fields:
        role.req_education = (payload.req_education or "").strip() or None
    if "extra_requirements" in fields and payload.extra_requirements is not None:
        role.extra_requirements = payload.extra_requirements.strip()
    if "is_active" in fields and payload.is_active is not None:
        role.is_active = payload.is_active

    if role.salary_min is not None and role.salary_max is not None and role.salary_max < role.salary_min:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Максимальная зарплата не может быть меньше минимальной",
        )
    if role.req_age_min is not None and role.req_age_max is not None and role.req_age_max < role.req_age_min:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Максимальный возраст не может быть меньше минимального",
        )

    if "competencies" in fields and payload.competencies is not None:
        _sync_role_competencies(db, role, payload.competencies)
    if "tests" in fields and payload.tests is not None:
        _sync_role_tests(db, role, payload.tests)

    if role.title != old_title:
        db.query(User).filter(
            User.staffing_role_id == role.id,
            or_(User.position.is_(None), User.position == "", User.position == old_title),
        ).update({User.position: role.title}, synchronize_session=False)

    db.commit()
    db.expire_all()

    loaded = (
        db.query(StaffingRole)
        .options(
            joinedload(StaffingRole.department),
            joinedload(StaffingRole.role_competencies).joinedload(StaffingRoleCompetency.competency),
            joinedload(StaffingRole.role_tests).joinedload(StaffingRoleTest.test),
        )
        .filter(StaffingRole.id == role_id)
        .first()
    )
    filled = (
        db.query(func.count(User.id))
        .filter(User.staffing_role_id == role_id, User.is_active.is_(True))
        .scalar()
        or 0
    )
    return _serialize_staffing_role(loaded, int(filled))


@router.delete("/staffing-roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_staffing_role(
    role_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    role = db.query(StaffingRole).filter(StaffingRole.id == role_id).first()
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Штатная должность не найдена")
    db.query(User).filter(User.staffing_role_id == role.id).update(
        {User.staffing_role_id: None}, synchronize_session=False
    )
    db.query(DevelopmentPlan).filter(DevelopmentPlan.target_role_id == role.id).update(
        {DevelopmentPlan.target_role_id: None}, synchronize_session=False
    )
    db.delete(role)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _comparison_role(db: Session, role_id: int) -> StaffingRole:
    ensure_assessment_tables(db)
    role = (
        db.query(StaffingRole)
        .options(
            joinedload(StaffingRole.department),
            joinedload(StaffingRole.role_competencies)
            .joinedload(StaffingRoleCompetency.competency)
            .joinedload(Competency.criteria),
            joinedload(StaffingRole.role_tests).joinedload(StaffingRoleTest.test),
        )
        .filter(StaffingRole.id == role_id)
        .first()
    )
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Штатная должность не найдена")

    return role


def _visible_comparison_users(db: Session, actor: User):
    query = db.query(User).filter(User.is_active.is_(True))
    if actor.role == "manager":
        query = query.filter(or_(
            User.manager_id == actor.id,
            User.department_id.in_(_managed_department_ids(db, actor.id)),
        ))
    return query


def _has_formal_requirements(role: StaffingRole) -> bool:
    return any(
        [
            role.req_experience_years is not None,
            role.req_age_min is not None or role.req_age_max is not None,
            bool((role.req_education or "").strip()),
            bool(role.req_gender),
        ]
    )


def _load_comparison_data(db: Session, users: list[User]):
    user_ids = [u.id for u in users]
    role_ids = list({u.staffing_role_id for u in users if u.staffing_role_id is not None})
    dept_ids = list({u.department_id for u in users if u.department_id is not None})

    roles_by_id = (
        {r.id: r for r in db.query(StaffingRole).filter(StaffingRole.id.in_(role_ids)).all()}
        if role_ids
        else {}
    )
    depts_by_id = (
        {d.id: d for d in db.query(Department).filter(Department.id.in_(dept_ids)).all()}
        if dept_ids
        else {}
    )

    docs_by_user: dict[int, dict[int, EmployeeDocument]] = defaultdict(dict)
    for doc in db.query(EmployeeDocument).filter(EmployeeDocument.user_id.in_(user_ids)).all():
        docs_by_user[doc.user_id][doc.id] = doc

    records_by_user: dict[int, dict[int, EmployeeCriterionRecord]] = defaultdict(dict)
    for rec in db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.user_id.in_(user_ids)).all():
        records_by_user[rec.user_id][rec.criterion_id] = rec

    enrollments_by_user: dict[int, dict[int, MoodleEnrollment]] = defaultdict(dict)
    for enr in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids)).all():
        enrollments_by_user[enr.user_id][enr.course_id] = enr

    return roles_by_id, depts_by_id, docs_by_user, records_by_user, enrollments_by_user


@router.get("/staffing-roles/{role_id}/candidates")
def list_staffing_role_candidates(
    role_id: int,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    role = _comparison_role(db, role_id)
    query = _visible_comparison_users(db, actor).filter(
        User.role == "user",
        or_(User.staffing_role_id.is_(None), User.staffing_role_id != role.id),
    )
    users = query.order_by(User.last_name.asc(), User.first_name.asc()).all()
    has_formal_requirements = _has_formal_requirements(role)
    if not users:
        return {
            "role_id": role.id,
            "has_formal_requirements": has_formal_requirements,
            "candidates": [],
        }

    roles_by_id, depts_by_id, docs_by_user, records_by_user, enrollments_by_user = _load_comparison_data(db, users)

    role_comp_links = [
        link for link in (role.role_competencies or []) if link.competency is not None
    ]

    candidates = []
    for u in users:
        checks = evaluate_formal_requirements(role, u)
        formal_total = len(checks)
        formal_matched = sum(1 for ch in checks if ch["status"] == "matched")
        formal_mismatch = sum(1 for ch in checks if ch["status"] == "mismatch")
        formal_missing = formal_total - formal_matched - formal_mismatch
        mismatch_reasons = [ch["label"] for ch in checks if ch["status"] == "mismatch"]
        missing_reasons = [ch["label"] for ch in checks if ch["status"] == "missing_data"]

        u_records = records_by_user.get(u.id, {})
        u_enrollments = enrollments_by_user.get(u.id, {})
        u_docs_by_id = docs_by_user.get(u.id, {})

        comp_total = len(role_comp_links)
        comp_reached = 0
        for link in role_comp_links:
            res = evaluate_competency_for_user(
                link.competency,
                u_records,
                u_enrollments,
                u_docs_by_id,
                is_required=bool(link.is_required),
            )
            if res["status"] == "reached":
                comp_reached += 1

        current_role = roles_by_id.get(u.staffing_role_id) if u.staffing_role_id else None
        dept_name = depts_by_id[u.department_id].name if u.department_id in depts_by_id else (u.department or "")
        fits_criteria = formal_mismatch == 0
        all_formal_verified = formal_total == 0 or formal_matched == formal_total

        candidates.append(
            {
                "id": u.id,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "name": _user_display_name(u),
                "email": u.email,
                "role": u.role,
                "department_id": u.department_id,
                "department": dept_name,
                "staffing_role_id": u.staffing_role_id,
                "current_role_title": current_role.title if current_role else None,
                "position": u.position,
                "experience_years": u.experience_years,
                "age": calculate_age(u.birth_date),
                "education_level": u.education_level,
                "is_unassigned": u.staffing_role_id is None,
                "fits_criteria": fits_criteria,
                "all_formal_verified": all_formal_verified,
                "formal_matched": formal_matched,
                "formal_mismatch": formal_mismatch,
                "formal_missing": formal_missing,
                "formal_total": formal_total,
                "mismatch_reasons": mismatch_reasons,
                "missing_reasons": missing_reasons,
                "competencies_reached": comp_reached,
                "competencies_total": comp_total,
            }
        )

    candidates.sort(
        key=lambda c: (
            0 if c["fits_criteria"] else 1,
            0 if c["all_formal_verified"] else 1,
            0 if c["is_unassigned"] else 1,
            -c["formal_matched"],
            -c["competencies_reached"],
            (c["name"] or "").casefold(),
        )
    )

    return {
        "role_id": role.id,
        "has_formal_requirements": has_formal_requirements,
        "candidates": candidates,
    }


@router.get("/staffing-roles/{role_id}/gap-matrix")
def staffing_role_gap_matrix(
    role_id: int,
    scope: Literal["all", "assigned", "candidates"] = "all",
    department_id: int | None = None,
    user_ids: list[int] | None = Query(default=None),
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    role = _comparison_role(db, role_id)
    query = _visible_comparison_users(db, current_user["user"]).filter(
        or_(User.role == "user", (User.role == "manager") & (User.staffing_role_id == role.id))
    )
    if department_id is not None:
        query = query.filter(User.department_id == department_id)
    if user_ids is not None:
        query = query.filter(User.id.in_(user_ids))

    users = query.all()
    assigned_count = sum(u.staffing_role_id == role.id for u in users)
    candidates_count = len(users) - assigned_count
    if scope != "all":
        users = [u for u in users if (u.staffing_role_id == role.id) == (scope == "assigned")]

    # Штат и вакансии относятся ко всей должности, независимо от среза людей.
    filled = db.query(User).filter(User.staffing_role_id == role.id, User.is_active.is_(True)).count()
    metadata = _serialize_staffing_role(role, filled)
    metadata["has_formal_requirements"] = _has_formal_requirements(role)
    metadata["competencies"] = [
        {
            **column,
            "rule_mode": link.competency.rule_mode,
            "criteria_count": len(link.competency.criteria),
        }
        for column, link in zip(metadata["competencies"], role.role_competencies)
        if link.competency is not None
    ]

    roles, depts, docs, records, enrollments = _load_comparison_data(db, users)

    roadmap_by_user: dict[int, dict[str, Any]] = {}
    if users:
        user_ids_list = [u.id for u in users]
        plans = (
            db.query(DevelopmentPlan)
            .options(joinedload(DevelopmentPlan.items))
            .filter(
                DevelopmentPlan.target_role_id == role.id,
                DevelopmentPlan.user_id.in_(user_ids_list),
                DevelopmentPlan.status != "archived",
            )
            .all()
        )
        priority_map = {"active": 0, "draft": 1, "completed": 2}
        plans_by_user: dict[int, list[DevelopmentPlan]] = defaultdict(list)
        for p in plans:
            plans_by_user[p.user_id].append(p)
        for uid, u_plans in plans_by_user.items():
            u_plans.sort(key=lambda p: (priority_map.get(p.status, 9), -p.id))
            best = u_plans[0]
            active_items = [it for it in (best.items or []) if it.status != "skipped"]
            completed_items = sum(1 for it in active_items if it.status == "completed")
            roadmap_by_user[uid] = {
                "id": best.id,
                "status": best.status,
                "completed_items": completed_items,
                "total_items": len(active_items),
                "target_date": best.target_date.isoformat() if best.target_date else None,
            }

    rows = []
    for user in users:
        dept = depts.get(user.department_id)
        current_role = roles.get(user.staffing_role_id)
        rows.append({
            "user_id": user.id,
            "name": _user_display_name(user),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "role": user.role,
            "department_id": user.department_id,
            "department": dept.name if dept else user.department or "",
            "position": user.position,
            "staffing_role_id": user.staffing_role_id,
            "current_role_title": current_role.title if current_role else None,
            "is_assigned_to_role": user.staffing_role_id == role.id,
            "experience_years": user.experience_years,
            "education_level": user.education_level,
            "age": calculate_age(user.birth_date),
            "roadmap": roadmap_by_user.get(user.id),
            **evaluate_role_gap(role, user, records[user.id], enrollments[user.id], docs[user.id]),
        })

    rows.sort(key=lambda row: (
        -row["readiness_percent"] if row["readiness_percent"] is not None else 1,
        not row["formal"]["fits_criteria"],
        row["gaps_summary"]["total_blocking_gaps"],
        -row["strength_bonus_points"],
        not row["is_assigned_to_role"],
        (row["name"] or "").casefold(),
    ))
    scores = [row["readiness_percent"] for row in rows if row["readiness_percent"] is not None]
    return {
        "role": metadata,
        "summary": {
            "total_people": len(rows),
            "assigned_count": assigned_count,
            "candidates_count": candidates_count,
            "ready_count": sum(row["readiness_status"] == "ready" for row in rows),
            "partial_count": sum(row["readiness_status"] == "partial" for row in rows),
            "gap_count": sum(row["readiness_status"] == "gap" for row in rows),
            "avg_readiness_percent": int(sum(scores) / len(scores) + 0.5) if scores else None,
        },
        "rows": rows,
    }


# ============================== COMPETENCIES ================================


@router.get("/competencies")
def list_competencies(
    search: str | None = None,
    category: str | None = None,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    del current_user
    items = (
        db.query(Competency)
        .options(joinedload(Competency.criteria))
        .order_by(Competency.name.asc(), Competency.grade_label.asc(), Competency.id.asc())
        .all()
    )
    if category and category.strip():
        cat_target = category.strip().casefold()
        items = [c for c in items if (c.category or "").strip().casefold() == cat_target]
    if search and search.strip():
        needle = search.strip().casefold()
        items = [
            c
            for c in items
            if needle in (c.name or "").casefold()
            or needle in (c.grade_label or "").casefold()
            or needle in (c.category or "").casefold()
            or needle in (c.description or "").casefold()
        ]

    roles_counts = dict(
        db.query(StaffingRoleCompetency.competency_id, func.count(StaffingRoleCompetency.id))
        .group_by(StaffingRoleCompetency.competency_id)
        .all()
    )
    return [_serialize_competency(c, int(roles_counts.get(c.id, 0))) for c in items]


@router.get("/competencies/{competency_id}")
def get_competency(
    competency_id: int,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    del current_user
    comp = (
        db.query(Competency)
        .options(joinedload(Competency.criteria))
        .filter(Competency.id == competency_id)
        .first()
    )
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Карточка компетенции не найдена")
    roles_count = (
        db.query(func.count(StaffingRoleCompetency.id))
        .filter(StaffingRoleCompetency.competency_id == competency_id)
        .scalar()
        or 0
    )
    return _serialize_competency(comp, int(roles_count))


@router.post("/competencies", status_code=status.HTTP_201_CREATED)
def create_competency(
    payload: CompetencyCreate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    name = payload.name.strip()
    grade_label = payload.grade_label.strip()
    if _competency_duplicate_exists(db, name, grade_label):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Карточка компетенции с таким названием и разрядом уже существует",
        )
    if payload.skill_id is not None:
        if not db.query(Skill).filter(Skill.id == payload.skill_id).first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Связанный навык не найден")

    comp = Competency(
        name=name,
        grade_label=grade_label,
        category=payload.category.strip(),
        description=(payload.description or "").strip(),
        rule_mode=payload.rule_mode,
        min_optional_points=0 if payload.rule_mode == "all_required" else payload.min_optional_points,
        min_optional_count=0 if payload.rule_mode == "all_required" else payload.min_optional_count,
        skill_id=payload.skill_id,
    )
    db.add(comp)
    db.flush()

    for idx, item in enumerate(payload.criteria):
        course_id, course_name = _resolve_moodle_course_snapshot(db, item)
        db.add(
            CompetencyCriterion(
                competency_id=comp.id,
                criterion_type=item.criterion_type,
                title=item.title.strip(),
                description=(item.description or "").strip(),
                is_mandatory=True if payload.rule_mode == "all_required" else bool(item.is_mandatory),
                points=0 if (payload.rule_mode == "all_required" or item.is_mandatory) else int(item.points),
                moodle_course_id=course_id,
                moodle_course_name=course_name,
                required_months=item.required_months,
                document_type_label=(item.document_type_label or "").strip() or None,
                target_duration_days=item.target_duration_days,
                order_index=item.order_index if item.order_index else idx,
            )
        )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Карточка компетенции с таким названием и разрядом уже существует",
        ) from None

    loaded = (
        db.query(Competency)
        .options(joinedload(Competency.criteria))
        .filter(Competency.id == comp.id)
        .first()
    )
    return _serialize_competency(loaded, 0)


@router.put("/competencies/{competency_id}")
def update_competency(
    competency_id: int,
    payload: CompetencyUpdate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    comp = (
        db.query(Competency)
        .options(joinedload(Competency.criteria))
        .filter(Competency.id == competency_id)
        .first()
    )
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Карточка компетенции не найдена")

    fields = payload.model_fields_set
    new_name = payload.name.strip() if ("name" in fields and payload.name is not None) else comp.name
    new_grade = payload.grade_label.strip() if ("grade_label" in fields and payload.grade_label is not None) else (comp.grade_label or "")
    if _competency_duplicate_exists(db, new_name, new_grade, exclude_id=competency_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Карточка компетенции с таким названием и разрядом уже существует",
        )

    if "skill_id" in fields and payload.skill_id is not None:
        if not db.query(Skill).filter(Skill.id == payload.skill_id).first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Связанный навык не найден")

    new_rule_mode = payload.rule_mode if ("rule_mode" in fields and payload.rule_mode is not None) else comp.rule_mode
    new_min_points = (
        payload.min_optional_points
        if ("min_optional_points" in fields and payload.min_optional_points is not None)
        else int(comp.min_optional_points or 0)
    )
    new_min_count = (
        payload.min_optional_count
        if ("min_optional_count" in fields and payload.min_optional_count is not None)
        else int(comp.min_optional_count or 0)
    )

    if new_rule_mode == "all_required":
        new_min_points = 0
        new_min_count = 0

    criteria_for_validation = (
        payload.criteria
        if ("criteria" in fields and payload.criteria is not None)
        else [
            CompetencyCriterionInput(
                id=c.id,
                criterion_type=c.criterion_type,
                title=c.title,
                description=c.description or "",
                is_mandatory=bool(c.is_mandatory),
                points=int(c.points or 0),
                moodle_course_id=c.moodle_course_id,
                moodle_course_name=c.moodle_course_name,
                required_months=c.required_months,
                document_type_label=c.document_type_label,
                target_duration_days=c.target_duration_days,
                order_index=int(c.order_index or 0),
            )
            for c in comp.criteria
        ]
    )
    try:
        _validate_competency_rules(new_rule_mode, new_min_points, new_min_count, criteria_for_validation)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    comp.name = new_name
    comp.grade_label = new_grade
    if "category" in fields and payload.category is not None:
        comp.category = payload.category.strip()
    if "description" in fields and payload.description is not None:
        comp.description = payload.description.strip()
    if "skill_id" in fields:
        comp.skill_id = payload.skill_id
    comp.rule_mode = new_rule_mode
    comp.min_optional_points = new_min_points
    comp.min_optional_count = new_min_count

    if "criteria" in fields and payload.criteria is not None:
        existing_by_id = {c.id: c for c in comp.criteria}
        kept_ids: set[int] = set()

        for idx, item in enumerate(payload.criteria):
            course_id, course_name = _resolve_moodle_course_snapshot(db, item)
            is_mandatory = True if new_rule_mode == "all_required" else bool(item.is_mandatory)
            pts = 0 if is_mandatory else int(item.points)

            if item.id is not None and item.id in existing_by_id:
                existing = existing_by_id[item.id]
                existing.criterion_type = item.criterion_type
                existing.title = item.title.strip()
                existing.description = (item.description or "").strip()
                existing.is_mandatory = is_mandatory
                existing.points = pts
                existing.moodle_course_id = course_id
                existing.moodle_course_name = course_name
                existing.required_months = item.required_months
                existing.document_type_label = (item.document_type_label or "").strip() or None
                existing.target_duration_days = item.target_duration_days
                existing.order_index = idx
                kept_ids.add(existing.id)
            else:
                db.add(
                    CompetencyCriterion(
                        competency_id=comp.id,
                        criterion_type=item.criterion_type,
                        title=item.title.strip(),
                        description=(item.description or "").strip(),
                        is_mandatory=is_mandatory,
                        points=pts,
                        moodle_course_id=course_id,
                        moodle_course_name=course_name,
                        required_months=item.required_months,
                        document_type_label=(item.document_type_label or "").strip() or None,
                        target_duration_days=item.target_duration_days,
                        order_index=idx,
                    )
                )

        for old_id, old_criterion in existing_by_id.items():
            if old_id not in kept_ids:
                db.query(DevelopmentPlanItem).filter(
                    DevelopmentPlanItem.criterion_id == old_id
                ).update({DevelopmentPlanItem.criterion_id: None}, synchronize_session=False)
                db.query(EmployeeCriterionRecord).filter(
                    EmployeeCriterionRecord.criterion_id == old_id
                ).delete(synchronize_session=False)
                db.delete(old_criterion)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Карточка компетенции с таким названием и разрядом уже существует",
        ) from None

    db.expire_all()
    loaded = (
        db.query(Competency)
        .options(joinedload(Competency.criteria))
        .filter(Competency.id == competency_id)
        .first()
    )
    roles_count = (
        db.query(func.count(StaffingRoleCompetency.id))
        .filter(StaffingRoleCompetency.competency_id == competency_id)
        .scalar()
        or 0
    )
    return _serialize_competency(loaded, int(roles_count))


@router.delete("/competencies/{competency_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_competency(
    competency_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    comp = db.query(Competency).filter(Competency.id == competency_id).first()
    if not comp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Карточка компетенции не найдена")
    crit_ids = [cid for (cid,) in db.query(CompetencyCriterion.id).filter(CompetencyCriterion.competency_id == comp.id).all()]
    if crit_ids:
        db.query(DevelopmentPlanItem).filter(DevelopmentPlanItem.criterion_id.in_(crit_ids)).update(
            {DevelopmentPlanItem.criterion_id: None}, synchronize_session=False
        )
    db.query(DevelopmentPlanItem).filter(DevelopmentPlanItem.competency_id == comp.id).update(
        {DevelopmentPlanItem.competency_id: None}, synchronize_session=False
    )
    db.delete(comp)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ==================== EMPLOYEES DIRECTORY & PROFILES ========================


@router.get("/employees")
def list_hr_employees(
    search: str | None = None,
    department_id: int | None = None,
    staffing_role_id: int | None = None,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    query = db.query(User).filter(User.is_active.is_(True), User.role != "guest")
    if actor.role == "manager":
        managed_depts = _managed_department_ids(db, actor.id)
        if managed_depts:
            query = query.filter(
                or_(User.manager_id == actor.id, User.department_id.in_(managed_depts))
            )
        else:
            query = query.filter(User.manager_id == actor.id)
    if department_id is not None:
        query = query.filter(User.department_id == department_id)
    if staffing_role_id is not None:
        query = query.filter(User.staffing_role_id == staffing_role_id)

    users = query.order_by(User.last_name.asc(), User.first_name.asc()).all()
    if search and search.strip():
        needle = search.strip().casefold()
        users = [
            u
            for u in users
            if needle in (_user_display_name(u) or "").casefold()
            or needle in (u.email or "").casefold()
            or needle in (u.username or "").casefold()
            or needle in (u.position or "").casefold()
            or needle in (u.department or "").casefold()
        ]

    if not users:
        return []

    user_ids = [u.id for u in users]
    role_ids = list({u.staffing_role_id for u in users if u.staffing_role_id is not None})
    dept_ids = list({u.department_id for u in users if u.department_id is not None})
    mgr_ids = list({u.manager_id for u in users if u.manager_id is not None})

    roles_by_id = (
        {
            r.id: r
            for r in db.query(StaffingRole)
            .options(
                joinedload(StaffingRole.role_competencies)
                .joinedload(StaffingRoleCompetency.competency)
                .joinedload(Competency.criteria)
            )
            .filter(StaffingRole.id.in_(role_ids))
            .all()
        }
        if role_ids
        else {}
    )
    depts_by_id = (
        {d.id: d for d in db.query(Department).filter(Department.id.in_(dept_ids)).all()}
        if dept_ids
        else {}
    )
    managers_by_id = (
        {m.id: m for m in db.query(User).filter(User.id.in_(mgr_ids)).all()}
        if mgr_ids
        else {}
    )

    docs_by_user: dict[int, list[EmployeeDocument]] = defaultdict(list)
    for doc in db.query(EmployeeDocument).filter(EmployeeDocument.user_id.in_(user_ids)).all():
        docs_by_user[doc.user_id].append(doc)

    records_by_user: dict[int, dict[int, EmployeeCriterionRecord]] = defaultdict(dict)
    for rec in db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.user_id.in_(user_ids)).all():
        records_by_user[rec.user_id][rec.criterion_id] = rec

    enrollments_by_user: dict[int, dict[int, MoodleEnrollment]] = defaultdict(dict)
    for enr in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids)).all():
        enrollments_by_user[enr.user_id][enr.course_id] = enr

    items = []
    for u in users:
        u_docs = docs_by_user.get(u.id, [])
        u_docs_by_id = {d.id: d for d in u_docs}
        u_records = records_by_user.get(u.id, {})
        u_enrollments = enrollments_by_user.get(u.id, {})

        docs_verified = sum(1 for d in u_docs if effective_document_status(d) == "verified")
        docs_pending = sum(1 for d in u_docs if effective_document_status(d) == "pending")
        docs_expired = sum(1 for d in u_docs if effective_document_status(d) == "expired")

        moodle_completed = sum(
            1
            for enr in u_enrollments.values()
            if enr.completed_at is not None or enr.status == "completed" or (enr.progress or 0) >= 100
        )

        role_obj = roles_by_id.get(u.staffing_role_id) if u.staffing_role_id else None
        comp_total = 0
        comp_reached = 0
        if role_obj is not None:
            for link in role_obj.role_competencies or []:
                if link.competency is None:
                    continue
                comp_total += 1
                res = evaluate_competency_for_user(
                    link.competency, u_records, u_enrollments, u_docs_by_id, is_required=bool(link.is_required)
                )
                if res["status"] == "reached":
                    comp_reached += 1

        dept_name = depts_by_id[u.department_id].name if u.department_id in depts_by_id else (u.department or "")
        items.append({
            "id": u.id,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "name": _user_display_name(u),
            "email": u.email,
            "role": u.role,
            "department_id": u.department_id,
            "department": dept_name,
            "staffing_role_id": u.staffing_role_id,
            "staffing_role_title": role_obj.title if role_obj else None,
            "position": u.position,
            "manager_id": u.manager_id,
            "manager_name": _user_display_name(managers_by_id.get(u.manager_id)) if u.manager_id else None,
            "experience_years": u.experience_years,
            "age": calculate_age(u.birth_date),
            "documents_verified": docs_verified,
            "documents_pending": docs_pending,
            "documents_expired": docs_expired,
            "documents_total": len(u_docs),
            "competencies_reached": comp_reached,
            "competencies_total": comp_total,
            "moodle_completed_count": moodle_completed,
            "moodle_total_count": len(u_enrollments),
        })
    return items


@router.get("/employees/{user_id}/profile")
def get_employee_profile(
    user_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")

    if actor.role == "user" and actor.id != target.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Недостаточно прав для просмотра профиля")
    if actor.role == "manager" and not _can_manager_view_user(db, actor, target):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Сотрудник не относится к вашему подразделению")
    if actor.role not in ("admin", "hr", "manager", "user"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещён")

    return _build_employee_profile(db, target)


@router.put("/employees/{user_id}/profile")
def update_employee_profile(
    user_id: int,
    payload: EmployeeProfileUpdate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")

    fields = payload.model_fields_set

    if "manager_id" in fields:
        if payload.manager_id is None:
            target.manager_id = None
        elif payload.manager_id == target.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Сотрудник не может быть собственным руководителем",
            )
        else:
            if not db.query(User).filter(User.id == payload.manager_id).first():
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Руководитель не найден")
            target.manager_id = payload.manager_id

    if "department_id" in fields:
        if payload.department_id is None:
            target.department_id = None
            target.department = ""
        else:
            dept = db.query(Department).filter(Department.id == payload.department_id).first()
            if not dept:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Подразделение не найдено")
            target.department_id = dept.id
            target.department = dept.name

    if "staffing_role_id" in fields:
        if payload.staffing_role_id is None:
            target.staffing_role_id = None
        else:
            role = (
                db.query(StaffingRole)
                .options(joinedload(StaffingRole.department))
                .filter(StaffingRole.id == payload.staffing_role_id)
                .first()
            )
            if not role:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Штатная должность не найдена")
            target.staffing_role_id = role.id
            if "position" not in fields:
                target.position = role.title
            if "department_id" not in fields and target.department_id is None and role.department_id is not None:
                target.department_id = role.department_id
                target.department = role.department.name if role.department else target.department

    if "position" in fields:
        target.position = (payload.position or "").strip() or None
    if "grade" in fields:
        target.grade = (payload.grade or "").strip() or None
    if "gender" in fields:
        target.gender = payload.gender
    if "birth_date" in fields:
        target.birth_date = payload.birth_date
    if "experience_years" in fields:
        target.experience_years = payload.experience_years
    if "education_level" in fields:
        target.education_level = (payload.education_level or "").strip() or None
    if "employment_started_at" in fields:
        target.employment_started_at = payload.employment_started_at
    if "hr_notes" in fields and payload.hr_notes is not None:
        target.hr_notes = payload.hr_notes.strip()

    db.commit()
    db.refresh(target)
    return _build_employee_profile(db, target)


# ========================== EMPLOYEE DOCUMENTS ==============================


@router.post("/employees/{user_id}/documents", status_code=status.HTTP_201_CREATED)
def create_employee_document(
    user_id: int,
    payload: EmployeeDocumentCreate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    if not db.query(User).filter(User.id == user_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")

    is_verified = payload.verification_status == "verified"
    doc = EmployeeDocument(
        user_id=user_id,
        title=payload.title.strip(),
        doc_type=payload.doc_type,
        doc_number=(payload.doc_number or "").strip() or None,
        issued_at=payload.issued_at,
        expires_at=payload.expires_at,
        verification_status=payload.verification_status,
        verified_by_id=actor.id if is_verified else None,
        verified_at=datetime.now(timezone.utc) if is_verified else None,
        notes=(payload.notes or "").strip(),
    )
    db.add(doc)
    db.commit()
    loaded = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.id == doc.id)
        .first()
    )
    return _serialize_document(loaded)


@router.put("/employees/{user_id}/documents/{doc_id}")
def update_employee_document(
    user_id: int,
    doc_id: int,
    payload: EmployeeDocumentUpdate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    doc = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.id == doc_id, EmployeeDocument.user_id == user_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Документ не найден")

    fields = payload.model_fields_set
    if "title" in fields and payload.title is not None:
        doc.title = payload.title.strip()
    if "doc_type" in fields and payload.doc_type is not None:
        doc.doc_type = payload.doc_type
    if "doc_number" in fields:
        doc.doc_number = (payload.doc_number or "").strip() or None
    if "issued_at" in fields:
        doc.issued_at = payload.issued_at
    if "expires_at" in fields:
        doc.expires_at = payload.expires_at
    if "notes" in fields and payload.notes is not None:
        doc.notes = payload.notes.strip()

    if doc.issued_at and doc.expires_at and doc.expires_at < doc.issued_at:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Дата окончания срока действия не может быть раньше даты выдачи",
        )

    if "verification_status" in fields and payload.verification_status is not None:
        prev = doc.verification_status
        doc.verification_status = payload.verification_status
        if payload.verification_status == "verified" and prev != "verified":
            doc.verified_by_id = actor.id
            doc.verified_at = datetime.now(timezone.utc)
        elif payload.verification_status != "verified":
            doc.verified_by_id = None
            doc.verified_at = None

    db.commit()
    db.expire_all()
    loaded = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.id == doc_id)
        .first()
    )
    return _serialize_document(loaded)


@router.delete("/employees/{user_id}/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_employee_document(
    user_id: int,
    doc_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    doc = db.query(EmployeeDocument).filter(EmployeeDocument.id == doc_id, EmployeeDocument.user_id == user_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Документ не найден")

    old_file_path = doc.file_path
    db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.document_id == doc.id).update(
        {EmployeeCriterionRecord.document_id: None}, synchronize_session=False
    )
    db.delete(doc)
    db.commit()
    _delete_stored_file(old_file_path)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/employees/{user_id}/documents/{doc_id}/file")
async def upload_employee_document_file(
    user_id: int,
    doc_id: int,
    request: Request,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    doc = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.id == doc_id, EmployeeDocument.user_id == user_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Документ не найден")

    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Файл пуст")
    if len(raw_bytes) > MAX_DOCUMENT_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Размер файла превышает 15 МБ",
        )

    safe_name = _sanitize_filename(request.headers.get("x-file-name"))
    ext = Path(safe_name).suffix[:16]
    ext = re.sub(r"[^a-zA-Z0-9._-]", "", ext)
    mime = (request.headers.get("content-type") or "application/octet-stream").split(";")[0].strip()[:120]
    if not mime:
        mime = "application/octet-stream"

    root = _hr_documents_root()
    rel_dir = Path(f"user_{user_id}")
    abs_dir = root / rel_dir
    abs_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"doc_{doc_id}_{uuid.uuid4().hex[:12]}{ext}"
    rel_path = (rel_dir / stored_name).as_posix()
    abs_path = (root / rel_path).resolve()
    abs_path.write_bytes(raw_bytes)

    old_file_path = doc.file_path
    doc.file_name = safe_name
    doc.file_path = rel_path
    doc.file_mime = mime
    doc.file_size = len(raw_bytes)
    db.commit()
    if old_file_path and old_file_path != rel_path:
        _delete_stored_file(old_file_path)

    loaded = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.id == doc_id)
        .first()
    )
    return _serialize_document(loaded)


@router.get("/employees/{user_id}/documents/{doc_id}/file")
def download_employee_document_file(
    user_id: int,
    doc_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")

    if actor.role not in {"admin", "hr"}:
        if actor.role == "manager":
            if not _can_manager_view_user(db, actor, target):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет доступа к документу")
        elif actor.id != target.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет доступа к документу")

    doc = (
        db.query(EmployeeDocument)
        .filter(EmployeeDocument.id == doc_id, EmployeeDocument.user_id == user_id)
        .first()
    )
    if not doc or not doc.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Файл документа не найден")

    abs_path = _resolve_stored_file(doc.file_path)
    if not abs_path or not abs_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Файл отсутствует на сервере")

    filename = doc.file_name or abs_path.name
    ascii_fallback = re.sub(r"[^a-zA-Z0-9._-]", "_", filename) or "document"
    headers = {
        "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}",
    }
    return FileResponse(
        path=str(abs_path),
        media_type=doc.file_mime or "application/octet-stream",
        headers=headers,
    )


@router.delete("/employees/{user_id}/documents/{doc_id}/file")
def delete_employee_document_file(
    user_id: int,
    doc_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    doc = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.id == doc_id, EmployeeDocument.user_id == user_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Документ не найден")

    old_file_path = doc.file_path
    doc.file_name = None
    doc.file_path = None
    doc.file_mime = None
    doc.file_size = None
    db.commit()
    _delete_stored_file(old_file_path)

    loaded = (
        db.query(EmployeeDocument)
        .options(joinedload(EmployeeDocument.verified_by))
        .filter(EmployeeDocument.id == doc_id)
        .first()
    )
    return _serialize_document(loaded)


# ======================= EMPLOYEE CRITERION RECORDS =========================


@router.put("/employees/{user_id}/criteria/{criterion_id}")
def upsert_employee_criterion_record(
    user_id: int,
    criterion_id: int,
    payload: EmployeeCriterionUpdate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")

    criterion = (
        db.query(CompetencyCriterion)
        .options(joinedload(CompetencyCriterion.competency).joinedload(Competency.criteria))
        .filter(CompetencyCriterion.id == criterion_id)
        .first()
    )
    if not criterion:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Условие компетенции не найдено")

    fields = payload.model_fields_set
    if "document_id" in fields and payload.document_id is not None:
        doc = (
            db.query(EmployeeDocument)
            .filter(EmployeeDocument.id == payload.document_id, EmployeeDocument.user_id == user_id)
            .first()
        )
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Выбранный документ не принадлежит данному сотруднику или не найден",
            )

    record = (
        db.query(EmployeeCriterionRecord)
        .filter(
            EmployeeCriterionRecord.user_id == user_id,
            EmployeeCriterionRecord.criterion_id == criterion_id,
        )
        .first()
    )
    if record is None:
        record = EmployeeCriterionRecord(
            user_id=user_id,
            criterion_id=criterion_id,
            status=payload.status,
            source_type="document" if (criterion.criterion_type == "document" and payload.document_id) else "manual",
            document_id=payload.document_id if "document_id" in fields else None,
            confirmed_by_id=actor.id if payload.status == "completed" else None,
            confirmed_at=datetime.now(timezone.utc) if payload.status == "completed" else None,
            notes=(payload.notes or "").strip(),
        )
        db.add(record)
    else:
        record.status = payload.status
        if "document_id" in fields:
            record.document_id = payload.document_id
        record.source_type = (
            "document" if (criterion.criterion_type == "document" and record.document_id) else "manual"
        )
        if "notes" in fields and payload.notes is not None:
            record.notes = payload.notes.strip()
        if payload.status == "completed":
            record.confirmed_by_id = actor.id
            record.confirmed_at = datetime.now(timezone.utc)
        else:
            record.confirmed_by_id = None
            record.confirmed_at = None

    db.commit()

    comp = criterion.competency
    crit_ids = [c.id for c in comp.criteria]
    records_map = {
        r.criterion_id: r
        for r in db.query(EmployeeCriterionRecord)
        .filter(
            EmployeeCriterionRecord.user_id == user_id,
            EmployeeCriterionRecord.criterion_id.in_(crit_ids),
        )
        .all()
    }
    enrollments_map = {
        e.course_id: e
        for e in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id == user_id).all()
    }
    docs_map = {
        d.id: d
        for d in db.query(EmployeeDocument).filter(EmployeeDocument.user_id == user_id).all()
    }
    link = (
        db.query(StaffingRoleCompetency)
        .filter(
            StaffingRoleCompetency.staffing_role_id == target.staffing_role_id,
            StaffingRoleCompetency.competency_id == comp.id,
        )
        .first()
        if target.staffing_role_id
        else None
    )
    return evaluate_competency_for_user(
        comp,
        records_map,
        enrollments_map,
        docs_map,
        is_required=bool(link.is_required) if link else None,
    )


# ==================== ASSESSMENT TESTS & 1-ON-1 COMPARISON ====================


def _resolve_test_state(
    assignment: EmployeeTestAssignment | None,
    test: AssessmentTest,
    moodle_enr: MoodleEnrollment | None = None,
    *,
    min_score_override: float | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    ref_today = today or date.today()
    min_score = float(min_score_override if min_score_override is not None else (test.passing_score or 70.0))

    raw_status = assignment.status if assignment is not None else "not_assigned"
    score: float | None = float(assignment.score) if (assignment is not None and assignment.score is not None) else None
    completed_at = assignment.completed_at if assignment is not None else None
    due_date = assignment.due_date if assignment is not None else None

    # Синхронизация из MoodleEnrollment, если тест связан с курсом Moodle
    if test.moodle_course_id is not None and moodle_enr is not None:
        if moodle_enr.grade is not None and score is None:
            score = round(float(moodle_enr.grade), 1)
        if moodle_enr.status == "completed" or moodle_enr.completed_at is not None:
            raw_status = "completed"
            if completed_at is None:
                completed_at = moodle_enr.completed_at
            if score is None and moodle_enr.progress is not None:
                score = round(float(moodle_enr.progress), 1)
        elif moodle_enr.status == "in_progress" and raw_status in ("not_assigned", "assigned"):
            raw_status = "in_progress"
        elif raw_status == "not_assigned":
            raw_status = "assigned"

    is_overdue = bool(
        raw_status in ("assigned", "in_progress", "overdue")
        and due_date is not None
        and due_date < ref_today
    )
    effective_status = "overdue" if is_overdue else raw_status

    passed = bool(
        effective_status == "completed"
        and (score is None or score >= min_score)
    )
    failed = bool(
        effective_status == "completed"
        and score is not None
        and score < min_score
    )
    is_lagging = bool(is_overdue or failed or effective_status in ("assigned", "in_progress"))

    return {
        "assignment_id": assignment.id if assignment is not None else None,
        "status": effective_status,
        "score": round(score, 1) if score is not None else None,
        "min_score": round(min_score, 1),
        "passed": passed,
        "failed": failed,
        "is_overdue": is_overdue,
        "is_lagging": is_lagging,
        "due_date": due_date.isoformat() if due_date else None,
        "completed_at": completed_at.isoformat() if completed_at else None,
        "notes": (assignment.notes or "") if assignment is not None else "",
    }


def _serialize_test_catalog_item(test: AssessmentTest, roles_count: int = 0) -> dict[str, Any]:
    return {
        "id": test.id,
        "title": test.title,
        "test_type": test.test_type,
        "description": test.description or "",
        "passing_score": float(test.passing_score if test.passing_score is not None else 70.0),
        "moodle_course_id": test.moodle_course_id,
        "moodle_course_name": test.moodle_course.fullname if test.moodle_course else None,
        "is_active": bool(test.is_active),
        "roles_count": roles_count,
        "created_at": test.created_at.isoformat() if test.created_at else None,
        "updated_at": test.updated_at.isoformat() if test.updated_at else None,
    }


@router.get("/tests")
def list_assessment_tests(
    test_type: Literal["all", "psychological", "professional"] = "all",
    search: str | None = None,
    include_inactive: bool = False,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    query = (
        db.query(AssessmentTest)
        .options(joinedload(AssessmentTest.moodle_course))
        .order_by(AssessmentTest.test_type.asc(), AssessmentTest.title.asc(), AssessmentTest.id.asc())
    )
    if not include_inactive:
        query = query.filter(AssessmentTest.is_active.is_(True))
    if test_type != "all":
        query = query.filter(AssessmentTest.test_type == test_type)
    tests = query.all()
    if search and search.strip():
        needle = search.strip().casefold()
        tests = [
            t
            for t in tests
            if needle in (t.title or "").casefold() or needle in (t.description or "").casefold()
        ]
    role_counts = dict(
        db.query(StaffingRoleTest.test_id, func.count(StaffingRoleTest.id))
        .group_by(StaffingRoleTest.test_id)
        .all()
    )
    return [_serialize_test_catalog_item(t, int(role_counts.get(t.id, 0))) for t in tests]


@router.get("/tests/statistics")
def get_assessment_tests_statistics(
    test_type: Literal["all", "psychological", "professional"] = "all",
    test_id: int | None = None,
    attention_only: bool = False,
    department_id: int | None = None,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    """Статистика по психологическим и профессиональным тестам: кто прошёл, кто отстаёт."""
    ensure_assessment_tables(db)
    actor: User = current_user["user"]
    today = date.today()

    users_query = _visible_comparison_users(db, actor).filter(User.role.in_(["user", "manager"]))
    if department_id is not None:
        users_query = users_query.filter(User.department_id == department_id)
    visible_users = users_query.order_by(User.last_name.asc(), User.first_name.asc()).all()
    visible_by_id = {u.id: u for u in visible_users}
    visible_ids = list(visible_by_id.keys())

    dept_ids = list({u.department_id for u in visible_users if u.department_id is not None})
    depts_by_id = (
        {d.id: d.name for d in db.query(Department).filter(Department.id.in_(dept_ids)).all()}
        if dept_ids
        else {}
    )

    tests_query = (
        db.query(AssessmentTest)
        .options(joinedload(AssessmentTest.moodle_course))
        .filter(AssessmentTest.is_active.is_(True))
        .order_by(AssessmentTest.test_type.asc(), AssessmentTest.title.asc(), AssessmentTest.id.asc())
    )
    if test_type != "all":
        tests_query = tests_query.filter(AssessmentTest.test_type == test_type)
    tests = tests_query.all()

    assignments = (
        db.query(EmployeeTestAssignment)
        .filter(EmployeeTestAssignment.user_id.in_(visible_ids))
        .all()
        if visible_ids
        else []
    )
    assignments_by_test: dict[int, list[EmployeeTestAssignment]] = defaultdict(list)
    for a in assignments:
        assignments_by_test[a.test_id].append(a)

    enrollments = (
        db.query(MoodleEnrollment)
        .filter(MoodleEnrollment.user_id.in_(visible_ids))
        .all()
        if visible_ids
        else []
    )
    enr_map: dict[tuple[int, int], MoodleEnrollment] = {
        (e.user_id, e.course_id): e for e in enrollments
    }

    role_links_by_test: dict[int, list[str]] = defaultdict(list)
    for link in (
        db.query(StaffingRoleTest)
        .options(joinedload(StaffingRoleTest.staffing_role))
        .all()
    ):
        if link.staffing_role is not None:
            role_links_by_test[link.test_id].append(link.staffing_role.title)

    test_summaries: list[dict[str, Any]] = []
    rosters_by_test: dict[int, list[dict[str, Any]]] = {}

    total_assignments = 0
    total_completed = 0
    total_passed = 0
    total_overdue = 0
    total_failed = 0
    total_in_progress = 0
    all_scores: list[float] = []

    for test in tests:
        t_assignments = assignments_by_test.get(test.id, [])
        seen_uids = {a.user_id for a in t_assignments}
        # Учитываем также MoodleEnrollment напрямую, если тест привязан к курсу Moodle
        extra_uids: list[int] = []
        if test.moodle_course_id is not None:
            for uid in visible_ids:
                if uid not in seen_uids and (uid, test.moodle_course_id) in enr_map:
                    extra_uids.append(uid)

        roster: list[dict[str, Any]] = []
        t_passed = 0
        t_failed = 0
        t_overdue = 0
        t_in_progress = 0
        t_completed = 0
        t_scores: list[float] = []

        for a in t_assignments:
            u = visible_by_id.get(a.user_id)
            if u is None:
                continue
            m_enr = enr_map.get((u.id, test.moodle_course_id)) if test.moodle_course_id else None
            st = _resolve_test_state(a, test, m_enr, today=today)
            if st["status"] == "completed":
                t_completed += 1
            if st["passed"]:
                t_passed += 1
            if st["failed"]:
                t_failed += 1
            if st["is_overdue"]:
                t_overdue += 1
            if st["status"] in ("assigned", "in_progress"):
                t_in_progress += 1
            if st["score"] is not None:
                t_scores.append(st["score"])
                all_scores.append(st["score"])
            roster.append({
                "user_id": u.id,
                "name": _user_display_name(u),
                "email": u.email,
                "department": depts_by_id.get(u.department_id, u.department or ""),
                "position": u.position or "",
                **st,
            })

        for uid in extra_uids:
            u = visible_by_id[uid]
            m_enr = enr_map.get((uid, test.moodle_course_id))
            st = _resolve_test_state(None, test, m_enr, today=today)
            if st["status"] == "completed":
                t_completed += 1
            if st["passed"]:
                t_passed += 1
            if st["failed"]:
                t_failed += 1
            if st["is_overdue"]:
                t_overdue += 1
            if st["status"] in ("assigned", "in_progress"):
                t_in_progress += 1
            if st["score"] is not None:
                t_scores.append(st["score"])
                all_scores.append(st["score"])
            roster.append({
                "user_id": u.id,
                "name": _user_display_name(u),
                "email": u.email,
                "department": depts_by_id.get(u.department_id, u.department or ""),
                "position": u.position or "",
                **st,
            })

        # Сортируем: сначала отстающие (просроченные -> ниже порога -> в процессе/назначен), затем прошедшие
        def _roster_sort_key(row: dict[str, Any]):
            if row["is_overdue"]:
                prio = 0
            elif row["failed"]:
                prio = 1
            elif row["status"] in ("assigned", "in_progress"):
                prio = 2
            else:
                prio = 3
            return (prio, row["score"] if row["score"] is not None else -1.0, (row["name"] or "").casefold())

        roster.sort(key=_roster_sort_key)
        lagging_count = t_overdue + t_failed + t_in_progress
        assigned_count = len(roster)
        needs_attention = bool(t_overdue > 0 or t_failed > 0 or (assigned_count > 0 and t_passed < assigned_count))

        total_assignments += assigned_count
        total_completed += t_completed
        total_passed += t_passed
        total_overdue += t_overdue
        total_failed += t_failed
        total_in_progress += t_in_progress

        summary_item = {
            **_serialize_test_catalog_item(test, len(role_links_by_test.get(test.id, []))),
            "linked_roles": role_links_by_test.get(test.id, []),
            "assigned_count": assigned_count,
            "completed_count": t_completed,
            "passed_count": t_passed,
            "failed_count": t_failed,
            "overdue_count": t_overdue,
            "in_progress_count": t_in_progress,
            "lagging_count": lagging_count,
            "completion_rate": round((t_passed / assigned_count) * 100) if assigned_count else None,
            "avg_score": round(sum(t_scores) / len(t_scores), 1) if t_scores else None,
            "needs_attention": needs_attention,
        }
        rosters_by_test[test.id] = roster
        if not attention_only or needs_attention:
            test_summaries.append(summary_item)

    # Приоритет тестам с отстающими/просрочками
    test_summaries.sort(
        key=lambda item: (
            0 if item["overdue_count"] > 0 or item["failed_count"] > 0 else (1 if item["lagging_count"] > 0 else 2),
            -item["assigned_count"],
            item["title"].casefold(),
        )
    )

    selected_summary = None
    if test_id is not None:
        selected_summary = next((t for t in test_summaries if t["id"] == test_id), None)
    if selected_summary is None and test_summaries:
        selected_summary = test_summaries[0]

    selected_detail = (
        {
            **selected_summary,
            "employees": rosters_by_test.get(selected_summary["id"], []),
        }
        if selected_summary is not None
        else None
    )

    return {
        "summary": {
            "total_tests": len(tests),
            "psychological_tests": sum(1 for t in tests if t.test_type == "psychological"),
            "professional_tests": sum(1 for t in tests if t.test_type == "professional"),
            "total_assignments": total_assignments,
            "completed_count": total_completed,
            "passed_count": total_passed,
            "failed_count": total_failed,
            "overdue_count": total_overdue,
            "in_progress_count": total_in_progress,
            "lagging_count": total_overdue + total_failed + total_in_progress,
            "avg_score": round(sum(all_scores) / len(all_scores), 1) if all_scores else None,
        },
        "tests": test_summaries,
        "selected_test": selected_detail,
    }


@router.post("/tests", status_code=status.HTTP_201_CREATED)
def create_assessment_test(
    payload: AssessmentTestCreate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    if payload.moodle_course_id is not None:
        if not db.query(MoodleCourseCache).filter(MoodleCourseCache.id == payload.moodle_course_id).first():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Курс Moodle #{payload.moodle_course_id} не найден в кэше",
            )
    test = AssessmentTest(
        title=payload.title.strip(),
        test_type=payload.test_type,
        description=(payload.description or "").strip(),
        passing_score=float(payload.passing_score),
        moodle_course_id=payload.moodle_course_id,
        is_active=bool(payload.is_active),
    )
    db.add(test)
    db.commit()
    loaded = (
        db.query(AssessmentTest)
        .options(joinedload(AssessmentTest.moodle_course))
        .filter(AssessmentTest.id == test.id)
        .first()
    )
    return _serialize_test_catalog_item(loaded, 0)


@router.put("/tests/{test_id}")
def update_assessment_test(
    test_id: int,
    payload: AssessmentTestUpdate,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    test = (
        db.query(AssessmentTest)
        .options(joinedload(AssessmentTest.moodle_course))
        .filter(AssessmentTest.id == test_id)
        .first()
    )
    if not test:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тест не найден")

    fields = payload.model_fields_set
    if "title" in fields and payload.title is not None:
        test.title = payload.title.strip()
    if "test_type" in fields and payload.test_type is not None:
        test.test_type = payload.test_type
    if "description" in fields and payload.description is not None:
        test.description = payload.description.strip()
    if "passing_score" in fields and payload.passing_score is not None:
        test.passing_score = float(payload.passing_score)
    if "is_active" in fields and payload.is_active is not None:
        test.is_active = bool(payload.is_active)
    if "moodle_course_id" in fields:
        if payload.moodle_course_id is not None:
            if not db.query(MoodleCourseCache).filter(MoodleCourseCache.id == payload.moodle_course_id).first():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Курс Moodle #{payload.moodle_course_id} не найден в кэше",
                )
        test.moodle_course_id = payload.moodle_course_id

    db.commit()
    db.refresh(test)
    roles_count = db.query(func.count(StaffingRoleTest.id)).filter(StaffingRoleTest.test_id == test.id).scalar() or 0
    return _serialize_test_catalog_item(test, int(roles_count))


@router.delete("/tests/{test_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assessment_test(
    test_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    test = db.query(AssessmentTest).filter(AssessmentTest.id == test_id).first()
    if not test:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тест не найден")
    db.delete(test)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/tests/{test_id}/assign", status_code=status.HTTP_201_CREATED)
def assign_assessment_test(
    test_id: int,
    payload: TestAssignRequest,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    ensure_assessment_tables(db)
    actor: User = current_user["user"]
    test = db.query(AssessmentTest).filter(AssessmentTest.id == test_id).first()
    if not test:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Тест не найден")

    unique_ids = list(dict.fromkeys(payload.user_ids))
    users = db.query(User).filter(User.id.in_(unique_ids), User.is_active.is_(True)).all()
    users_by_id = {u.id: u for u in users}
    missing = [uid for uid in unique_ids if uid not in users_by_id]
    if missing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Пользователь не найден (id={missing[0]})")

    if actor.role == "manager":
        for u in users:
            if not _can_manager_view_user(db, actor, u):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Сотрудник не относится к вашему подразделению",
                )

    created_count = 0
    updated_count = 0
    moodle_warnings: list[str] = []
    now = datetime.now(timezone.utc)

    for uid in unique_ids:
        u = users_by_id[uid]
        existing = (
            db.query(EmployeeTestAssignment)
            .filter(EmployeeTestAssignment.user_id == uid, EmployeeTestAssignment.test_id == test_id)
            .first()
        )
        if existing is None:
            db.add(
                EmployeeTestAssignment(
                    user_id=uid,
                    test_id=test_id,
                    status="assigned",
                    due_date=payload.due_date,
                    assigned_by_id=actor.id,
                    notes=(payload.notes or "").strip(),
                )
            )
            created_count += 1
        else:
            if payload.due_date is not None:
                existing.due_date = payload.due_date
            if payload.notes and payload.notes.strip():
                existing.notes = payload.notes.strip()
            existing.assigned_by_id = actor.id
            updated_count += 1

        if payload.enrol_moodle and test.moodle_course_id is not None:
            existing_enr = (
                db.query(MoodleEnrollment)
                .filter(MoodleEnrollment.user_id == uid, MoodleEnrollment.course_id == test.moodle_course_id)
                .first()
            )
            due_utc = (
                datetime(payload.due_date.year, payload.due_date.month, payload.due_date.day, 23, 59, 59, tzinfo=timezone.utc)
                if payload.due_date
                else None
            )
            if existing_enr is None:
                db.add(
                    MoodleEnrollment(
                        user_id=uid,
                        course_id=test.moodle_course_id,
                        enrolled_at=now,
                        due_at=due_utc,
                        mandatory=True,
                        status="not_started",
                        progress=0.0,
                    )
                )
            elif due_utc is not None:
                existing_enr.due_at = due_utc

            if moodle_sync_enabled():
                if u.moodle_id:
                    try:
                        enrol_user_in_moodle_course(
                            moodle_user_id=u.moodle_id,
                            course_id=test.moodle_course_id,
                            timeend=int(due_utc.timestamp()) if due_utc else None,
                        )
                    except Exception as exc:
                        moodle_warnings.append(f"{_user_display_name(u)}: {exc}")
                else:
                    moodle_warnings.append(f"{_user_display_name(u)}: не привязан Moodle ID (создано локальное назначение)")

    db.commit()
    return {
        "test_id": test_id,
        "assigned_new": created_count,
        "updated_existing": updated_count,
        "moodle_warnings": moodle_warnings,
    }


@router.patch("/test-assignments/{assignment_id}")
def patch_test_assignment(
    assignment_id: int,
    payload: TestAssignmentPatchRequest,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    ensure_assessment_tables(db)
    actor: User = current_user["user"]
    assignment = (
        db.query(EmployeeTestAssignment)
        .options(joinedload(EmployeeTestAssignment.user), joinedload(EmployeeTestAssignment.test))
        .filter(EmployeeTestAssignment.id == assignment_id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Назначение теста не найдено")

    if actor.role == "manager" and assignment.user and not _can_manager_view_user(db, actor, assignment.user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Сотрудник не относится к вашему подразделению")

    fields = payload.model_fields_set
    if "score" in fields:
        assignment.score = float(payload.score) if payload.score is not None else None
        if payload.score is not None and "status" not in fields:
            assignment.status = "completed"
            assignment.completed_at = datetime.now(timezone.utc)
    if "status" in fields and payload.status is not None:
        assignment.status = payload.status
        if payload.status == "completed":
            if assignment.completed_at is None:
                assignment.completed_at = datetime.now(timezone.utc)
        else:
            assignment.completed_at = None
    if "due_date" in fields:
        assignment.due_date = payload.due_date
    if "notes" in fields and payload.notes is not None:
        assignment.notes = payload.notes.strip()

    db.commit()
    db.refresh(assignment)
    m_enr = (
        db.query(MoodleEnrollment)
        .filter(
            MoodleEnrollment.user_id == assignment.user_id,
            MoodleEnrollment.course_id == assignment.test.moodle_course_id,
        )
        .first()
        if (assignment.test and assignment.test.moodle_course_id)
        else None
    )
    return {
        "id": assignment.id,
        "user_id": assignment.user_id,
        "test_id": assignment.test_id,
        **_resolve_test_state(assignment, assignment.test, m_enr),
    }


@router.delete("/test-assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_test_assignment(
    assignment_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    ensure_assessment_tables(db)
    assignment = db.query(EmployeeTestAssignment).filter(EmployeeTestAssignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Назначение теста не найдено")
    db.delete(assignment)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/employees/compare")
def compare_employees_for_target_role(
    target_role_id: int = Query(..., ge=1),
    user_ids: str = Query(..., description="ID сотрудников через запятую (например, 2,3)"),
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    """Сравнение сотрудников 1-на-1 (до 4 человек) под выбранную желаемую/целевую должность с тестами."""
    ensure_assessment_tables(db)
    actor: User = current_user["user"]
    today = date.today()

    parsed_ids: list[int] = []
    for raw in user_ids.split(","):
        cleaned = raw.strip()
        if not cleaned:
            continue
        try:
            uid = int(cleaned)
        except ValueError:
            raise HTTPException(status_code=400, detail="Некорректный формат списка user_ids") from None
        if uid not in parsed_ids:
            parsed_ids.append(uid)

    if not parsed_ids:
        raise HTTPException(status_code=400, detail="Укажите хотя бы одного сотрудника для сравнения")
    if len(parsed_ids) > 4:
        raise HTTPException(status_code=400, detail="За один раз можно сравнить не более 4 сотрудников")

    role = _comparison_role(db, target_role_id)
    users = (
        _visible_comparison_users(db, actor)
        .filter(User.id.in_(parsed_ids))
        .all()
    )
    users_by_id = {u.id: u for u in users}
    ordered_users = [users_by_id[uid] for uid in parsed_ids if uid in users_by_id]
    if len(ordered_users) != len(parsed_ids):
        raise HTTPException(status_code=404, detail="Один или несколько выбранных сотрудников не найдены или недоступны")

    roles_by_id, depts_by_id, docs_by_user, records_by_user, enrollments_by_user = _load_comparison_data(db, ordered_users)

    all_assignments = (
        db.query(EmployeeTestAssignment)
        .options(joinedload(EmployeeTestAssignment.test))
        .filter(EmployeeTestAssignment.user_id.in_(parsed_ids))
        .all()
    )
    assignments_by_user: dict[int, dict[int, EmployeeTestAssignment]] = defaultdict(dict)
    for a in all_assignments:
        assignments_by_user[a.user_id][a.test_id] = a

    role_tests = [link for link in (role.role_tests or []) if link.test is not None]
    role_test_ids = {link.test_id for link in role_tests}

    candidates_out: list[dict[str, Any]] = []
    for u in ordered_users:
        u_records = records_by_user.get(u.id, {})
        u_enrollments = enrollments_by_user.get(u.id, {})
        u_docs = docs_by_user.get(u.id, {})
        u_assignments = assignments_by_user.get(u.id, {})

        gap_eval = evaluate_role_gap(role, u, u_records, u_enrollments, u_docs, today=today)
        comp_readiness = gap_eval["readiness_percent"]  # int | None

        role_test_results: list[dict[str, Any]] = []
        for link in role_tests:
            test = link.test
            m_enr = u_enrollments.get(test.moodle_course_id) if test.moodle_course_id else None
            st = _resolve_test_state(
                u_assignments.get(test.id),
                test,
                m_enr,
                min_score_override=link.min_score,
                today=today,
            )
            role_test_results.append({
                "test_id": test.id,
                "title": test.title,
                "test_type": test.test_type,
                "is_required": bool(link.is_required),
                "moodle_course_id": test.moodle_course_id,
                **st,
            })

        other_tests: list[dict[str, Any]] = []
        for tid, a in u_assignments.items():
            if tid in role_test_ids or a.test is None:
                continue
            m_enr = u_enrollments.get(a.test.moodle_course_id) if a.test.moodle_course_id else None
            st = _resolve_test_state(a, a.test, m_enr, today=today)
            other_tests.append({
                "test_id": a.test.id,
                "title": a.test.title,
                "test_type": a.test.test_type,
                **st,
            })

        # Расчёт готовности по тестам целевой должности
        req_tests = [t for t in role_test_results if t["is_required"]]
        scored_tests = req_tests if req_tests else role_test_results
        if scored_tests:
            tests_passed_count = sum(1 for t in scored_tests if t["passed"])
            tests_readiness = round((tests_passed_count / len(scored_tests)) * 100)
        else:
            tests_passed_count = 0
            tests_readiness = None

        # Итоговый индекс соответствия целевой должности (компетенции + формальные + тесты)
        components: list[tuple[float, float]] = []
        if comp_readiness is not None:
            components.append((float(comp_readiness), 0.55 if tests_readiness is not None else 0.8))
        formal_checks = gap_eval["formal"]["checks"]
        if formal_checks:
            formal_pct = (gap_eval["formal"]["matched"] / len(formal_checks)) * 100.0
            components.append((formal_pct, 0.15 if tests_readiness is not None else 0.2))
        if tests_readiness is not None:
            components.append((float(tests_readiness), 0.30))

        if components:
            weight_sum = sum(w for _, w in components)
            overall_fit = round(sum(val * w for val, w in components) / weight_sum)
        else:
            overall_fit = None

        scored_values = [t["score"] for t in role_test_results if t["score"] is not None]
        avg_test_score = round(sum(scored_values) / len(scored_values), 1) if scored_values else None

        current_role = roles_by_id.get(u.staffing_role_id) if u.staffing_role_id else None
        dept_name = depts_by_id[u.department_id].name if u.department_id in depts_by_id else (u.department or "")

        candidates_out.append({
            "user_id": u.id,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "name": _user_display_name(u),
            "email": u.email,
            "department_id": u.department_id,
            "department": dept_name,
            "current_role_id": u.staffing_role_id,
            "current_role_title": current_role.title if current_role else (u.position or "Должность не указана"),
            "is_already_on_target_role": bool(u.staffing_role_id == role.id),
            "experience_years": u.experience_years,
            "education_level": u.education_level,
            "age": calculate_age(u.birth_date),
            "overall_fit_percent": overall_fit,
            "competency_readiness_percent": comp_readiness,
            "tests_readiness_percent": tests_readiness,
            "tests_passed_count": tests_passed_count,
            "tests_total_count": len(scored_tests),
            "avg_test_score": avg_test_score,
            "formal": gap_eval["formal"],
            "competencies": gap_eval["competencies"],
            "gaps_summary": gap_eval["gaps_summary"],
            "role_tests": role_test_results,
            "other_tests": other_tests,
        })

    # Определение лучшего кандидата под целевую должность
    recommended_user_id: int | None = None
    recommendation_reason: str | None = None
    if len(candidates_out) >= 2:
        ranked = sorted(
            candidates_out,
            key=lambda c: (
                c["overall_fit_percent"] if c["overall_fit_percent"] is not None else -1,
                c["competency_readiness_percent"] if c["competency_readiness_percent"] is not None else -1,
                c["tests_readiness_percent"] if c["tests_readiness_percent"] is not None else -1,
                c["avg_test_score"] if c["avg_test_score"] is not None else -1.0,
                -int(c["gaps_summary"]["total_blocking_gaps"]),
            ),
            reverse=True,
        )
        top1, top2 = ranked[0], ranked[1]
        score1 = top1["overall_fit_percent"]
        score2 = top2["overall_fit_percent"]
        if score1 is not None and (score2 is None or score1 > score2):
            recommended_user_id = top1["user_id"]
            reasons: list[str] = [f"итоговое соответствие {score1}% против {score2 if score2 is not None else 0}%"]
            if (top1["competency_readiness_percent"] or 0) > (top2["competency_readiness_percent"] or 0):
                reasons.append(
                    f"компетенции {top1['competency_readiness_percent']}% vs {top2['competency_readiness_percent'] or 0}%"
                )
            if top1["tests_readiness_percent"] is not None and (
                top2["tests_readiness_percent"] is None
                or top1["tests_readiness_percent"] > top2["tests_readiness_percent"]
            ):
                reasons.append(
                    f"тесты должности {top1['tests_passed_count']}/{top1['tests_total_count']}"
                )
            recommendation_reason = f"Лучше подходит {top1['name']}: {', '.join(reasons)}."
        elif score1 is not None and score1 == score2:
            if (top1["avg_test_score"] or -1) > (top2["avg_test_score"] or -1):
                recommended_user_id = top1["user_id"]
                recommendation_reason = (
                    f"При равном индексе ({score1}%) у {top1['name']} выше средний балл по тестам "
                    f"({top1['avg_test_score']}% против {top2['avg_test_score'] or 0}%)."
                )
            else:
                recommendation_reason = f"Кандидаты показывают равную готовность к должности ({score1}%)."

    filled_count = (
        db.query(func.count(User.id))
        .filter(User.staffing_role_id == role.id, User.is_active.is_(True))
        .scalar()
        or 0
    )

    return {
        "target_role": _serialize_staffing_role(role, int(filled_count)),
        "candidates": candidates_out,
        "recommended_user_id": recommended_user_id,
        "recommendation_reason": recommendation_reason,
    }
