"""Сервис автогенерации (сбалансированный каскад) и синхронизации карт развития."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
from typing import Any

from sqlalchemy.orm import Session, joinedload

from database import (
    CompetencyCriterion,
    DevelopmentPlan,
    DevelopmentPlanItem,
    EmployeeCriterionRecord,
    EmployeeDocument,
    MoodleEnrollment,
    StaffingRole,
    Task,
)
from hr_competencies_service import _evaluate_criterion

PHASE_ORDER = ("documents", "theory", "practice", "mentorship")

DEFAULT_DURATION_DAYS = {
    "document": 5,
    "moodle_course": 14,
    "project_task": 10,
    "experience": 30,
}

OPTION_TYPE_PRIORITY = {
    "document": 0,
    "moodle_course": 1,
    "project_task": 2,
    "experience": 3,
}

ITEM_TYPE_TO_PHASE = {
    "document": "documents",
    "moodle_course": "theory",
    "project_task": "practice",
    "experience": "mentorship",
}

SAFETY_SUBSTRINGS = (
    "безопасн",
    "охрана труда",
    "от и пб",
    "инструктаж",
    "пожарн",
    "электробезопасн",
    "промбез",
)
_TB_WORD_RE = re.compile(r"(?<![а-яёa-z])тб(?![а-яёa-z])")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _format_comp_label(name: str | None, grade: str | None) -> str:
    clean_name = (name or "").strip()
    clean_grade = (grade or "").strip()
    if clean_name and clean_grade:
        return f"{clean_name} · {clean_grade}"
    return clean_name


def _is_safety_course(
    comp_category: str | None,
    comp_name: str | None,
    title: str | None,
    moodle_course_name: str | None = None,
) -> bool:
    haystack = " ".join(
        str(part).strip().lower()
        for part in (comp_category, comp_name, title, moodle_course_name)
        if part
    )
    if not haystack:
        return False
    if any(token in haystack for token in SAFETY_SUBSTRINGS):
        return True
    return bool(_TB_WORD_RE.search(haystack))


def _estimate_step_days(
    *,
    item_type: str,
    target_duration_days: int | None = None,
    required_months: int | None = None,
    moodle_progress: float | None = None,
) -> int:
    if target_duration_days is not None and int(target_duration_days) > 0:
        days = int(target_duration_days)
    elif item_type == "experience" and required_months is not None and int(required_months) > 0:
        days = max(7, int(required_months) * 30)
    else:
        days = DEFAULT_DURATION_DAYS.get(item_type, 10)

    if item_type == "moodle_course" and moodle_progress is not None:
        progress_val = float(moodle_progress)
        if 0.0 < progress_val < 100.0:
            days = max(3, round(days * (1.0 - progress_val / 100.0)))
    return max(1, int(days))


def _build_competency_lookups(
    gap_eval: dict[str, Any],
) -> tuple[dict[int, dict[str, Any]], dict[int, tuple[dict[str, Any], dict[str, Any]]]]:
    comp_by_id: dict[int, dict[str, Any]] = {}
    crit_by_id: dict[int, tuple[dict[str, Any], dict[str, Any]]] = {}
    for comp in gap_eval.get("competencies") or []:
        cid = comp.get("competency_id")
        if cid is not None:
            comp_by_id[int(cid)] = comp
        for crit in comp.get("criteria") or []:
            cr_id = crit.get("id")
            if cr_id is not None:
                crit_by_id[int(cr_id)] = (comp, crit)
    return comp_by_id, crit_by_id


def build_roadmap_draft_items(
    gap_eval: dict[str, Any],
    role: StaffingRole | None,
    start_date: date,
    *,
    include_optional_competencies: bool = False,
    selected_optional_criterion_ids: set[int] | None = None,
    default_mentor_id: int | None = None,
) -> dict[str, Any]:
    """Строит шаги черновика карты развития по алгоритму «Сбалансированный каскад»."""
    del role  # роль может использоваться для контекста, метаданные уже есть в gap_eval
    comp_by_id, crit_by_id = _build_competency_lookups(gap_eval)

    gap_list = list(gap_eval.get("gaps") or [])
    if include_optional_competencies:
        gap_list.extend(list(gap_eval.get("optional_gaps") or []))

    raw_steps: list[dict[str, Any]] = []
    optional_choices: list[dict[str, Any]] = []

    def _make_step_from_option(
        gap: dict[str, Any],
        opt: dict[str, Any],
        *,
        is_mandatory: bool,
    ) -> dict[str, Any]:
        cid = gap.get("competency_id")
        cr_id = opt.get("criterion_id")
        comp_meta = comp_by_id.get(int(cid)) if cid is not None else None
        crit_pair = crit_by_id.get(int(cr_id)) if cr_id is not None else None
        crit_meta = crit_pair[1] if crit_pair else {}
        if comp_meta is None and crit_pair is not None:
            comp_meta = crit_pair[0]

        item_type = opt.get("criterion_type") or crit_meta.get("criterion_type") or "project_task"
        comp_name_str = _format_comp_label(
            gap.get("competency_name") or (comp_meta.get("name") if comp_meta else ""),
            gap.get("competency_grade") or (comp_meta.get("grade_label") if comp_meta else ""),
        )
        comp_category = (comp_meta.get("category") if comp_meta else "") or ""
        title = (opt.get("title") or crit_meta.get("title") or "").strip()
        description = (crit_meta.get("description") or "").strip()
        moodle_course_id = opt.get("moodle_course_id")
        moodle_course_name = opt.get("moodle_course_name") or crit_meta.get("moodle_course_name")
        moodle_progress = opt.get("moodle_progress")
        if moodle_progress is None:
            moodle_progress = crit_meta.get("moodle_progress")
        required_months = crit_meta.get("required_months")
        target_duration_days = opt.get("target_duration_days")
        if target_duration_days is None:
            target_duration_days = crit_meta.get("target_duration_days")

        est_days = _estimate_step_days(
            item_type=item_type,
            target_duration_days=target_duration_days,
            required_months=required_months,
            moodle_progress=moodle_progress,
        )
        is_safety = item_type == "moodle_course" and _is_safety_course(
            comp_category,
            gap.get("competency_name") or (comp_meta.get("name") if comp_meta else ""),
            title,
            moodle_course_name,
        )
        initial_status = "in_progress" if opt.get("current_status") == "in_progress" else "pending"

        return {
            "phase": ITEM_TYPE_TO_PHASE.get(item_type, "practice"),
            "competency_id": cid,
            "competency_names": [comp_name_str] if comp_name_str else [],
            "criterion_id": cr_id,
            "extra_criterion_ids": [],
            "item_type": item_type,
            "title": title,
            "description": description,
            "is_mandatory": bool(is_mandatory),
            "is_optional_competency": not bool(gap.get("is_required_competency", True)),
            "points": int(opt.get("points") or 0),
            "status": initial_status,
            "moodle_course_id": moodle_course_id,
            "moodle_course_name": moodle_course_name,
            "moodle_progress": moodle_progress,
            "estimated_days": est_days,
            "is_safety": is_safety,
            "mentor_id": None,
            "notes": "",
        }

    for gap in gap_list:
        kind = gap.get("gap_kind")
        if kind == "mandatory_criterion":
            raw_steps.append(_make_step_from_option(gap, gap, is_mandatory=True))
        elif kind == "optional_threshold":
            options = list(gap.get("available_options") or [])
            points_missing = int(gap.get("points_missing") or 0)
            count_missing = int(gap.get("count_missing") or 0)

            enriched_options: list[tuple[dict[str, Any], int]] = []
            for opt in options:
                cr_id = opt.get("criterion_id")
                crit_pair = crit_by_id.get(int(cr_id)) if cr_id is not None else None
                crit_meta = crit_pair[1] if crit_pair else {}
                est_days = _estimate_step_days(
                    item_type=opt.get("criterion_type") or "project_task",
                    target_duration_days=opt.get("target_duration_days"),
                    required_months=crit_meta.get("required_months"),
                    moodle_progress=opt.get("moodle_progress"),
                )
                enriched_options.append((opt, est_days))

            if selected_optional_criterion_ids is None:
                ranked = sorted(
                    enriched_options,
                    key=lambda pair: (
                        0 if pair[0].get("current_status") == "in_progress" else 1,
                        -(int(pair[0].get("points") or 0) / max(1, pair[1])),
                        OPTION_TYPE_PRIORITY.get(pair[0].get("criterion_type") or "", 9),
                        int(pair[0].get("criterion_id") or 0),
                    ),
                )
                picked: list[dict[str, Any]] = []
                picked_points = 0
                for opt, _est in ranked:
                    if picked_points >= points_missing and len(picked) >= count_missing:
                        break
                    picked.append(opt)
                    picked_points += int(opt.get("points") or 0)
            else:
                picked = [
                    opt for opt, _est in enriched_options
                    if opt.get("criterion_id") in selected_optional_criterion_ids
                ]

            picked_ids = {opt.get("criterion_id") for opt in picked}
            for opt in picked:
                raw_steps.append(_make_step_from_option(gap, opt, is_mandatory=False))

            comp_label = _format_comp_label(
                gap.get("competency_name"),
                gap.get("competency_grade"),
            )
            optional_choices.append({
                "competency_id": gap.get("competency_id"),
                "competency_name": comp_label,
                "is_optional_competency": not bool(gap.get("is_required_competency", True)),
                "points_missing": points_missing,
                "count_missing": count_missing,
                "selected_points": sum(int(o.get("points") or 0) for o in picked),
                "selected_count": len(picked),
                "options": [
                    {
                        "criterion_id": opt.get("criterion_id"),
                        "criterion_type": opt.get("criterion_type"),
                        "title": opt.get("title"),
                        "current_status": opt.get("current_status"),
                        "points": int(opt.get("points") or 0),
                        "moodle_course_id": opt.get("moodle_course_id"),
                        "moodle_course_name": opt.get("moodle_course_name"),
                        "moodle_progress": opt.get("moodle_progress"),
                        "target_duration_days": opt.get("target_duration_days"),
                        "estimated_days": est_days,
                        "selected": opt.get("criterion_id") in picked_ids,
                    }
                    for opt, est_days in enriched_options
                ],
            })

    # Дедупликация по criterion_id или ненулевому moodle_course_id
    deduped: list[dict[str, Any]] = []
    by_criterion: dict[int, dict[str, Any]] = {}
    by_course: dict[int, dict[str, Any]] = {}

    for step in raw_steps:
        existing: dict[str, Any] | None = None
        cr_id = step.get("criterion_id")
        course_id = step.get("moodle_course_id")
        if cr_id is not None and cr_id in by_criterion:
            existing = by_criterion[cr_id]
        elif course_id is not None and course_id in by_course:
            existing = by_course[course_id]

        if existing is None:
            deduped.append(step)
            if cr_id is not None:
                by_criterion[cr_id] = step
            if course_id is not None:
                by_course[course_id] = step
        else:
            if cr_id is not None and cr_id != existing.get("criterion_id"):
                if cr_id not in existing["extra_criterion_ids"]:
                    existing["extra_criterion_ids"].append(cr_id)
                by_criterion[cr_id] = existing
            for cname in step["competency_names"]:
                if cname and cname not in existing["competency_names"]:
                    existing["competency_names"].append(cname)
            existing["is_mandatory"] = bool(existing["is_mandatory"] or step["is_mandatory"])
            existing["is_optional_competency"] = bool(
                existing["is_optional_competency"] and step["is_optional_competency"]
            )
            existing["is_safety"] = bool(existing["is_safety"] or step["is_safety"])
            existing["points"] = max(int(existing["points"]), int(step["points"]))
            existing["estimated_days"] = max(int(existing["estimated_days"]), int(step["estimated_days"]))
            if step["status"] == "in_progress":
                existing["status"] = "in_progress"

    # Распределение по фазам и расчёт дат по «Сбалансированному каскаду»
    docs = [s for s in deduped if s["phase"] == "documents"]
    safety = [s for s in deduped if s["phase"] == "theory" and s["is_safety"]]
    other_theory = [s for s in deduped if s["phase"] == "theory" and not s["is_safety"]]
    practice = [s for s in deduped if s["phase"] == "practice"]
    mentorship = [s for s in deduped if s["phase"] == "mentorship"]

    # Фаза 1: Документы (все параллельно от start_date)
    for item in docs:
        item["planned_start_at"] = start_date
        item["due_date"] = start_date + timedelta(days=item["estimated_days"])
    docs_end = max((item["due_date"] for item in docs), default=start_date)

    # Фаза 2а: ТБ-курсы (2 слота параллельно от start_date)
    safety_slots = [start_date, start_date]
    for item in safety:
        slot_idx = 0 if safety_slots[0] <= safety_slots[1] else 1
        s_date = safety_slots[slot_idx]
        e_date = s_date + timedelta(days=item["estimated_days"])
        item["planned_start_at"] = s_date
        item["due_date"] = e_date
        safety_slots[slot_idx] = e_date
    safety_end = max((item["due_date"] for item in safety), default=start_date)

    # Фаза 2б: Остальные курсы Moodle (2 слота от safety_end)
    theory_slots = [safety_end, safety_end]
    for item in other_theory:
        slot_idx = 0 if theory_slots[0] <= theory_slots[1] else 1
        s_date = theory_slots[slot_idx]
        e_date = s_date + timedelta(days=item["estimated_days"])
        item["planned_start_at"] = s_date
        item["due_date"] = e_date
        theory_slots[slot_idx] = e_date
    theory_end = max((item["due_date"] for item in other_theory), default=safety_end)

    # Фаза 3: Практика (последовательно от max(docs_end, theory_end))
    practice_cursor = max(docs_end, theory_end)
    for item in practice:
        s_date = practice_cursor
        e_date = s_date + timedelta(days=item["estimated_days"])
        item["planned_start_at"] = s_date
        item["due_date"] = e_date
        item["mentor_id"] = default_mentor_id
        practice_cursor = e_date
    practice_end = practice_cursor

    # Фаза 4: Наставничество и стажировка (последовательно от practice_end)
    mentor_cursor = practice_end
    for item in mentorship:
        s_date = mentor_cursor
        e_date = s_date + timedelta(days=item["estimated_days"])
        item["planned_start_at"] = s_date
        item["due_date"] = e_date
        item["mentor_id"] = default_mentor_id
        mentor_cursor = e_date

    ordered = [*docs, *safety, *other_theory, *practice, *mentorship]
    final_items: list[dict[str, Any]] = []
    for idx, item in enumerate(ordered):
        final_items.append({
            "phase": item["phase"],
            "order_index": idx,
            "competency_id": item["competency_id"],
            "competency_name": ", ".join(item["competency_names"])[:200],
            "criterion_id": item["criterion_id"],
            "extra_criterion_ids": list(item["extra_criterion_ids"]),
            "item_type": item["item_type"],
            "title": item["title"][:255],
            "description": item["description"],
            "is_mandatory": item["is_mandatory"],
            "is_optional_competency": item["is_optional_competency"],
            "points": item["points"],
            "status": item["status"],
            "planned_start_at": item["planned_start_at"],
            "due_date": item["due_date"],
            "moodle_course_id": item["moodle_course_id"],
            "moodle_course_name": item["moodle_course_name"],
            "moodle_progress": item["moodle_progress"],
            "mentor_id": item["mentor_id"],
            "notes": item["notes"],
            "is_safety": item["is_safety"],
            "estimated_days": item["estimated_days"],
        })

    target_date = max((item["due_date"] for item in final_items), default=start_date)
    return {
        "items": final_items,
        "target_date": target_date,
        "optional_choices": optional_choices,
    }


def _collect_item_criterion_ids(item: DevelopmentPlanItem) -> list[int]:
    ids: list[int] = []
    if item.criterion_id is not None:
        ids.append(int(item.criterion_id))
    for extra in item.extra_criterion_ids or []:
        try:
            cid = int(extra)
        except (TypeError, ValueError):
            continue
        if cid not in ids:
            ids.append(cid)
    return ids


def mark_plan_item_criterion_completed(
    db: Session,
    plan: DevelopmentPlan,
    item: DevelopmentPlanItem,
    actor_id: int | None,
    *,
    source_type: str = "manual",
) -> None:
    """Создаёт или обновляет EmployeeCriterionRecord(status='completed') для критериев шага."""
    criterion_ids = _collect_item_criterion_ids(item)
    if not criterion_ids:
        return

    existing_criterion_ids = {
        cid
        for (cid,) in db.query(CompetencyCriterion.id)
        .filter(CompetencyCriterion.id.in_(criterion_ids))
        .all()
    }
    if not existing_criterion_ids:
        return

    now = _utc_now()
    existing_records = {
        rec.criterion_id: rec
        for rec in db.query(EmployeeCriterionRecord)
        .filter(
            EmployeeCriterionRecord.user_id == plan.user_id,
            EmployeeCriterionRecord.criterion_id.in_(list(existing_criterion_ids)),
        )
        .all()
    }

    for cid in criterion_ids:
        if cid not in existing_criterion_ids:
            continue
        rec = existing_records.get(cid)
        if rec is None:
            db.add(
                EmployeeCriterionRecord(
                    user_id=plan.user_id,
                    criterion_id=cid,
                    status="completed",
                    source_type=source_type,
                    confirmed_by_id=actor_id,
                    confirmed_at=now,
                    notes=f"Закрыто по карте развития #{plan.id}",
                )
            )
        elif rec.status != "completed":
            rec.status = "completed"
            rec.source_type = source_type
            rec.confirmed_by_id = actor_id
            rec.confirmed_at = now


def update_plan_completion_state(plan: DevelopmentPlan) -> bool:
    """Обновляет статус плана completed/active в зависимости от закрытия шагов."""
    changed = False
    active_items = [item for item in (plan.items or []) if item.status != "skipped"]
    if plan.status == "active" and active_items and all(item.status == "completed" for item in active_items):
        plan.status = "completed"
        plan.completed_at = _utc_now()
        changed = True
    elif plan.status == "completed" and (not active_items or any(item.status != "completed" for item in active_items)):
        plan.status = "active"
        plan.completed_at = None
        changed = True
    return changed


def recalculate_plan_target_date(plan: DevelopmentPlan) -> None:
    """Пересчитывает target_date плана по максимальному дедлайну его шагов."""
    due_dates = [item.due_date for item in (plan.items or []) if item.due_date is not None]
    plan.target_date = max(due_dates) if due_dates else plan.start_date


def sync_development_plan_progress(
    db: Session,
    plan: DevelopmentPlan,
    *,
    commit: bool = False,
    today: date | None = None,
) -> bool:
    """Синхронизирует шаги карты развития с реальными данными Moodle, задач, документов и критериев."""
    if plan.status == "archived":
        return False

    items = list(plan.items or [])
    if not items:
        return False

    user_id = plan.user_id
    enrollments_by_course = {
        enr.course_id: enr
        for enr in db.query(MoodleEnrollment).filter(MoodleEnrollment.user_id == user_id).all()
    }
    docs_by_id = {
        doc.id: doc
        for doc in db.query(EmployeeDocument).filter(EmployeeDocument.user_id == user_id).all()
    }
    records_by_criterion = {
        rec.criterion_id: rec
        for rec in db.query(EmployeeCriterionRecord).filter(EmployeeCriterionRecord.user_id == user_id).all()
    }

    task_ids = [item.linked_task_id for item in items if item.linked_task_id is not None]
    tasks_by_id = (
        {
            t.id: t
            for t in db.query(Task)
            .options(joinedload(Task.status))
            .filter(Task.id.in_(task_ids))
            .all()
        }
        if task_ids
        else {}
    )

    doc_criterion_ids = [
        item.criterion_id
        for item in items
        if item.item_type == "document" and item.criterion_id is not None
    ]
    doc_criteria_by_id = (
        {
            c.id: c
            for c in db.query(CompetencyCriterion)
            .filter(CompetencyCriterion.id.in_(doc_criterion_ids))
            .all()
        }
        if doc_criterion_ids
        else {}
    )

    now = _utc_now()
    changed = False

    for item in items:
        if item.status == "skipped":
            continue

        # 1. Курсы Moodle
        if item.item_type == "moodle_course" and item.moodle_course_id:
            enr = enrollments_by_course.get(item.moodle_course_id)
            if enr is not None:
                raw_progress = float(enr.progress) if enr.progress is not None else 0.0
                if enr.completed_at is not None or enr.status == "completed" or raw_progress >= 100.0:
                    if item.status != "completed":
                        item.status = "completed"
                        item.completed_at = enr.completed_at or now
                        changed = True
                elif (enr.status in ("in_progress", "started") or raw_progress > 0.0) and item.status == "pending":
                    item.status = "in_progress"
                    changed = True

        # 2. Связанные практические задачи
        if item.item_type == "project_task" and item.linked_task_id:
            task = tasks_by_id.get(item.linked_task_id)
            if task is not None and task.status is not None:
                code = (task.status.code or "").strip().lower()
                if code == "done":
                    if item.status != "completed":
                        item.status = "completed"
                        item.completed_at = task.completed_at or now
                        changed = True
                    mark_plan_item_criterion_completed(
                        db, plan, item, item.confirmed_by_id, source_type="task"
                    )
                elif code in ("in_progress", "hold done") and item.status == "pending":
                    item.status = "in_progress"
                    changed = True

        # 3. Документы (через _evaluate_criterion с проверкой срока и верификации)
        if item.item_type == "document" and item.criterion_id:
            crit_obj = doc_criteria_by_id.get(item.criterion_id)
            if crit_obj is not None:
                eval_res = _evaluate_criterion(
                    crit_obj,
                    records_by_criterion.get(item.criterion_id),
                    enrollments_by_course,
                    docs_by_id,
                    today=today,
                )
                if eval_res["status"] == "completed" and item.status != "completed":
                    item.status = "completed"
                    item.completed_at = item.completed_at or now
                    changed = True
                elif eval_res["status"] == "in_progress" and item.status == "pending":
                    item.status = "in_progress"
                    changed = True
            continue

        # 4. Любой шаг (кроме document) с уже закрытым EmployeeCriterionRecord
        if item.criterion_id is not None:
            rec = records_by_criterion.get(item.criterion_id)
            if rec is not None:
                if rec.status == "completed" and item.status != "completed":
                    item.status = "completed"
                    item.completed_at = rec.confirmed_at or now
                    changed = True
                elif rec.status == "in_progress" and item.status == "pending":
                    item.status = "in_progress"
                    changed = True

    if plan.status in ("active", "completed"):
        if update_plan_completion_state(plan):
            changed = True

    if changed and commit:
        db.commit()
    return changed


def sync_roadmap_on_task_completed(
    db: Session,
    task: Task,
    actor_id: int | None,
) -> int:
    """Закрывает шаги карт развития, привязанные к подтверждённой задаче, и обновляет критерии."""
    linked_items = (
        db.query(DevelopmentPlanItem)
        .options(joinedload(DevelopmentPlanItem.plan).joinedload(DevelopmentPlan.items))
        .filter(DevelopmentPlanItem.linked_task_id == task.id)
        .all()
    )
    if not linked_items:
        return 0

    now = _utc_now()
    updated_count = 0
    touched_plans: dict[int, DevelopmentPlan] = {}
    for item in linked_items:
        if item.status == "skipped":
            continue
        plan = item.plan
        if plan is None or plan.status == "archived":
            continue
        item.status = "completed"
        item.completed_at = task.completed_at or now
        item.confirmed_by_id = actor_id
        mark_plan_item_criterion_completed(db, plan, item, actor_id, source_type="task")
        touched_plans[plan.id] = plan
        updated_count += 1

    for plan in touched_plans.values():
        update_plan_completion_state(plan)

    return updated_count
