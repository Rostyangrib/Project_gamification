"""REST API Модуля 3: Карты развития / траектории адаптации (HR, Руководитель, Сотрудник)."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from database import (
    Competency,
    Department,
    DevelopmentPlan,
    DevelopmentPlanItem,
    EmployeeCriterionRecord,
    EmployeeDocument,
    MoodleCourseCache,
    MoodleEnrollment,
    StaffingRole,
    StaffingRoleCompetency,
    Task,
    TaskStatus,
    TaskStatusHistory,
    User,
)
from db import get_db
from dependencies import get_current_user, require_hr_or_admin, require_management_or_hr
from hr_competencies_service import evaluate_role_gap
from hr_roadmap_service import (
    ITEM_TYPE_TO_PHASE,
    build_roadmap_draft_items,
    mark_plan_item_criterion_completed,
    recalculate_plan_target_date,
    sync_development_plan_progress,
    update_plan_completion_state,
)
from mail_yc_function import schedule_roadmap_activated_email
from ml.ai_analyzer import YandexAPIError, YandexRateLimitError, analyze_task
from moodle_api import enrol_user_in_moodle_course, moodle_sync_enabled
from routes_chat import verify_task_assessment_selection
from routes_hr_staffing import (
    _can_manager_view_user,
    _managed_department_ids,
    _user_display_name,
)
from schemas_hr_roadmaps import (
    RoadmapActivateRequest,
    RoadmapCreateRequest,
    RoadmapItemInput,
    RoadmapItemPatchRequest,
    RoadmapPreviewRequest,
    RoadmapTaskAssessmentSelection,
    RoadmapUpdateRequest,
)

router = APIRouter(tags=["hr-roadmaps"])

PLAN_STATUS_PRIORITY = {"active": 0, "draft": 1, "completed": 2, "archived": 3}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _load_role_full(db: Session, role_id: int) -> StaffingRole | None:
    return (
        db.query(StaffingRole)
        .options(
            joinedload(StaffingRole.department),
            joinedload(StaffingRole.role_competencies)
            .joinedload(StaffingRoleCompetency.competency)
            .joinedload(Competency.criteria),
        )
        .filter(StaffingRole.id == role_id)
        .first()
    )


def _load_plan_full(db: Session, plan_id: int) -> DevelopmentPlan | None:
    return (
        db.query(DevelopmentPlan)
        .options(
            joinedload(DevelopmentPlan.user),
            joinedload(DevelopmentPlan.target_role)
            .joinedload(StaffingRole.department),
            joinedload(DevelopmentPlan.target_role)
            .joinedload(StaffingRole.role_competencies)
            .joinedload(StaffingRoleCompetency.competency)
            .joinedload(Competency.criteria),
            joinedload(DevelopmentPlan.created_by),
            joinedload(DevelopmentPlan.activated_by),
            joinedload(DevelopmentPlan.items).joinedload(DevelopmentPlanItem.mentor),
            joinedload(DevelopmentPlan.items).joinedload(DevelopmentPlanItem.confirmed_by),
            joinedload(DevelopmentPlan.items)
            .joinedload(DevelopmentPlanItem.linked_task)
            .joinedload(Task.status),
        )
        .filter(DevelopmentPlan.id == plan_id)
        .first()
    )


def _load_user_eval_maps(
    db: Session, user_id: int
) -> tuple[dict[int, EmployeeCriterionRecord], dict[int, MoodleEnrollment], dict[int, EmployeeDocument]]:
    records = {
        rec.criterion_id: rec
        for rec in db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.user_id == user_id).all()
    }
    enrollments = {
        enr.course_id: enr
        for enr in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id == user_id).all()
    }
    docs = {
        doc.id: doc
        for doc in db.query(EmployeeDocument).filter(EmployeeDocument.user_id == user_id).all()
    }
    return records, enrollments, docs


def _resolve_default_mentor_id(db: Session, user: User, role: StaffingRole | None) -> int | None:
    if user.manager_id:
        return user.manager_id
    if role is not None and role.department is not None and role.department.manager_id:
        return role.department.manager_id
    if user.department_id:
        dept = db.query(Department).filter(Department.id == user.department_id).first()
        if dept and dept.manager_id and dept.manager_id != user.id:
            return dept.manager_id
    return None


def _find_existing_plan_summary(db: Session, user_id: int, target_role_id: int) -> dict[str, Any] | None:
    plans = (
        db.query(DevelopmentPlan)
        .options(joinedload(DevelopmentPlan.items))
        .filter(
            DevelopmentPlan.user_id == user_id,
            DevelopmentPlan.target_role_id == target_role_id,
            DevelopmentPlan.status != "archived",
        )
        .all()
    )
    if not plans:
        return None
    plans.sort(key=lambda p: (PLAN_STATUS_PRIORITY.get(p.status, 9), -p.id))
    best = plans[0]
    active_items = [it for it in (best.items or []) if it.status != "skipped"]
    completed_items = sum(1 for it in active_items if it.status == "completed")
    return {
        "id": best.id,
        "status": best.status,
        "title": best.title,
        "start_date": best.start_date.isoformat() if best.start_date else None,
        "target_date": best.target_date.isoformat() if best.target_date else None,
        "completed_items": completed_items,
        "total_items": len(active_items),
    }


def _compute_plan_metrics(items: list[DevelopmentPlanItem], plan_status: str, today: date) -> dict[str, int]:
    active_items = [it for it in items if it.status != "skipped"]
    total = len(active_items)
    completed = sum(1 for it in active_items if it.status == "completed")
    overdue = 0
    if plan_status == "active":
        overdue = sum(
            1
            for it in active_items
            if it.status not in ("completed", "skipped") and it.due_date is not None and it.due_date < today
        )
    progress_percent = round((completed / total) * 100) if total > 0 else (100 if plan_status == "completed" else 0)
    return {
        "completed_items": completed,
        "total_items": total,
        "overdue_items_count": overdue,
        "progress_percent": progress_percent,
    }


def _serialize_plan_item(
    item: DevelopmentPlanItem,
    *,
    enrollments_by_course: dict[int, MoodleEnrollment],
    plan_status: str,
    today: date,
) -> dict[str, Any]:
    moodle_progress: float | None = None
    if item.moodle_course_id and item.moodle_course_id in enrollments_by_course:
        enr = enrollments_by_course[item.moodle_course_id]
        if enr.completed_at is not None or enr.status == "completed":
            moodle_progress = 100.0
        elif enr.progress is not None:
            moodle_progress = round(float(enr.progress), 1)
        else:
            moodle_progress = 0.0

    linked_task = item.linked_task
    linked_task_status = linked_task.status.code if (linked_task and linked_task.status) else None
    linked_task_status_name = linked_task.status.name if (linked_task and linked_task.status) else None
    is_overdue = bool(
        plan_status == "active"
        and item.status not in ("completed", "skipped")
        and item.due_date is not None
        and item.due_date < today
    )

    return {
        "id": item.id,
        "plan_id": item.plan_id,
        "phase": item.phase,
        "order_index": int(item.order_index or 0),
        "competency_id": item.competency_id,
        "competency_name": item.competency_name or "",
        "criterion_id": item.criterion_id,
        "extra_criterion_ids": list(item.extra_criterion_ids or []),
        "item_type": item.item_type,
        "title": item.title,
        "description": item.description or "",
        "is_mandatory": bool(item.is_mandatory),
        "is_optional_competency": bool(item.is_optional_competency),
        "points": int(item.points or 0),
        "status": item.status,
        "planned_start_at": item.planned_start_at.isoformat() if item.planned_start_at else None,
        "due_date": item.due_date.isoformat() if item.due_date else None,
        "completed_at": item.completed_at.isoformat() if item.completed_at else None,
        "is_overdue": is_overdue,
        "moodle_course_id": item.moodle_course_id,
        "moodle_course_name": item.moodle_course_name,
        "moodle_progress": moodle_progress,
        "linked_task_id": item.linked_task_id,
        "linked_task_title": linked_task.title if linked_task else None,
        "linked_task_status": linked_task_status,
        "linked_task_status_name": linked_task_status_name,
        "linked_task_estimated_points": linked_task.estimated_points if linked_task else None,
        "linked_task_ai_analysis": linked_task.ai_analysis_metadata if linked_task else None,
        "linked_task_points_adjustment_reason": linked_task.points_adjustment_reason if linked_task else None,
        "mentor_id": item.mentor_id,
        "mentor_name": _user_display_name(item.mentor) if item.mentor else None,
        "confirmed_by_id": item.confirmed_by_id,
        "confirmed_by_name": _user_display_name(item.confirmed_by) if item.confirmed_by else None,
        "notes": item.notes or "",
    }


def _serialize_plan_detail(db: Session, plan: DevelopmentPlan, *, include_optional_choices: bool = True) -> dict[str, Any]:
    today = date.today()
    user = plan.user
    role = plan.target_role
    records, enrollments, docs = _load_user_eval_maps(db, plan.user_id)

    gap_eval = None
    current_readiness = plan.initial_readiness_percent
    formal_checks: list[dict[str, Any]] = []
    optional_choices: list[dict[str, Any]] = []

    if role is not None and user is not None:
        gap_eval = evaluate_role_gap(role, user, records, enrollments, docs, today=today)
        current_readiness = gap_eval["readiness_percent"]
        formal_checks = gap_eval["formal"]["checks"]

        if include_optional_choices and plan.status == "draft":
            selected_cids: set[int] = set()
            for it in plan.items or []:
                if it.criterion_id is not None:
                    selected_cids.add(int(it.criterion_id))
                for extra in it.extra_criterion_ids or []:
                    try:
                        selected_cids.add(int(extra))
                    except (TypeError, ValueError):
                        pass
            draft_meta = build_roadmap_draft_items(
                gap_eval,
                role,
                plan.start_date,
                include_optional_competencies=bool(plan.include_optional_competencies),
                selected_optional_criterion_ids=selected_cids,
            )
            optional_choices = draft_meta["optional_choices"]

    dept_name = user.department or "" if user else ""
    if user and user.department_id:
        dept = db.query(Department).filter(Department.id == user.department_id).first()
        if dept:
            dept_name = dept.name

    manager_name = None
    if user and user.manager_id:
        mgr = db.query(User).filter(User.id == user.manager_id).first()
        manager_name = _user_display_name(mgr)

    items = list(plan.items or [])
    metrics = _compute_plan_metrics(items, plan.status, today)
    serialized_items = [
        _serialize_plan_item(
            it,
            enrollments_by_course=enrollments,
            plan_status=plan.status,
            today=today,
        )
        for it in items
    ]

    return {
        "id": plan.id,
        "user_id": plan.user_id,
        "employee": {
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "name": _user_display_name(user),
            "email": user.email,
            "department_id": user.department_id,
            "department": dept_name,
            "position": user.position,
            "staffing_role_id": user.staffing_role_id,
            "manager_id": user.manager_id,
            "manager_name": manager_name,
            "is_assigned_to_role": bool(plan.target_role_id and user.staffing_role_id == plan.target_role_id),
        }
        if user
        else None,
        "target_role_id": plan.target_role_id,
        "target_role_title": plan.target_role_title or (role.title if role else ""),
        "title": plan.title,
        "status": plan.status,
        "start_date": plan.start_date.isoformat() if plan.start_date else None,
        "target_date": plan.target_date.isoformat() if plan.target_date else None,
        "initial_readiness_percent": plan.initial_readiness_percent,
        "current_readiness_percent": current_readiness,
        "include_optional_competencies": bool(plan.include_optional_competencies),
        "created_by_id": plan.created_by_id,
        "created_by_name": _user_display_name(plan.created_by) if plan.created_by else None,
        "activated_by_id": plan.activated_by_id,
        "activated_by_name": _user_display_name(plan.activated_by) if plan.activated_by else None,
        "activated_at": plan.activated_at.isoformat() if plan.activated_at else None,
        "completed_at": plan.completed_at.isoformat() if plan.completed_at else None,
        "notes": plan.notes or "",
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "updated_at": plan.updated_at.isoformat() if plan.updated_at else None,
        **metrics,
        "formal_checks": formal_checks,
        "optional_choices": optional_choices,
        "items": serialized_items,
    }


def _create_orm_items_from_dicts(items_data: list[dict[str, Any]]) -> list[DevelopmentPlanItem]:
    orm_items: list[DevelopmentPlanItem] = []
    for idx, data in enumerate(items_data):
        item_type = data["item_type"]
        phase = data.get("phase") or ITEM_TYPE_TO_PHASE.get(item_type, "practice")
        orm_items.append(
            DevelopmentPlanItem(
                phase=phase,
                order_index=data.get("order_index") if data.get("order_index") is not None else idx,
                competency_id=data.get("competency_id"),
                competency_name=(data.get("competency_name") or "")[:200],
                criterion_id=data.get("criterion_id"),
                extra_criterion_ids=list(data.get("extra_criterion_ids") or []),
                item_type=item_type,
                title=data["title"].strip()[:255],
                description=(data.get("description") or "").strip(),
                is_mandatory=bool(data.get("is_mandatory", True)),
                is_optional_competency=bool(data.get("is_optional_competency", False)),
                points=int(data.get("points") or 0),
                status=data.get("status") or "pending",
                planned_start_at=data["planned_start_at"],
                due_date=data["due_date"],
                moodle_course_id=data.get("moodle_course_id"),
                moodle_course_name=data.get("moodle_course_name"),
                mentor_id=data.get("mentor_id"),
                notes=(data.get("notes") or "").strip(),
            )
        )
    return orm_items


def _create_orm_items_from_inputs(items_input: list[RoadmapItemInput]) -> list[DevelopmentPlanItem]:
    return _create_orm_items_from_dicts([item.model_dump() for item in items_input])


def _get_plan_or_404(db: Session, plan_id: int) -> DevelopmentPlan:
    plan = _load_plan_full(db, plan_id)
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Карта развития не найдена")
    return plan


# ============================== PREVIEW & CREATE ============================


@router.post("/hr/roadmaps/preview")
def preview_roadmap(
    payload: RoadmapPreviewRequest,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")
    role = _load_role_full(db, payload.target_role_id)
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Штатная должность не найдена")

    start_date = payload.start_date or date.today()
    records, enrollments, docs = _load_user_eval_maps(db, user.id)
    gap_eval = evaluate_role_gap(role, user, records, enrollments, docs)
    default_mentor_id = _resolve_default_mentor_id(db, user, role)
    selected_ids = (
        set(payload.selected_optional_criterion_ids)
        if payload.selected_optional_criterion_ids is not None
        else None
    )

    draft = build_roadmap_draft_items(
        gap_eval,
        role,
        start_date,
        include_optional_competencies=payload.include_optional_competencies,
        selected_optional_criterion_ids=selected_ids,
        default_mentor_id=default_mentor_id,
    )

    mentor_name = None
    if default_mentor_id:
        mentor = db.query(User).filter(User.id == default_mentor_id).first()
        mentor_name = _user_display_name(mentor)

    serialized_items = [
        {
            **item,
            "planned_start_at": item["planned_start_at"].isoformat(),
            "due_date": item["due_date"].isoformat(),
            "mentor_name": mentor_name if item.get("mentor_id") else None,
        }
        for item in draft["items"]
    ]

    return {
        "user_id": user.id,
        "employee_name": _user_display_name(user),
        "target_role_id": role.id,
        "target_role_title": role.title,
        "is_assigned_to_role": user.staffing_role_id == role.id,
        "title": f"Карта развития: {role.title}",
        "start_date": start_date.isoformat(),
        "target_date": draft["target_date"].isoformat(),
        "initial_readiness_percent": gap_eval["readiness_percent"],
        "include_optional_competencies": payload.include_optional_competencies,
        "formal_checks": gap_eval["formal"]["checks"],
        "optional_choices": draft["optional_choices"],
        "items": serialized_items,
        "existing_plan": _find_existing_plan_summary(db, user.id, role.id),
    }


@router.post("/hr/roadmaps", status_code=status.HTTP_201_CREATED)
def create_roadmap(
    payload: RoadmapCreateRequest,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")
    role = _load_role_full(db, payload.target_role_id)
    if not role:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Штатная должность не найдена")

    start_date = payload.start_date or date.today()
    records, enrollments, docs = _load_user_eval_maps(db, user.id)
    gap_eval = evaluate_role_gap(role, user, records, enrollments, docs)
    default_mentor_id = _resolve_default_mentor_id(db, user, role)

    if payload.items is not None:
        orm_items = _create_orm_items_from_inputs(payload.items)
        target_date = max((it.due_date for it in orm_items), default=start_date)
    else:
        selected_ids = (
            set(payload.selected_optional_criterion_ids)
            if payload.selected_optional_criterion_ids is not None
            else None
        )
        draft = build_roadmap_draft_items(
            gap_eval,
            role,
            start_date,
            include_optional_competencies=payload.include_optional_competencies,
            selected_optional_criterion_ids=selected_ids,
            default_mentor_id=default_mentor_id,
        )
        orm_items = _create_orm_items_from_dicts(draft["items"])
        target_date = draft["target_date"]

    title = (payload.title or "").strip() or f"Карта развития: {role.title}"
    plan = DevelopmentPlan(
        user_id=user.id,
        target_role_id=role.id,
        target_role_title=role.title,
        title=title[:255],
        status="draft",
        start_date=start_date,
        target_date=target_date,
        initial_readiness_percent=gap_eval["readiness_percent"],
        include_optional_competencies=bool(payload.include_optional_competencies),
        created_by_id=actor.id,
        notes=(payload.notes or "").strip(),
    )
    plan.items = orm_items
    db.add(plan)
    db.commit()

    loaded = _load_plan_full(db, plan.id)
    return _serialize_plan_detail(db, loaded)


# ============================== LIST & DETAIL ===============================


@router.get("/hr/roadmaps")
def list_roadmaps(
    status_filter: str | None = Query(default=None, alias="status"),
    department_id: int | None = None,
    target_role_id: int | None = None,
    user_id: int | None = None,
    search: str | None = None,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    query = (
        db.query(DevelopmentPlan)
        .join(User, DevelopmentPlan.user_id == User.id)
        .options(
            joinedload(DevelopmentPlan.user),
            joinedload(DevelopmentPlan.target_role)
            .joinedload(StaffingRole.role_competencies)
            .joinedload(StaffingRoleCompetency.competency)
            .joinedload(Competency.criteria),
            joinedload(DevelopmentPlan.items),
        )
    )

    if actor.role == "manager":
        managed_depts = _managed_department_ids(db, actor.id)
        if managed_depts:
            query = query.filter(
                or_(
                    User.id == actor.id,
                    User.manager_id == actor.id,
                    User.department_id.in_(managed_depts),
                )
            )
        else:
            query = query.filter(or_(User.id == actor.id, User.manager_id == actor.id))

    if status_filter and status_filter.strip():
        query = query.filter(DevelopmentPlan.status == status_filter.strip())
    if department_id is not None:
        query = query.filter(User.department_id == department_id)
    if target_role_id is not None:
        query = query.filter(DevelopmentPlan.target_role_id == target_role_id)
    if user_id is not None:
        query = query.filter(DevelopmentPlan.user_id == user_id)

    plans = query.order_by(DevelopmentPlan.updated_at.desc(), DevelopmentPlan.id.desc()).all()

    if search and search.strip():
        needle = search.strip().casefold()
        plans = [
            p
            for p in plans
            if needle in (p.title or "").casefold()
            or needle in (p.target_role_title or "").casefold()
            or needle in (_user_display_name(p.user) or "").casefold()
            or needle in ((p.user.email if p.user else "") or "").casefold()
            or needle in ((p.user.department if p.user else "") or "").casefold()
        ]

    if not plans:
        return []

    any_synced = False
    for plan in plans:
        if plan.status in ("active", "draft"):
            if sync_development_plan_progress(db, plan, commit=False):
                any_synced = True
    if any_synced:
        db.commit()

    # Пакетная загрузка данных для вычисления current_readiness_percent
    user_ids = list({p.user_id for p in plans})
    dept_ids = list({p.user.department_id for p in plans if p.user and p.user.department_id is not None})
    depts_by_id = (
        {d.id: d for d in db.query(Department).filter(Department.id.in_(dept_ids)).all()}
        if dept_ids
        else {}
    )
    records_by_user: dict[int, dict[int, EmployeeCriterionRecord]] = defaultdict(dict)
    for rec in db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.user_id.in_(user_ids)).all():
        records_by_user[rec.user_id][rec.criterion_id] = rec
    enrollments_by_user: dict[int, dict[int, MoodleEnrollment]] = defaultdict(dict)
    for enr in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id.in_(user_ids)).all():
        enrollments_by_user[enr.user_id][enr.course_id] = enr
    docs_by_user: dict[int, dict[int, EmployeeDocument]] = defaultdict(dict)
    for doc in db.query(EmployeeDocument).filter(EmployeeDocument.user_id.in_(user_ids)).all():
        docs_by_user[doc.user_id][doc.id] = doc

    today = date.today()
    out: list[dict[str, Any]] = []
    for plan in plans:
        u = plan.user
        role = plan.target_role
        current_readiness = plan.initial_readiness_percent
        if role is not None and u is not None:
            gap_eval = evaluate_role_gap(
                role,
                u,
                records_by_user[u.id],
                enrollments_by_user[u.id],
                docs_by_user[u.id],
                today=today,
            )
            current_readiness = gap_eval["readiness_percent"]

        dept_name = (
            depts_by_id[u.department_id].name
            if (u and u.department_id in depts_by_id)
            else ((u.department or "") if u else "")
        )
        metrics = _compute_plan_metrics(list(plan.items or []), plan.status, today)
        out.append({
            "id": plan.id,
            "user_id": plan.user_id,
            "employee": {
                "id": u.id,
                "first_name": u.first_name,
                "last_name": u.last_name,
                "name": _user_display_name(u),
                "email": u.email,
                "department_id": u.department_id,
                "department": dept_name,
                "position": u.position,
                "staffing_role_id": u.staffing_role_id,
            }
            if u
            else None,
            "target_role_id": plan.target_role_id,
            "target_role_title": plan.target_role_title or (role.title if role else ""),
            "is_candidate": bool(u and plan.target_role_id and u.staffing_role_id != plan.target_role_id),
            "title": plan.title,
            "status": plan.status,
            "start_date": plan.start_date.isoformat() if plan.start_date else None,
            "target_date": plan.target_date.isoformat() if plan.target_date else None,
            "initial_readiness_percent": plan.initial_readiness_percent,
            "current_readiness_percent": current_readiness,
            "activated_at": plan.activated_at.isoformat() if plan.activated_at else None,
            "completed_at": plan.completed_at.isoformat() if plan.completed_at else None,
            "created_at": plan.created_at.isoformat() if plan.created_at else None,
            **metrics,
        })

    out.sort(key=lambda r: (PLAN_STATUS_PRIORITY.get(r["status"], 9), -r["id"]))
    return out


@router.get("/hr/roadmaps/{plan_id}")
def get_roadmap(
    plan_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    plan = _get_plan_or_404(db, plan_id)

    if actor.role in ("admin", "hr"):
        pass
    elif actor.role == "manager":
        if not plan.user or not _can_manager_view_user(db, actor, plan.user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Сотрудник не относится к вашему подразделению",
            )
    elif actor.role == "user":
        if plan.user_id != actor.id or plan.status == "draft":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Доступ к этой карте развития запрещён",
            )
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещён")

    sync_development_plan_progress(db, plan, commit=True)
    plan = _load_plan_full(db, plan_id)
    return _serialize_plan_detail(db, plan, include_optional_choices=(actor.role in ("admin", "hr")))


# ============================== UPDATE & ACTIVATE ===========================


@router.put("/hr/roadmaps/{plan_id}")
def update_roadmap(
    plan_id: int,
    payload: RoadmapUpdateRequest,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    plan = _get_plan_or_404(db, plan_id)
    fields = payload.model_fields_set

    if "title" in fields and payload.title is not None:
        plan.title = payload.title.strip()[:255]
    if "start_date" in fields and payload.start_date is not None:
        plan.start_date = payload.start_date
    if "target_date" in fields:
        plan.target_date = payload.target_date
    if "notes" in fields and payload.notes is not None:
        plan.notes = payload.notes.strip()
    if "include_optional_competencies" in fields and payload.include_optional_competencies is not None:
        plan.include_optional_competencies = bool(payload.include_optional_competencies)

    should_regenerate = bool(
        payload.regenerate
        or ("selected_optional_criterion_ids" in fields and payload.selected_optional_criterion_ids is not None)
    )

    if should_regenerate:
        if plan.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Перегенерация шагов доступна только для черновика",
            )
        if plan.target_role is None or plan.user is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Невозможно перегенерировать план без связанной должности",
            )
        records, enrollments, docs = _load_user_eval_maps(db, plan.user_id)
        gap_eval = evaluate_role_gap(plan.target_role, plan.user, records, enrollments, docs)
        default_mentor_id = _resolve_default_mentor_id(db, plan.user, plan.target_role)
        selected_ids = (
            set(payload.selected_optional_criterion_ids)
            if payload.selected_optional_criterion_ids is not None
            else None
        )
        draft = build_roadmap_draft_items(
            gap_eval,
            plan.target_role,
            plan.start_date,
            include_optional_competencies=bool(plan.include_optional_competencies),
            selected_optional_criterion_ids=selected_ids,
            default_mentor_id=default_mentor_id,
        )
        plan.items.clear()
        db.flush()
        plan.items = _create_orm_items_from_dicts(draft["items"])
        plan.target_date = draft["target_date"]
        plan.initial_readiness_percent = gap_eval["readiness_percent"]
    elif "items" in fields and payload.items is not None:
        if plan.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Полная замена списка шагов доступна только для черновика",
            )
        plan.items.clear()
        db.flush()
        plan.items = _create_orm_items_from_inputs(payload.items)
        recalculate_plan_target_date(plan)

    db.commit()
    loaded = _load_plan_full(db, plan_id)
    return _serialize_plan_detail(db, loaded)


def _build_roadmap_task_description(
    plan_title: str | None,
    competency_name: str | None,
    item_description: str | None,
) -> str:
    desc_parts = [item_description.strip()] if item_description and item_description.strip() else []
    if plan_title and plan_title.strip():
        desc_parts.append(f"Карта развития: {plan_title.strip()}")
    if competency_name and competency_name.strip():
        desc_parts.append(f"Компетенция: {competency_name.strip()}")
    return "\n".join(desc_parts)


def _evaluate_roadmap_task(
    *,
    title: str,
    description: str,
    fallback_points: int,
    assessment: RoadmapTaskAssessmentSelection | None = None,
    actor_id: int | None = None,
) -> tuple[int, dict[str, Any], str | None, str | None, str]:
    """Оценивает практическую задачу карты развития через ИИ или проверяет готовую оценку.

    Возвращает кортеж (estimated_points, ai_analysis_metadata, points_adjustment_reason, warning, final_description).
    """
    clean_title = title.strip()[:255]
    clean_description = description.strip()

    if assessment is not None:
        if actor_id is None:
            raise HTTPException(status_code=400, detail="Не удалось подтвердить автора оценки задачи")
        analysis, points, adjustment_reason = verify_task_assessment_selection(assessment, actor_id)
        if assessment.title != clean_title:
            raise HTTPException(
                status_code=400,
                detail="Оценка устарела. Оцените название и описание задачи заново.",
            )
        return points, analysis, adjustment_reason, None, assessment.description

    try:
        analysis = analyze_task(clean_title, clean_description)
    except YandexRateLimitError as exc:
        warning = f"Задача «{clean_title}»: превышен лимит запросов к AI, назначена базовая оценка ({fallback_points} б.)."
        metadata = {
            "estimated_points": fallback_points,
            "explanation": f"AI-сервис временно перегружен ({exc}). Назначена базовая оценка.",
            "model_used": "fallback",
            "confidence": 0.0,
        }
        return fallback_points, metadata, None, warning, clean_description
    except YandexAPIError as exc:
        warning = f"Задача «{clean_title}»: AI-сервис недоступен, назначена базовая оценка ({fallback_points} б.)."
        metadata = {
            "estimated_points": fallback_points,
            "explanation": f"AI-сервис недоступен ({exc}). Назначена базовая оценка.",
            "model_used": "fallback",
            "confidence": 0.0,
        }
        return fallback_points, metadata, None, warning, clean_description

    if analysis.get("estimated_points") is None or analysis.get("is_meaningless"):
        reason = analysis.get("explanation") or "Уточните постановку задачи"
        warning = f"Задача «{clean_title}»: AI не смог оценить постановку ({reason}), назначена базовая оценка ({fallback_points} б.)."
        metadata = {
            **analysis,
            "estimated_points": fallback_points,
        }
        return fallback_points, metadata, None, warning, clean_description

    est_points = max(1, min(100, int(analysis["estimated_points"])))
    ai_metadata = {**analysis, "estimated_points": est_points}
    return est_points, ai_metadata, None, None, clean_description


def _get_or_create_todo_status(db: Session) -> TaskStatus:
    todo_status = db.query(TaskStatus).filter(TaskStatus.code == "todo").first()
    if todo_status is None:
        todo_status = TaskStatus(code="todo", name="К выполнению")
        db.add(todo_status)
        db.flush()
    return todo_status


def _create_linked_task_for_item(
    db: Session,
    *,
    plan: DevelopmentPlan,
    item: DevelopmentPlanItem,
    actor_id: int,
    todo_status: TaskStatus,
    assessment: RoadmapTaskAssessmentSelection | None = None,
) -> tuple[Task, str | None]:
    due_dt = datetime(item.due_date.year, item.due_date.month, item.due_date.day, 18, 0, 0)
    fallback_points = max(10, int(item.points) * 5 if item.points else 20)
    task_title = item.title.strip()[:255]
    task_description = _build_roadmap_task_description(plan.title, item.competency_name, item.description)

    est_points, ai_metadata, adjustment_reason, warning, final_description = _evaluate_roadmap_task(
        title=task_title,
        description=task_description,
        fallback_points=fallback_points,
        assessment=assessment,
        actor_id=actor_id,
    )

    task = Task(
        user_id=plan.user_id,
        status_id=todo_status.id,
        title=task_title,
        description=final_description,
        estimated_points=est_points,
        points_adjustment_reason=adjustment_reason,
        ai_analysis_metadata=ai_metadata,
        awarded_points=0,
        due_date=due_dt,
        is_archived=False,
    )
    db.add(task)
    db.flush()
    item.linked_task_id = task.id
    db.add(
        TaskStatusHistory(
            task_id=task.id,
            from_status_id=None,
            to_status_id=todo_status.id,
            due_date_snapshot=task.due_date,
            changed_by_id=actor_id,
        )
    )
    return task, warning


@router.post("/hr/roadmaps/{plan_id}/activate")
def activate_roadmap(
    plan_id: int,
    payload: RoadmapActivateRequest | None = None,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    opts = payload or RoadmapActivateRequest()
    plan = _get_plan_or_404(db, plan_id)

    if plan.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Запустить в работу можно только черновик карты развития",
        )

    user = plan.user
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Сотрудник не найден")

    # Предварительно проверяем переданные AI-оценки до изменения состояния карты
    if opts.create_tasks and opts.task_assessments:
        items_by_id = {it.id: it for it in (plan.items or [])}
        for item_id, sel in opts.task_assessments.items():
            target_item = items_by_id.get(item_id)
            if target_item is None or target_item.item_type != "project_task":
                continue
            verify_task_assessment_selection(sel, actor.id)
            if sel.title != target_item.title.strip()[:255]:
                raise HTTPException(
                    status_code=400,
                    detail="Оценка устарела. Оцените название и описание задачи заново.",
                )

    assigned_to_role = False
    if opts.assign_to_role and plan.target_role is not None and user.staffing_role_id != plan.target_role_id:
        role = plan.target_role
        user.staffing_role_id = role.id
        user.position = role.title
        if role.department_id is not None:
            user.department_id = role.department_id
            if role.department is not None:
                user.department = role.department.name
        assigned_to_role = True

    # Архивируем предыдущий активный план на ту же должность (если был)
    if plan.target_role_id is not None:
        (
            db.query(DevelopmentPlan)
            .filter(
                DevelopmentPlan.user_id == plan.user_id,
                DevelopmentPlan.target_role_id == plan.target_role_id,
                DevelopmentPlan.status == "active",
                DevelopmentPlan.id != plan.id,
            )
            .update({DevelopmentPlan.status: "archived"}, synchronize_session=False)
        )

    now = _utc_now()
    plan.status = "active"
    plan.activated_at = now
    plan.activated_by_id = actor.id

    tasks_created = 0
    moodle_enrolled = 0
    moodle_warnings: list[str] = []
    task_warnings: list[str] = []

    todo_status = _get_or_create_todo_status(db) if opts.create_tasks else None

    for item in plan.items or []:
        if item.status == "skipped":
            continue

        # Создание практической задачи в трекере с AI-оценкой сложности
        if opts.create_tasks and item.item_type == "project_task" and item.linked_task_id is None:
            _, task_warning = _create_linked_task_for_item(
                db,
                plan=plan,
                item=item,
                actor_id=actor.id,
                todo_status=todo_status,
                assessment=opts.task_assessments.get(item.id),
            )
            if task_warning:
                task_warnings.append(task_warning)
            tasks_created += 1

        # Зачисление на курс Moodle + локальная запись MoodleEnrollment
        if opts.enrol_moodle and item.item_type == "moodle_course" and item.moodle_course_id is not None:
            course = db.query(MoodleCourseCache).filter(MoodleCourseCache.id == item.moodle_course_id).first()
            if course is None:
                course = MoodleCourseCache(
                    id=item.moodle_course_id,
                    fullname=(item.moodle_course_name or item.title)[:500],
                    shortname="",
                )
                db.add(course)
                db.flush()

            due_utc = datetime(
                item.due_date.year,
                item.due_date.month,
                item.due_date.day,
                23,
                59,
                59,
                tzinfo=timezone.utc,
            )
            existing_enr = (
                db.query(MoodleEnrollment)
                .filter(
                    MoodleEnrollment.user_id == plan.user_id,
                    MoodleEnrollment.course_id == item.moodle_course_id,
                )
                .first()
            )
            if existing_enr is None:
                db.add(
                    MoodleEnrollment(
                        user_id=plan.user_id,
                        course_id=item.moodle_course_id,
                        enrolled_at=now,
                        due_at=due_utc,
                        mandatory=bool(item.is_mandatory),
                        status="not_started",
                        progress=0.0,
                    )
                )
            else:
                existing_enr.due_at = due_utc
                existing_enr.mandatory = bool(existing_enr.mandatory or item.is_mandatory)

            if moodle_sync_enabled():
                if user.moodle_id:
                    try:
                        enrol_user_in_moodle_course(
                            moodle_user_id=user.moodle_id,
                            course_id=item.moodle_course_id,
                            timeend=int(due_utc.timestamp()),
                        )
                    except Exception as exc:
                        moodle_warnings.append(
                            f"Курс «{item.moodle_course_name or item.title}»: {exc}"
                        )
                else:
                    moodle_warnings.append(
                        f"Курс «{item.moodle_course_name or item.title}»: у сотрудника не привязан Moodle ID (создана локальная запись)"
                    )
            moodle_enrolled += 1

    db.flush()
    sync_development_plan_progress(db, plan, commit=False)
    db.commit()

    if opts.send_email:
        target_str = plan.target_date.strftime("%d.%m.%Y") if plan.target_date else "—"
        active_count = sum(1 for it in (plan.items or []) if it.status != "skipped")
        emp_name = _user_display_name(user) or user.email
        role_title = plan.target_role_title or (plan.target_role.title if plan.target_role else "")
        if user.email:
            schedule_roadmap_activated_email(
                to_email=user.email,
                employee_name=emp_name,
                role_title=role_title,
                items_count=active_count,
                target_date_str=target_str,
                is_manager=False,
            )
        mgr_id = _resolve_default_mentor_id(db, user, plan.target_role)
        if mgr_id and mgr_id != user.id:
            mgr = db.query(User).filter(User.id == mgr_id).first()
            if mgr and mgr.email:
                schedule_roadmap_activated_email(
                    to_email=mgr.email,
                    employee_name=emp_name,
                    role_title=role_title,
                    items_count=active_count,
                    target_date_str=target_str,
                    is_manager=True,
                )

    loaded = _load_plan_full(db, plan_id)
    serialized = _serialize_plan_detail(db, loaded)
    serialized["activation_report"] = {
        "assigned_to_role": assigned_to_role,
        "tasks_created": tasks_created,
        "moodle_enrolled": moodle_enrolled,
        "moodle_warnings": moodle_warnings,
        "task_warnings": task_warnings,
    }
    return serialized


# ============================ ITEM OPERATIONS ===============================


@router.patch("/hr/roadmaps/{plan_id}/items/{item_id}")
def patch_roadmap_item(
    plan_id: int,
    item_id: int,
    payload: RoadmapItemPatchRequest,
    current_user: dict = Depends(require_management_or_hr),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    plan = _get_plan_or_404(db, plan_id)
    item = next((it for it in (plan.items or []) if it.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Шаг карты развития не найден")

    fields = payload.model_fields_set
    is_manager = actor.role == "manager"

    if is_manager:
        if not plan.user or not _can_manager_view_user(db, actor, plan.user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Сотрудник не относится к вашему подразделению",
            )
        if plan.status != "active":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Руководитель может корректировать только активную карту развития",
            )
        if "status" in fields and payload.status is not None and payload.status != item.status:
            if item.item_type == "document":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Подтверждение кадровых документов доступно HR",
                )
            if item.item_type not in ("project_task", "experience"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Руководитель может подтверждать только практические шаги и стажировки",
                )

    new_start = payload.planned_start_at if ("planned_start_at" in fields and payload.planned_start_at is not None) else item.planned_start_at
    new_due = payload.due_date if ("due_date" in fields and payload.due_date is not None) else item.due_date
    if new_start and new_due and new_due < new_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Дедлайн шага не может быть раньше даты начала",
        )

    if not is_manager:
        if "title" in fields and payload.title is not None:
            item.title = payload.title.strip()[:255]
        if "description" in fields and payload.description is not None:
            item.description = payload.description.strip()

    linked_task_editable = (
        item.linked_task is not None
        and (not item.linked_task.status or item.linked_task.status.code != "done")
    )
    if linked_task_editable and not is_manager:
        if "title" in fields and payload.title is not None:
            item.linked_task.title = item.title
        if "description" in fields and payload.description is not None:
            item.linked_task.description = _build_roadmap_task_description(
                plan.title, item.competency_name, item.description
            )

    if "assessment" in fields and payload.assessment is not None:
        if not linked_task_editable:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Переоценка баллов доступна только для незавершённой связанной задачи",
            )
        analysis, est_points, adjustment_reason = verify_task_assessment_selection(payload.assessment, actor.id)
        if payload.assessment.title != item.title.strip()[:255]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Оценка устарела. Оцените название и описание задачи заново.",
            )
        item.linked_task.estimated_points = est_points
        item.linked_task.ai_analysis_metadata = analysis
        item.linked_task.points_adjustment_reason = adjustment_reason
        item.linked_task.description = payload.assessment.description

    if "planned_start_at" in fields and payload.planned_start_at is not None:
        item.planned_start_at = payload.planned_start_at
    if "due_date" in fields and payload.due_date is not None:
        item.due_date = payload.due_date
        if item.linked_task is not None and item.linked_task.status and item.linked_task.status.code != "done":
            item.linked_task.due_date = datetime(
                payload.due_date.year, payload.due_date.month, payload.due_date.day, 18, 0, 0
            )
    if "mentor_id" in fields:
        if payload.mentor_id is not None:
            if not db.query(User).filter(User.id == payload.mentor_id).first():
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Наставник не найден")
        item.mentor_id = payload.mentor_id
    if "notes" in fields and payload.notes is not None:
        item.notes = payload.notes.strip()

    if "status" in fields and payload.status is not None:
        prev_status = item.status
        item.status = payload.status
        if payload.status == "completed":
            item.completed_at = _utc_now()
            item.confirmed_by_id = actor.id
            mark_plan_item_criterion_completed(db, plan, item, actor.id, source_type="manual")
        elif prev_status == "completed":
            item.completed_at = None

    recalculate_plan_target_date(plan)
    update_plan_completion_state(plan)
    db.commit()

    loaded = _load_plan_full(db, plan_id)
    return _serialize_plan_detail(db, loaded, include_optional_choices=(actor.role in ("admin", "hr")))


@router.post("/hr/roadmaps/{plan_id}/items", status_code=status.HTTP_201_CREATED)
def add_roadmap_item(
    plan_id: int,
    payload: RoadmapItemInput,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    actor: User = current_user["user"]
    plan = _get_plan_or_404(db, plan_id)
    if plan.status == "archived":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Нельзя добавлять шаги в архивную карту развития",
        )
    if payload.mentor_id is not None:
        if not db.query(User).filter(User.id == payload.mentor_id).first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Наставник не найден")

    should_create_task = (
        plan.status == "active"
        and payload.item_type == "project_task"
        and payload.create_task
        and payload.status != "skipped"
    )
    if should_create_task and payload.assessment is not None:
        verify_task_assessment_selection(payload.assessment, actor.id)
        if payload.assessment.title != payload.title.strip()[:255]:
            raise HTTPException(
                status_code=400,
                detail="Оценка устарела. Оцените название и описание задачи заново.",
            )

    next_order = max((int(it.order_index or 0) for it in (plan.items or [])), default=-1) + 1
    phase = payload.phase or ITEM_TYPE_TO_PHASE.get(payload.item_type, "practice")
    new_item = DevelopmentPlanItem(
        plan_id=plan.id,
        phase=phase,
        order_index=payload.order_index if payload.order_index is not None else next_order,
        competency_id=payload.competency_id,
        competency_name=(payload.competency_name or "")[:200],
        criterion_id=payload.criterion_id,
        extra_criterion_ids=list(payload.extra_criterion_ids or []),
        item_type=payload.item_type,
        title=payload.title.strip()[:255],
        description=(payload.description or "").strip(),
        is_mandatory=bool(payload.is_mandatory),
        is_optional_competency=bool(payload.is_optional_competency),
        points=int(payload.points or 0),
        status=payload.status,
        planned_start_at=payload.planned_start_at,
        due_date=payload.due_date,
        moodle_course_id=payload.moodle_course_id,
        moodle_course_name=payload.moodle_course_name,
        mentor_id=payload.mentor_id,
        notes=(payload.notes or "").strip(),
    )
    plan.items.append(new_item)
    db.flush()

    task_warning: str | None = None
    if should_create_task:
        todo_status = _get_or_create_todo_status(db)
        _, task_warning = _create_linked_task_for_item(
            db,
            plan=plan,
            item=new_item,
            actor_id=actor.id,
            todo_status=todo_status,
            assessment=payload.assessment,
        )

    recalculate_plan_target_date(plan)
    update_plan_completion_state(plan)
    db.commit()

    loaded = _load_plan_full(db, plan_id)
    serialized = _serialize_plan_detail(db, loaded)
    if task_warning:
        serialized["task_warning"] = task_warning
    return serialized


@router.delete("/hr/roadmaps/{plan_id}/items/{item_id}")
def delete_roadmap_item(
    plan_id: int,
    item_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    plan = _get_plan_or_404(db, plan_id)
    item = next((it for it in (plan.items or []) if it.id == item_id), None)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Шаг карты развития не найден")

    plan.items.remove(item)
    db.delete(item)
    db.flush()
    recalculate_plan_target_date(plan)
    update_plan_completion_state(plan)
    db.commit()

    loaded = _load_plan_full(db, plan_id)
    return _serialize_plan_detail(db, loaded)


# ============================ ARCHIVE & DELETE ==============================


@router.post("/hr/roadmaps/{plan_id}/archive")
def archive_roadmap(
    plan_id: int,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    plan = _get_plan_or_404(db, plan_id)
    plan.status = "archived"
    db.commit()
    loaded = _load_plan_full(db, plan_id)
    return _serialize_plan_detail(db, loaded)


@router.delete("/hr/roadmaps/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_roadmap(
    plan_id: int,
    force: bool = False,
    current_user: dict = Depends(require_hr_or_admin),
    db: Session = Depends(get_db),
):
    del current_user
    plan = db.query(DevelopmentPlan).filter(DevelopmentPlan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Карта развития не найдена")
    if plan.status not in ("draft", "archived") and not force:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Сначала переведите активную карту развития в архив",
        )
    db.delete(plan)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ============================ EMPLOYEE CABINET ==============================


@router.get("/roadmap/my")
def get_my_roadmap(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user: User = current_user["user"]
    today = date.today()

    dept_name = user.department or ""
    dept_manager_id = None
    if user.department_id:
        dept = db.query(Department).filter(Department.id == user.department_id).first()
        if dept:
            dept_name = dept.name
            dept_manager_id = dept.manager_id

    mgr_id = user.manager_id or dept_manager_id
    manager_name = None
    if mgr_id and mgr_id != user.id:
        mgr = db.query(User).filter(User.id == mgr_id).first()
        manager_name = _user_display_name(mgr)

    records, enrollments, docs = _load_user_eval_maps(db, user.id)
    role_requirements: dict[str, Any] | None = None
    if user.staffing_role_id:
        role = _load_role_full(db, user.staffing_role_id)
        if role is not None:
            gap_eval = evaluate_role_gap(role, user, records, enrollments, docs, today=today)
            role_requirements = {
                "role_id": role.id,
                "title": role.title,
                "department_name": role.department.name if role.department else dept_name,
                "manager_name": manager_name,
                "responsibilities": role.responsibilities or "",
                "extra_requirements": role.extra_requirements or "",
                "formal_checks": gap_eval["formal"]["checks"],
                "readiness_percent": gap_eval["readiness_percent"],
                "readiness_status": gap_eval["readiness_status"],
                "required_competencies_reached": gap_eval["required_competencies_reached"],
                "required_competencies_total": gap_eval["required_competencies_total"],
                "competencies": gap_eval["competencies"],
            }

    # Строго только active и completed планы (черновики draft никогда не возвращаются сотруднику)
    plans = (
        db.query(DevelopmentPlan)
        .options(
            joinedload(DevelopmentPlan.user),
            joinedload(DevelopmentPlan.target_role)
            .joinedload(StaffingRole.department),
            joinedload(DevelopmentPlan.target_role)
            .joinedload(StaffingRole.role_competencies)
            .joinedload(StaffingRoleCompetency.competency)
            .joinedload(Competency.criteria),
            joinedload(DevelopmentPlan.created_by),
            joinedload(DevelopmentPlan.activated_by),
            joinedload(DevelopmentPlan.items).joinedload(DevelopmentPlanItem.mentor),
            joinedload(DevelopmentPlan.items).joinedload(DevelopmentPlanItem.confirmed_by),
            joinedload(DevelopmentPlan.items)
            .joinedload(DevelopmentPlanItem.linked_task)
            .joinedload(Task.status),
        )
        .filter(
            DevelopmentPlan.user_id == user.id,
            DevelopmentPlan.status.in_(["active", "completed"]),
        )
        .order_by(DevelopmentPlan.activated_at.desc(), DevelopmentPlan.id.desc())
        .all()
    )

    any_changed = False
    for plan in plans:
        if sync_development_plan_progress(db, plan, commit=False, today=today):
            any_changed = True
    if any_changed:
        db.commit()

    active_plans = [p for p in plans if p.status == "active"]
    completed_plans = [p for p in plans if p.status == "completed"]

    return {
        "employee": {
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "name": _user_display_name(user),
            "email": user.email,
            "department": dept_name,
            "position": user.position,
            "staffing_role_id": user.staffing_role_id,
            "manager_name": manager_name,
        },
        "role_requirements": role_requirements,
        "active_plan": _serialize_plan_detail(db, active_plans[0], include_optional_choices=False)
        if active_plans
        else None,
        "completed_plans": [
            _serialize_plan_detail(db, p, include_optional_choices=False)
            for p in completed_plans
        ],
    }
