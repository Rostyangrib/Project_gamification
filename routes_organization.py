from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from database import CompanySettings, Department, HrSignal, SkillRequirement, StaffingRole, User
from db import get_db
from dependencies import get_current_user, require_admin
from schemas import (
    CompanySettingsResponse,
    CompanySettingsUpdate,
    DepartmentCreate,
    DepartmentResponse,
    DepartmentUpdate,
)

router = APIRouter(prefix="", tags=["organization"])


def _manager_display_name(user: User | None) -> str | None:
    if user is None:
        return None
    full = f"{user.first_name} {user.last_name}".strip()
    return full or user.name or user.username


def _serialize_department(dept: Department, employees_count: int) -> DepartmentResponse:
    return DepartmentResponse(
        id=dept.id,
        name=dept.name,
        manager_id=dept.manager_id,
        manager_name=_manager_display_name(dept.manager),
        employees_count=employees_count,
    )


def _validate_manager(db: Session, manager_id: int | None) -> User | None:
    if manager_id is None:
        return None
    manager = db.query(User).filter(User.id == manager_id).first()
    if not manager:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Руководитель не найден")
    return manager


def _department_name_exists(db: Session, name: str, *, exclude_id: int | None = None) -> bool:
    target = name.strip().casefold()
    query = db.query(Department.id, Department.name)
    if exclude_id is not None:
        query = query.filter(Department.id != exclude_id)
    return any((existing_name or "").strip().casefold() == target for _, existing_name in query.all())


@router.get("/company", response_model=CompanySettingsResponse)
def get_company_settings(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    del current_user
    settings = db.query(CompanySettings).filter(CompanySettings.id == 1).first()
    if not settings:
        return CompanySettingsResponse(id=1, name="", industry="")
    return settings


@router.put("/admin/company", response_model=CompanySettingsResponse)
def update_company_settings(
    payload: CompanySettingsUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del current_user
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Название предприятия обязательно")
    industry = payload.industry.strip()

    settings = db.query(CompanySettings).filter(CompanySettings.id == 1).first()
    if not settings:
        settings = CompanySettings(id=1, name=name, industry=industry)
        db.add(settings)
    else:
        settings.name = name
        settings.industry = industry
    db.commit()
    db.refresh(settings)
    return settings


@router.get("/departments", response_model=List[DepartmentResponse])
def list_departments(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    del current_user
    departments = (
        db.query(Department)
        .options(joinedload(Department.manager))
        .order_by(Department.name.asc())
        .all()
    )
    counts = dict(
        db.query(User.department_id, func.count(User.id))
        .filter(User.department_id.isnot(None))
        .group_by(User.department_id)
        .all()
    )
    return [_serialize_department(dept, int(counts.get(dept.id, 0))) for dept in departments]


@router.post("/admin/departments", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del current_user
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Название подразделения обязательно")

    if _department_name_exists(db, name):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Подразделение с таким названием уже существует")

    manager = _validate_manager(db, payload.manager_id)
    dept = Department(name=name, manager_id=manager.id if manager else None)
    try:
        db.add(dept)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Подразделение с таким названием уже существует") from None

    db.refresh(dept)
    dept.manager = manager
    return _serialize_department(dept, 0)


@router.put("/admin/departments/{department_id}", response_model=DepartmentResponse)
def update_department(
    department_id: int,
    payload: DepartmentUpdate,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del current_user
    dept = (
        db.query(Department)
        .options(joinedload(Department.manager))
        .filter(Department.id == department_id)
        .first()
    )
    if not dept:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Подразделение не найдено")

    fields = payload.model_fields_set
    old_name = dept.name

    if "name" in fields and payload.name is not None:
        new_name = payload.name.strip()
        if not new_name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Название подразделения обязательно")
        if _department_name_exists(db, new_name, exclude_id=department_id):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Подразделение с таким названием уже существует")
        dept.name = new_name

    if "manager_id" in fields:
        manager = _validate_manager(db, payload.manager_id)
        dept.manager_id = manager.id if manager else None
        dept.manager = manager

    if dept.name != old_name:
        db.query(User).filter(User.department_id == dept.id).update(
            {User.department: dept.name}, synchronize_session=False
        )
        db.query(SkillRequirement).filter(SkillRequirement.department == old_name).update(
            {SkillRequirement.department: dept.name}, synchronize_session=False
        )
        db.query(HrSignal).filter(HrSignal.team_department == old_name).update(
            {HrSignal.team_department: dept.name}, synchronize_session=False
        )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Подразделение с таким названием уже существует") from None

    db.refresh(dept)
    employees_count = db.query(func.count(User.id)).filter(User.department_id == dept.id).scalar() or 0
    return _serialize_department(dept, int(employees_count))


@router.delete("/admin/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(
    department_id: int,
    current_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    del current_user
    dept = db.query(Department).filter(Department.id == department_id).first()
    if not dept:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Подразделение не найдено")

    db.query(User).filter(User.department_id == dept.id).update(
        {User.department_id: None, User.department: ""}, synchronize_session=False
    )
    db.query(StaffingRole).filter(StaffingRole.department_id == dept.id).update(
        {StaffingRole.department_id: None}, synchronize_session=False
    )
    db.delete(dept)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
