import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../../api/client.js';
import {
  CloseIcon,
  CompareIcon,
  EditIcon,
  PlusIcon,
  SearchIcon,
  TrashIcon,
} from '../DashboardIcons.jsx';
import ConfirmDialog from '../../mcp/components/ConfirmDialog.tsx';
import AddListRow from './AddListRow.jsx';
import {
  GENDER_LABELS,
  formatCompetencyTitle,
  formatExperienceYears,
  formatSalaryRange,
  getInitials,
  pluralizeRu,
  validateStaffingRoleForm,
} from '../../utils/hrCompetencies.js';
import styles from '../../styles/HrWorkspace.module.css';

const EMPTY_FORM = {
  department_id: '',
  title: '',
  headcount: 1,
  salary_min: '',
  salary_max: '',
  responsibilities: '',
  req_gender: '',
  req_age_min: '',
  req_age_max: '',
  req_experience_years: '',
  req_education: '',
  extra_requirements: '',
  competencies: [],
  tests: [],
};

const TEST_TYPE_LABELS = {
  psychological: 'Психологический',
  professional: 'Профессиональный',
};

const AVATAR_TONES = [
  '#2563eb',
  '#0f766e',
  '#c2410c',
  '#0369a1',
  '#b45309',
  '#15803d',
  '#334155',
  '#be123c',
];

function avatarColorFor(idOrName) {
  const str = String(idOrName ?? '');
  let hash = 0;
  for (let i = 0; i < str.length; i += 1) {
    hash = (hash * 31 + str.charCodeAt(i)) % 997;
  }
  return AVATAR_TONES[Math.abs(hash) % AVATAR_TONES.length];
}

function employeeInitials(emp) {
  if (emp?.first_name || emp?.last_name) {
    return getInitials(emp.first_name, emp.last_name, emp.name || emp.email);
  }
  const parts = String(emp?.name || '').trim().split(/\s+/);
  return getInitials(parts[0], parts[1], emp?.email);
}

function toNullableInt(value) {
  if (value === '' || value === null || value === undefined) return null;
  const num = Number(value);
  return Number.isFinite(num) ? Math.trunc(num) : null;
}

function toNullableFloat(value) {
  if (value === '' || value === null || value === undefined) return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

function getRoleSeverity(role) {
  const vacancies = Number(role?.vacancy_count ?? 0);
  const headcount = Number(role?.headcount ?? 0);
  const filled = Number(role?.filled_count ?? 0);
  if (vacancies <= 0) return 'green';
  if (vacancies >= 2 || (headcount > 0 && filled / headcount <= 0.5)) return 'red';
  return 'amber';
}

function buildRequirementsRows(role) {
  if (!role) return [];
  const rows = [];
  if (
    role.req_experience_years !== null &&
    role.req_experience_years !== undefined &&
    role.req_experience_years !== ''
  ) {
    rows.push({
      label: 'Минимальный стаж',
      value: `От ${formatExperienceYears(role.req_experience_years)}`,
    });
  }
  if (role.req_education && String(role.req_education).trim()) {
    rows.push({
      label: 'Образование',
      value: String(role.req_education).trim(),
    });
  }
  const hasAgeMin = role.req_age_min !== null && role.req_age_min !== undefined && role.req_age_min !== '';
  const hasAgeMax = role.req_age_max !== null && role.req_age_max !== undefined && role.req_age_max !== '';
  if (hasAgeMin && hasAgeMax) {
    rows.push({ label: 'Возраст', value: `${role.req_age_min}–${role.req_age_max} лет` });
  } else if (hasAgeMin) {
    rows.push({ label: 'Возраст', value: `От ${role.req_age_min} лет` });
  } else if (hasAgeMax) {
    rows.push({ label: 'Возраст', value: `До ${role.req_age_max} лет` });
  }
  if (role.req_gender && GENDER_LABELS[role.req_gender]) {
    rows.push({ label: 'Пол', value: GENDER_LABELS[role.req_gender] });
  }
  if (role.extra_requirements && String(role.extra_requirements).trim()) {
    rows.push({ label: 'Дополнительно', value: String(role.extra_requirements).trim() });
  }
  return rows;
}

export default function StaffingRolesSection({
  canEdit,
  departments,
  employees = [],
  actionsSlot = null,
  tabControlsSlot = null,
  onCountChange,
  onRolesChange,
  onEmployeesChange,
}) {
  const api = useApi();

  const [roles, setRoles] = useState([]);
  const [allCompetencies, setAllCompetencies] = useState([]);
  const [allTests, setAllTests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [departmentFilter, setDepartmentFilter] = useState('');
  const [onlyVacancies, setOnlyVacancies] = useState(false);
  const [selectedRoleId, setSelectedRoleId] = useState(null);

  const [candidatePickerOpen, setCandidatePickerOpen] = useState(false);
  const [candidatesLoading, setCandidatesLoading] = useState(false);
  const [candidatesData, setCandidatesData] = useState({
    role_id: null,
    has_formal_requirements: false,
    candidates: [],
  });
  const [candidateFilterMode, setCandidateFilterMode] = useState('matching');
  const [candidateSearch, setCandidateSearch] = useState('');
  const [assigningUserId, setAssigningUserId] = useState(null);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingRole, setEditingRole] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [fieldErrors, setFieldErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [compSearch, setCompSearch] = useState('');
  const [selectedCompId, setSelectedCompId] = useState('');
  const [selectedTestId, setSelectedTestId] = useState('');
  const [quickTestOpen, setQuickTestOpen] = useState(false);
  const [quickTestForm, setQuickTestForm] = useState({ title: '', test_type: 'psychological', passing_score: '70' });
  const [creatingQuickTest, setCreatingQuickTest] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState(null);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const [rolesData, compsData, testsData] = await Promise.all([
        api.get('/hr/staffing-roles'),
        api.get('/hr/competencies'),
        api.get('/hr/tests').catch(() => []),
      ]);
      const list = Array.isArray(rolesData) ? rolesData : [];
      setRoles(list);
      setAllCompetencies(Array.isArray(compsData) ? compsData : []);
      setAllTests(Array.isArray(testsData) ? testsData : []);
      onCountChange?.(list.length);
      onRolesChange?.(list);
    } catch (error) {
      toast.error(error?.message || 'Не удалось загрузить штатное расписание');
    } finally {
      setLoading(false);
    }
  }, [api, onCountChange, onRolesChange]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  useEffect(() => {
    if (!drawerOpen) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKeyDown = (event) => {
      if (event.key === 'Escape' && !saving) setDrawerOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [drawerOpen, saving]);

  const filteredRoles = useMemo(() => {
    const q = search.trim().toLowerCase();
    return roles.filter((role) => {
      if (departmentFilter && String(role.department_id ?? '') !== departmentFilter) {
        return false;
      }
      if (onlyVacancies && Number(role.vacancy_count ?? 0) <= 0) {
        return false;
      }
      if (!q) return true;
      const compMatch = (role.competencies || []).some((comp) =>
        String(comp.name || '').toLowerCase().includes(q),
      );
      return (
        String(role.title || '').toLowerCase().includes(q) ||
        String(role.department_name || '').toLowerCase().includes(q) ||
        String(role.responsibilities || '').toLowerCase().includes(q) ||
        compMatch
      );
    });
  }, [roles, search, departmentFilter, onlyVacancies]);

  useEffect(() => {
    if (selectedRoleId === null) return;
    if (!filteredRoles.some((role) => role.id === selectedRoleId)) {
      setSelectedRoleId(null);
    }
  }, [filteredRoles, selectedRoleId]);

  useEffect(() => {
    if (selectedRoleId === null || drawerOpen || deleteTarget) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setSelectedRoleId(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selectedRoleId, drawerOpen, deleteTarget]);

  const selectedRole = useMemo(
    () => (selectedRoleId === null ? null : filteredRoles.find((role) => role.id === selectedRoleId) || null),
    [filteredRoles, selectedRoleId],
  );

  const assignedEmployees = useMemo(() => {
    if (!selectedRole || !Array.isArray(employees)) return [];
    return employees.filter((emp) => Number(emp.staffing_role_id) === Number(selectedRole.id));
  }, [employees, selectedRole]);

  useEffect(() => {
    setCandidatePickerOpen(false);
    setCandidateSearch('');
    setCandidateFilterMode('matching');
    setCandidatesData({ role_id: null, has_formal_requirements: false, candidates: [] });
  }, [selectedRoleId]);

  const loadCandidates = useCallback(
    async (roleId) => {
      if (!roleId) return;
      setCandidatesLoading(true);
      try {
        const res = await api.get(`/hr/staffing-roles/${roleId}/candidates`);
        setCandidatesData({
          role_id: roleId,
          has_formal_requirements: Boolean(res?.has_formal_requirements),
          candidates: Array.isArray(res?.candidates) ? res.candidates : [],
        });
      } catch (error) {
        toast.error(error?.message || 'Не удалось загрузить список кандидатов');
      } finally {
        setCandidatesLoading(false);
      }
    },
    [api],
  );

  const handleToggleCandidatePicker = () => {
    if (!selectedRole) return;
    if (candidatePickerOpen) {
      setCandidatePickerOpen(false);
      return;
    }
    setCandidatePickerOpen(true);
    setCandidateSearch('');
    setCandidateFilterMode('matching');
    loadCandidates(selectedRole.id);
  };

  const handleAssignCandidate = async (candidate) => {
    if (!selectedRole || !canEdit) return;
    setAssigningUserId(candidate.id);
    try {
      const payload = {
        staffing_role_id: selectedRole.id,
        ...(candidate.department_id == null && selectedRole.department_id != null
          ? { department_id: selectedRole.department_id }
          : {}),
      };
      await api.put(`/hr/employees/${candidate.id}/profile`, payload);
      const [rolesData, empsData] = await Promise.all([
        api.get('/hr/staffing-roles'),
        api.get('/hr/employees'),
      ]);
      const nextRoles = Array.isArray(rolesData) ? rolesData : [];
      setRoles(nextRoles);
      onCountChange?.(nextRoles.length);
      onRolesChange?.(nextRoles);
      if (Array.isArray(empsData)) {
        onEmployeesChange?.(empsData);
      }
      const updatedRole = nextRoles.find((r) => r.id === selectedRole.id);
      toast.success(`${candidate.name || candidate.email} назначен(а) на должность`);
      if (updatedRole && Number(updatedRole.vacancy_count ?? 0) <= 0) {
        setCandidatePickerOpen(false);
      } else {
        await loadCandidates(selectedRole.id);
      }
    } catch (error) {
      toast.error(error?.message || 'Не удалось назначить сотрудника на должность');
    } finally {
      setAssigningUserId(null);
    }
  };

  const candidateStats = useMemo(() => {
    const all = candidatesData.candidates || [];
    const matching = all.filter((c) => c.fits_criteria);
    const q = candidateSearch.trim().toLowerCase();
    const base = candidateFilterMode === 'matching' ? matching : all;
    const filtered = q
      ? base.filter(
          (c) =>
            String(c.name || '').toLowerCase().includes(q) ||
            String(c.email || '').toLowerCase().includes(q) ||
            String(c.department || '').toLowerCase().includes(q) ||
            String(c.current_role_title || '').toLowerCase().includes(q),
        )
      : base;
    return {
      allCount: all.length,
      matchingCount: matching.length,
      filtered,
    };
  }, [candidatesData.candidates, candidateFilterMode, candidateSearch]);

  const availableCompetencies = useMemo(() => {
    const attached = new Set(form.competencies.map((item) => item.competency_id));
    const q = compSearch.trim().toLowerCase();
    return allCompetencies.filter((comp) => {
      if (attached.has(comp.id)) return false;
      if (!q) return true;
      return (
        String(comp.name || '').toLowerCase().includes(q) ||
        String(comp.grade_label || '').toLowerCase().includes(q) ||
        String(comp.category || '').toLowerCase().includes(q)
      );
    });
  }, [allCompetencies, form.competencies, compSearch]);

  const availableTests = useMemo(() => {
    const attached = new Set((form.tests || []).map((item) => item.test_id));
    return allTests.filter((t) => !attached.has(t.id));
  }, [allTests, form.tests]);

  const openCreateDrawer = useCallback(() => {
    setEditingRole(null);
    setForm(EMPTY_FORM);
    setFieldErrors({});
    setCompSearch('');
    setSelectedCompId('');
    setSelectedTestId('');
    setQuickTestOpen(false);
    setDrawerOpen(true);
  }, []);

  const openEditDrawer = (role) => {
    setEditingRole(role);
    setForm({
      department_id: role.department_id ?? '',
      title: role.title || '',
      headcount: role.headcount ?? 1,
      salary_min: role.salary_min ?? '',
      salary_max: role.salary_max ?? '',
      responsibilities: role.responsibilities || '',
      req_gender: role.req_gender || '',
      req_age_min: role.req_age_min ?? '',
      req_age_max: role.req_age_max ?? '',
      req_experience_years: role.req_experience_years ?? '',
      req_education: role.req_education || '',
      extra_requirements: role.extra_requirements || '',
      competencies: (role.competencies || []).map((link, index) => ({
        competency_id: link.competency_id,
        name: link.name,
        grade_label: link.grade_label || '',
        is_required: Boolean(link.is_required),
        priority: link.priority ?? index,
      })),
      tests: (role.tests || []).map((link) => ({
        test_id: link.test_id,
        title: link.title,
        test_type: link.test_type || 'psychological',
        passing_score: link.passing_score ?? 70,
        min_score: link.min_score ?? '',
        is_required: Boolean(link.is_required),
      })),
    });
    setFieldErrors({});
    setCompSearch('');
    setSelectedCompId('');
    setSelectedTestId('');
    setQuickTestOpen(false);
    setDrawerOpen(true);
  };

  const updateField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setFieldErrors((prev) => {
      if (!prev[key]) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
  };

  const handleAttachCompetency = (compIdValue) => {
    const id = Number(compIdValue || selectedCompId);
    if (!id) return;
    const comp = allCompetencies.find((c) => c.id === id);
    if (!comp) return;
    setForm((prev) => ({
      ...prev,
      competencies: [
        ...prev.competencies,
        {
          competency_id: comp.id,
          name: comp.name,
          grade_label: comp.grade_label || '',
          is_required: true,
          priority: prev.competencies.length,
        },
      ],
    }));
    setSelectedCompId('');
  };

  const handleToggleCompetencyRequired = (compId, isRequired) => {
    setForm((prev) => ({
      ...prev,
      competencies: prev.competencies.map((item) =>
        item.competency_id === compId ? { ...item, is_required: isRequired } : item,
      ),
    }));
  };

  const handleRemoveCompetency = (compId) => {
    setForm((prev) => ({
      ...prev,
      competencies: prev.competencies.filter((item) => item.competency_id !== compId),
    }));
  };

  const handleAttachTest = (testIdValue) => {
    const id = Number(testIdValue || selectedTestId);
    if (!id) return;
    const test = allTests.find((t) => t.id === id);
    if (!test) return;
    setForm((prev) => ({
      ...prev,
      tests: [
        ...(prev.tests || []),
        {
          test_id: test.id,
          title: test.title,
          test_type: test.test_type || 'psychological',
          passing_score: test.passing_score ?? 70,
          min_score: '',
          is_required: true,
        },
      ],
    }));
    setSelectedTestId('');
  };

  const handleCreateQuickTest = async () => {
    const title = quickTestForm.title.trim();
    if (!title) {
      toast.error('Введите название теста');
      return;
    }
    const passing = Number(quickTestForm.passing_score);
    if (!Number.isFinite(passing) || passing < 0 || passing > 100) {
      toast.error('Проходной балл должен быть от 0 до 100');
      return;
    }
    setCreatingQuickTest(true);
    try {
      const created = await api.post('/hr/tests', {
        title,
        test_type: quickTestForm.test_type,
        passing_score: passing,
      });
      setAllTests((prev) => [...prev, created]);
      setForm((prev) => ({
        ...prev,
        tests: [
          ...(prev.tests || []),
          {
            test_id: created.id,
            title: created.title,
            test_type: created.test_type,
            passing_score: created.passing_score,
            min_score: '',
            is_required: true,
          },
        ],
      }));
      setQuickTestForm({ title: '', test_type: 'psychological', passing_score: '70' });
      setQuickTestOpen(false);
      toast.success(`Тест «${created.title}» создан и добавлен к роли`);
    } catch (err) {
      toast.error(err?.message || 'Не удалось создать тест');
    } finally {
      setCreatingQuickTest(false);
    }
  };

  const handleToggleTestRequired = (testId, isRequired) => {
    setForm((prev) => ({
      ...prev,
      tests: (prev.tests || []).map((item) =>
        item.test_id === testId ? { ...item, is_required: isRequired } : item,
      ),
    }));
  };

  const handleTestMinScoreChange = (testId, value) => {
    setForm((prev) => ({
      ...prev,
      tests: (prev.tests || []).map((item) =>
        item.test_id === testId ? { ...item, min_score: value } : item,
      ),
    }));
  };

  const handleRemoveTest = (testId) => {
    setForm((prev) => ({
      ...prev,
      tests: (prev.tests || []).filter((item) => item.test_id !== testId),
    }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    const check = validateStaffingRoleForm(form);
    if (!check.valid) {
      setFieldErrors(check.fieldErrors);
      return;
    }

    const payload = {
      department_id: form.department_id === '' ? null : Number(form.department_id),
      title: form.title.trim(),
      headcount: Number(form.headcount),
      salary_min: toNullableInt(form.salary_min),
      salary_max: toNullableInt(form.salary_max),
      responsibilities: form.responsibilities.trim(),
      req_gender: form.req_gender || null,
      req_age_min: toNullableInt(form.req_age_min),
      req_age_max: toNullableInt(form.req_age_max),
      req_experience_years: toNullableFloat(form.req_experience_years),
      req_education: form.req_education.trim() || null,
      extra_requirements: form.extra_requirements.trim(),
      competencies: form.competencies.map((item, idx) => ({
        competency_id: item.competency_id,
        is_required: Boolean(item.is_required),
        priority: idx,
      })),
      tests: (form.tests || []).map((item) => ({
        test_id: item.test_id,
        is_required: Boolean(item.is_required),
        min_score: toNullableFloat(item.min_score),
      })),
    };

    setSaving(true);
    try {
      if (editingRole) {
        const updated = await api.put(`/hr/staffing-roles/${editingRole.id}`, payload);
        setRoles((prev) => {
          const next = prev.map((r) => (r.id === updated.id ? updated : r));
          onRolesChange?.(next);
          return next;
        });
        setSelectedRoleId(updated.id);
        toast.success('Должность обновлена');
      } else {
        const created = await api.post('/hr/staffing-roles', payload);
        setRoles((prev) => {
          const next = [...prev, created].sort((a, b) => a.title.localeCompare(b.title, 'ru'));
          onCountChange?.(next.length);
          onRolesChange?.(next);
          return next;
        });
        setSelectedRoleId(created.id);
        toast.success('Должность добавлена');
      }
      setDrawerOpen(false);
    } catch (error) {
      toast.error(error?.message || 'Не удалось сохранить должность');
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const target = deleteTarget;
    setDeleteTarget(null);
    try {
      await api.delete(`/hr/staffing-roles/${target.id}`);
      setRoles((prev) => {
        const next = prev.filter((r) => r.id !== target.id);
        onCountChange?.(next.length);
        onRolesChange?.(next);
        return next;
      });
      setSelectedRoleId((prev) => (prev === target.id ? null : prev));
      toast.success('Должность удалена');
    } catch (error) {
      toast.error(error?.message || 'Не удалось удалить должность');
    }
  };

  const resetFilters = () => {
    setSearch('');
    setDepartmentFilter('');
    setOnlyVacancies(false);
  };

  const hasActiveFilters = Boolean(search.trim() || departmentFilter || onlyVacancies);

  const primaryActionNode = canEdit ? (
    <button type="button" className={styles.primaryBtn} onClick={openCreateDrawer}>
      <PlusIcon size={15} />
      <span>Добавить должность</span>
    </button>
  ) : null;

  const inlineFiltersNode = (
    <>
      <div className={styles.workspaceSearchWrap}>
        <span className={styles.searchIcon}>
          <SearchIcon size={15} />
        </span>
        <input
          type="search"
          className={`${styles.input} ${styles.workspaceSearchInput}`}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Поиск по должности..."
          aria-label="Поиск по должности или отделу"
        />
      </div>

      <select
        className={`${styles.select} ${styles.workspaceFilterSelect}`}
        value={departmentFilter}
        onChange={(e) => setDepartmentFilter(e.target.value)}
        aria-label="Фильтр по подразделению"
      >
        <option value="">Все подразделения</option>
        {departments.map((dept) => (
          <option key={dept.id} value={String(dept.id)}>
            {dept.name}
          </option>
        ))}
      </select>

      <button
        type="button"
        className={`${styles.workspaceFilterToggle} ${onlyVacancies ? styles.workspaceFilterToggleActive : ''}`}
        onClick={() => setOnlyVacancies((prev) => !prev)}
        aria-pressed={onlyVacancies}
      >
        Только с вакансиями
      </button>
    </>
  );

  const selectedComps = selectedRole?.competencies || [];
  const requirementRows = useMemo(() => buildRequirementsRows(selectedRole), [selectedRole]);

  return (
    <>
      {actionsSlot && primaryActionNode ? createPortal(primaryActionNode, actionsSlot) : null}
      {tabControlsSlot ? createPortal(inlineFiltersNode, tabControlsSlot) : null}

      <div className={`${styles.staffingSplit} ${selectedRole ? styles.staffingSplitOpen : ''}`}>
        {/* Left pane: Full-bleed role table */}
        <section className={styles.staffingListPane} aria-label="Список штатных должностей">
          <div className={styles.staffingRolesGridHeader}>
            <span className={styles.staffingRowNumber}>№</span>
            <span>Должность</span>
            <span>Подразделение</span>
            <span className={styles.staffingSalary}>Зарплатная вилка</span>
            <span className={styles.listWideOnly}>Компетенции</span>
            <span className={`${styles.tabular} ${styles.alignRight}`}>Штат</span>
            <span aria-hidden="true" />
          </div>

          <div className={styles.staffingListScroll}>
            {loading ? (
              <div className={styles.skeletonList} aria-busy="true" aria-label="Загрузка штатного расписания">
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
              </div>
            ) : filteredRoles.length === 0 ? (
              <div className={styles.emptyState}>
                <p className={styles.emptyText}>
                  {roles.length === 0
                    ? 'В штатном расписании пока нет должностей.'
                    : 'По заданным фильтрам должности не найдены.'}
                </p>
                {hasActiveFilters && (
                  <button type="button" className={styles.secondaryBtn} onClick={resetFilters}>
                    Сбросить фильтры
                  </button>
                )}
              </div>
            ) : (
              filteredRoles.map((role, index) => {
                const isSelected = selectedRole?.id === role.id;
                const salaryText = formatSalaryRange(role.salary_min, role.salary_max);
                const deptText = role.department_name || '—';
                const comps = role.competencies || [];
                const visibleComps = comps.slice(0, 2);
                const hiddenComps = comps.length - visibleComps.length;
                const toggleRole = () => setSelectedRoleId((prev) => (prev === role.id ? null : role.id));

                return (
                  <div
                    key={role.id}
                    role="button"
                    tabIndex={0}
                    className={`${styles.staffingRolesGridRow} ${isSelected ? styles.staffingRowSelected : ''}`}
                    onClick={toggleRole}
                    onKeyDown={(e) => {
                      if (e.ctrlKey || e.target.closest('a, button') || !['Enter', ' '].includes(e.key)) return;
                      e.preventDefault();
                      toggleRole();
                    }}
                    aria-pressed={isSelected}
                  >
                    <span className={styles.staffingRowNumber}>{index + 1}</span>
                    <span className={styles.staffingRowMain}>
                      <span className={styles.staffingRowTitle}>{role.title}</span>
                    </span>

                    <span className={styles.gridCellMuted}>{deptText}</span>

                    <span className={`${styles.staffingSalary} ${styles.gridCellValue} ${styles.tabular}`}>{salaryText}</span>

                    <span className={styles.listWideOnly}>
                      {comps.length > 0 ? (
                        <>
                          {visibleComps.map((c) => (
                            <span key={c.competency_id} className={styles.tag}>
                              {formatCompetencyTitle(c.name, c.grade_label)}
                            </span>
                          ))}
                          {hiddenComps > 0 && (
                            <span className={`${styles.tag} ${styles.tabular}`}>+{hiddenComps}</span>
                          )}
                        </>
                      ) : (
                        <span className={styles.gridCellMuted}>—</span>
                      )}
                    </span>

                    <span className={`${styles.staffingRatio} ${styles.alignRight}`}>
                      {role.filled_count}/{role.headcount}
                    </span>
                    <Link
                      to={`/hr/staffing/${role.id}/compare`}
                      className={styles.rowCompareIconBtn}
                      onClick={(e) => e.stopPropagation()}
                      aria-label={`Сравнить кандидатов: ${role.title}`}
                      title="Подробное сравнение кандидатов"
                    >
                      <CompareIcon size={15} />
                    </Link>
                  </div>
                );
              })
            )}
            {canEdit && !loading && (
              <AddListRow
                label="Добавить должность"
                onAdd={openCreateDrawer}
                shortcutEnabled={!drawerOpen && !deleteTarget}
              />
            )}
          </div>
        </section>

        {/* Right pane: On-demand flush role inspector (1C) */}
        {selectedRole && (
          <aside className={styles.staffingInspector} aria-label="Инспектор выбранной должности">
            <div className={styles.inspectorHead}>
              <div className={styles.inspectorTitleRow}>
                <h2 className={styles.inspectorTitle}>{selectedRole.title}</h2>
                <div className={styles.inspectorActions}>
                  <Link
                    to={`/hr/staffing/${selectedRole.id}/compare`}
                    className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                    title="Открыть подробное сравнение сотрудников и кандидатов"
                  >
                    <CompareIcon size={14} />
                    <span>Сравнить кандидатов</span>
                  </Link>
                  {canEdit && (
                    <>
                      <button
                        type="button"
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                        onClick={() => openEditDrawer(selectedRole)}
                      >
                        <EditIcon size={14} />
                        <span>Изменить</span>
                      </button>
                      <button
                        type="button"
                        className={styles.dangerIconBtn}
                        onClick={() => setDeleteTarget(selectedRole)}
                        aria-label={`Удалить должность ${selectedRole.title}`}
                        title="Удалить должность"
                      >
                        <TrashIcon size={14} />
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    className={styles.iconBtn}
                    onClick={() => setSelectedRoleId(null)}
                    aria-label="Закрыть панель деталей"
                    title="Закрыть"
                  >
                    <CloseIcon size={15} />
                  </button>
                </div>
              </div>
            </div>

              <div className={styles.inspectorStats}>
                <div className={styles.inspectorStat}>
                  <span className={styles.inspectorStatLabel}>Укомплектованность</span>
                  <div className={styles.inspectorStatValue}>
                    <span>
                      {selectedRole.filled_count} / {selectedRole.headcount}
                    </span>
                  </div>
                </div>

                <div className={styles.inspectorStat}>
                  <span className={styles.inspectorStatLabel}>Зарплатная вилка</span>
                  <div className={styles.inspectorStatValue}>
                    {formatSalaryRange(selectedRole.salary_min, selectedRole.salary_max)}
                  </div>
                </div>

                <div className={styles.inspectorStat}>
                  <span className={styles.inspectorStatLabel}>Компетенций</span>
                  <div className={styles.inspectorStatValue}>
                    <span>{selectedComps.length}</span>
                  </div>
                </div>
              </div>

              <div className={styles.inspectorBody}>
                <section className={styles.inspectorSection}>
                  <h3 className={styles.inspectorSectionTitle}>Ключевые обязанности</h3>
                  {selectedRole.responsibilities && String(selectedRole.responsibilities).trim() ? (
                    <p className={styles.inspectorText}>{selectedRole.responsibilities}</p>
                  ) : (
                    <p className={styles.inspectorEmptyText}>Обязанности для должности пока не заполнены.</p>
                  )}
                </section>

                <section className={styles.inspectorSection}>
                  <h3 className={styles.inspectorSectionTitle}>Требования к кандидату</h3>
                  {requirementRows.length > 0 ? (
                    <dl className={styles.inspectorPropGrid}>
                      {requirementRows.map((row) => (
                        <React.Fragment key={row.label}>
                          <dt>{row.label}</dt>
                          <dd>{row.value}</dd>
                        </React.Fragment>
                      ))}
                    </dl>
                  ) : (
                    <p className={styles.inspectorEmptyText}>Формальные требования не заданы.</p>
                  )}
                </section>

                <section className={styles.inspectorSection}>
                  <h3 className={styles.inspectorSectionTitle}>Требуемые компетенции</h3>
                  {selectedComps.length > 0 ? (
                    <table className={styles.inspectorCompTable}>
                      <tbody>
                        {selectedComps.map((comp) => (
                          <tr key={comp.competency_id}>
                            <td className={styles.inspectorCompName}>{comp.name}</td>
                            <td>
                              {comp.grade_label ? (
                                <span className={styles.tag}>{comp.grade_label}</span>
                              ) : (
                                <span className={styles.fieldHint}>—</span>
                              )}
                            </td>
                            <td className={styles.alignRight}>
                              {comp.is_required ? (
                                <span
                                  className={styles.requiredAsterisk}
                                  title="Обязательная компетенция"
                                  aria-label="Обязательная компетенция"
                                >
                                  *
                                </span>
                              ) : null}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <p className={styles.inspectorEmptyText}>
                      Компетенции к этой должности ещё не привязаны.
                    </p>
                  )}
                </section>

                <section className={styles.inspectorSection}>
                  <h3 className={styles.inspectorSectionTitle}>Тесты должности (психологические и профильные)</h3>
                  {(selectedRole.tests || []).length > 0 ? (
                    <table className={styles.inspectorCompTable}>
                      <tbody>
                        {selectedRole.tests.map((test) => (
                          <tr key={test.test_id}>
                            <td className={styles.inspectorCompName}>{test.title}</td>
                            <td>
                              <span className={styles.tag}>
                                {TEST_TYPE_LABELS[test.test_type] || test.test_type}
                              </span>
                            </td>
                            <td className={`${styles.alignRight} ${styles.tabular}`}>
                              ≥ {test.effective_min_score}%
                              {test.is_required ? (
                                <span
                                  className={styles.requiredAsterisk}
                                  title="Обязательный тест"
                                  aria-label="Обязательный тест"
                                >
                                  {' '}*
                                </span>
                              ) : null}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <p className={styles.inspectorEmptyText}>
                      Психологические и профильные тесты к этой должности ещё не привязаны.
                    </p>
                  )}
                </section>

                <section className={styles.inspectorSection}>
                  <h3 className={styles.inspectorSectionTitle}>
                    Сотрудники на позиции ({selectedRole.filled_count} из {selectedRole.headcount})
                  </h3>
                  <div className={styles.inspectorEmpList}>
                    {assignedEmployees.map((emp) => (
                      <Link
                        key={emp.id}
                        to={`/hr/employees/${emp.id}`}
                        className={styles.inspectorEmpChip}
                        title="Открыть профиль сотрудника"
                      >
                        <span
                          className={styles.inspectorEmpAvatar}
                          style={{ background: avatarColorFor(emp.id || emp.name) }}
                          aria-hidden="true"
                        >
                          {employeeInitials(emp)}
                        </span>
                        <span>{emp.name || emp.email}</span>
                      </Link>
                    ))}

                    {Number(selectedRole.vacancy_count ?? 0) > 0 && (
                      <button
                        type="button"
                        className={`${styles.inspectorEmpVacancy} ${
                          candidatePickerOpen ? styles.inspectorEmpVacancyActive : ''
                        }`}
                        onClick={handleToggleCandidatePicker}
                        aria-expanded={candidatePickerOpen}
                        title="Показать доступных сотрудников, подходящих по критериям"
                      >
                        +{' '}
                        {Number(selectedRole.vacancy_count) === 1
                          ? 'Открытая ставка'
                          : `${selectedRole.vacancy_count} ${pluralizeRu(
                              selectedRole.vacancy_count,
                              'открытая ставка',
                              'открытые ставки',
                              'открытых ставок',
                            )}`}
                      </button>
                    )}

                    {assignedEmployees.length === 0 && Number(selectedRole.vacancy_count ?? 0) <= 0 && (
                      <p className={styles.inspectorEmptyText}>Назначенных сотрудников нет.</p>
                    )}
                  </div>

                  {candidatePickerOpen && Number(selectedRole.vacancy_count ?? 0) > 0 && (
                    <div
                      className={styles.vacancyPickerPanel}
                      role="region"
                      aria-label="Доступные сотрудники на открытую ставку"
                    >
                      <div className={styles.vacancyPickerHead}>
                        <div className={styles.vacancyPickerModeGroup}>
                          <button
                            type="button"
                            className={`${styles.vacancyModeBtn} ${
                              candidateFilterMode === 'matching' ? styles.vacancyModeBtnActive : ''
                            }`}
                            onClick={() => setCandidateFilterMode('matching')}
                          >
                            Подходящие ({candidateStats.matchingCount})
                          </button>
                          <button
                            type="button"
                            className={`${styles.vacancyModeBtn} ${
                              candidateFilterMode === 'all' ? styles.vacancyModeBtnActive : ''
                            }`}
                            onClick={() => setCandidateFilterMode('all')}
                          >
                            Все доступные ({candidateStats.allCount})
                          </button>
                        </div>

                        <button
                          type="button"
                          className={styles.vacancyPickerClose}
                          onClick={() => setCandidatePickerOpen(false)}
                          aria-label="Скрыть список кандидатов"
                          title="Скрыть"
                        >
                          <CloseIcon size={13} />
                        </button>
                      </div>

                      {candidateStats.allCount > 3 && (
                        <div className={styles.vacancySearchRow}>
                          <span className={styles.searchIcon}>
                            <SearchIcon size={13} />
                          </span>
                          <input
                            type="search"
                            className={`${styles.input} ${styles.vacancySearchInput}`}
                            value={candidateSearch}
                            onChange={(e) => setCandidateSearch(e.target.value)}
                            placeholder="Поиск кандидата по ФИО, отделу или роли..."
                            aria-label="Поиск кандидата"
                          />
                        </div>
                      )}

                      <div className={styles.vacancyCandidateList}>
                        {candidatesLoading ? (
                          <div className={styles.vacancyEmptyState}>Загрузка доступных сотрудников...</div>
                        ) : candidateStats.filtered.length === 0 ? (
                          <div className={styles.vacancyEmptyState}>
                            {candidateFilterMode === 'matching' && candidateStats.allCount > 0 ? (
                              <>
                                <span>Нет сотрудников, полностью подходящих по критериям роли.</span>
                                <button
                                  type="button"
                                  className={styles.vacancyShowAllBtn}
                                  onClick={() => setCandidateFilterMode('all')}
                                >
                                  Показать всех ({candidateStats.allCount})
                                </button>
                              </>
                            ) : (
                              <span>Доступных сотрудников для назначения нет.</span>
                            )}
                          </div>
                        ) : (
                          candidateStats.filtered.map((cand) => {
                            const metaBits = [
                              cand.current_role_title || 'Без роли',
                              cand.department || null,
                              cand.experience_years !== null && cand.experience_years !== undefined
                                ? `стаж ${formatExperienceYears(cand.experience_years)}`
                                : null,
                            ].filter(Boolean);
                            const isBusy = assigningUserId === cand.id;
                            return (
                              <div key={cand.id} className={styles.vacancyCandidateRow}>
                                <span
                                  className={styles.inspectorEmpAvatar}
                                  style={{ background: avatarColorFor(cand.id || cand.name) }}
                                  aria-hidden="true"
                                >
                                  {employeeInitials(cand)}
                                </span>

                                <div className={styles.vacancyCandidateInfo}>
                                  <div className={styles.vacancyCandidateTop}>
                                    <Link
                                      to={`/hr/employees/${cand.id}`}
                                      className={styles.vacancyCandidateName}
                                      title="Открыть профиль сотрудника"
                                    >
                                      {cand.name || cand.email}
                                    </Link>
                                    <span className={styles.vacancyCandidateMetaRight}>
                                      {metaBits.join(' · ')}
                                    </span>
                                  </div>
                                  <div className={styles.vacancyCandidateBadges}>
                                    {cand.formal_total > 0 &&
                                      (cand.formal_mismatch > 0 ? (
                                        <span className={`${styles.badge} ${styles.badgeRed}`}>
                                          Не подходит: {cand.mismatch_reasons.join(', ')}
                                        </span>
                                      ) : cand.formal_missing > 0 ? (
                                        <span className={`${styles.badge} ${styles.badgeAmber}`}>
                                          Совпадает {cand.formal_matched}/{cand.formal_total}
                                        </span>
                                      ) : (
                                        <span className={`${styles.badge} ${styles.badgeGreen}`}>
                                          Подходит ({cand.formal_matched}/{cand.formal_total})
                                        </span>
                                      ))}
                                    {cand.competencies_total > 0 && (
                                      <span className={`${styles.tag} ${styles.tabular}`}>
                                        Компетенции {cand.competencies_reached}/{cand.competencies_total}
                                      </span>
                                    )}
                                  </div>
                                </div>

                                {canEdit && (
                                  <button
                                    type="button"
                                    className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                                    onClick={() => handleAssignCandidate(cand)}
                                    disabled={assigningUserId !== null}
                                  >
                                    {isBusy ? 'Назначение...' : 'Назначить'}
                                  </button>
                                )}
                              </div>
                            );
                          })
                        )}
                      </div>
                    </div>
                  )}
                </section>
              </div>
          </aside>
        )}
      </div>

      {drawerOpen && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !saving) setDrawerOpen(false);
          }}
        >
          <div className={styles.drawer} role="dialog" aria-modal="true" aria-labelledby="staffing-drawer-title">
            <header className={styles.drawerHeader}>
              <h2 id="staffing-drawer-title">
                {editingRole ? 'Редактирование должности' : 'Новая должность'}
              </h2>
              <button
                type="button"
                className={styles.iconBtn}
                onClick={() => !saving && setDrawerOpen(false)}
                aria-label="Закрыть"
              >
                <CloseIcon size={16} />
              </button>
            </header>

            <form id="staffing-role-form" className={styles.drawerBody} onSubmit={handleSubmit} noValidate>
              <div className={`${styles.formSection} ${styles.formSectionFirst}`}>
                <div className={styles.formGrid}>
                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Подразделение</span>
                    <select
                      className={styles.select}
                      value={form.department_id}
                      onChange={(e) => updateField('department_id', e.target.value)}
                    >
                      <option value="">Не указано</option>
                      {departments.map((dept) => (
                        <option key={dept.id} value={String(dept.id)}>
                          {dept.name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Название должности *</span>
                    <input
                      type="text"
                      className={`${styles.input} ${fieldErrors.title ? styles.inputError : ''}`}
                      value={form.title}
                      onChange={(e) => updateField('title', e.target.value)}
                      placeholder="Например, Токарь 4 разряда"
                    />
                    {fieldErrors.title && <p className={styles.fieldError}>{fieldErrors.title}</p>}
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Количество ставок *</span>
                    <input
                      type="number"
                      min="1"
                      step="1"
                      className={`${styles.input} ${styles.tabular} ${fieldErrors.headcount ? styles.inputError : ''}`}
                      value={form.headcount}
                      onChange={(e) => updateField('headcount', e.target.value)}
                    />
                    {fieldErrors.headcount && <p className={styles.fieldError}>{fieldErrors.headcount}</p>}
                  </label>

                  <div className={styles.field} />

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Зарплата от (₽)</span>
                    <input
                      type="number"
                      min="0"
                      step="1000"
                      className={`${styles.input} ${styles.tabular} ${fieldErrors.salary_min ? styles.inputError : ''}`}
                      value={form.salary_min}
                      onChange={(e) => updateField('salary_min', e.target.value)}
                      placeholder="75000"
                    />
                    {fieldErrors.salary_min && <p className={styles.fieldError}>{fieldErrors.salary_min}</p>}
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Зарплата до (₽)</span>
                    <input
                      type="number"
                      min="0"
                      step="1000"
                      className={`${styles.input} ${styles.tabular} ${fieldErrors.salary_max ? styles.inputError : ''}`}
                      value={form.salary_max}
                      onChange={(e) => updateField('salary_max', e.target.value)}
                      placeholder="95000"
                    />
                    {fieldErrors.salary_max && <p className={styles.fieldError}>{fieldErrors.salary_max}</p>}
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Обязанности</span>
                    <textarea
                      className={styles.textarea}
                      value={form.responsibilities}
                      onChange={(e) => updateField('responsibilities', e.target.value)}
                      placeholder="Основные задачи и зона ответственности"
                    />
                  </label>
                </div>
              </div>

              <div className={styles.formSection}>
                <h3 className={styles.sectionHeading}>Формальные требования</h3>
                <div className={styles.formGrid}>
                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Пол</span>
                    <select
                      className={styles.select}
                      value={form.req_gender}
                      onChange={(e) => updateField('req_gender', e.target.value)}
                    >
                      <option value="">Не указан</option>
                      <option value="male">Мужской</option>
                      <option value="female">Женский</option>
                    </select>
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Минимальный стаж (лет)</span>
                    <input
                      type="number"
                      min="0"
                      step="0.5"
                      className={`${styles.input} ${styles.tabular} ${fieldErrors.req_experience_years ? styles.inputError : ''}`}
                      value={form.req_experience_years}
                      onChange={(e) => updateField('req_experience_years', e.target.value)}
                      placeholder="1"
                    />
                    {fieldErrors.req_experience_years && (
                      <p className={styles.fieldError}>{fieldErrors.req_experience_years}</p>
                    )}
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Возраст от</span>
                    <input
                      type="number"
                      min="14"
                      max="100"
                      className={`${styles.input} ${styles.tabular} ${fieldErrors.req_age_min ? styles.inputError : ''}`}
                      value={form.req_age_min}
                      onChange={(e) => updateField('req_age_min', e.target.value)}
                      placeholder="18"
                    />
                    {fieldErrors.req_age_min && <p className={styles.fieldError}>{fieldErrors.req_age_min}</p>}
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Возраст до</span>
                    <input
                      type="number"
                      min="14"
                      max="100"
                      className={`${styles.input} ${styles.tabular} ${fieldErrors.req_age_max ? styles.inputError : ''}`}
                      value={form.req_age_max}
                      onChange={(e) => updateField('req_age_max', e.target.value)}
                      placeholder="55"
                    />
                    {fieldErrors.req_age_max && <p className={styles.fieldError}>{fieldErrors.req_age_max}</p>}
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Образование</span>
                    <input
                      type="text"
                      className={styles.input}
                      value={form.req_education}
                      onChange={(e) => updateField('req_education', e.target.value)}
                      placeholder="Например, Среднее профессиональное (СПО)"
                    />
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Дополнительные требования</span>
                    <textarea
                      className={styles.textarea}
                      value={form.extra_requirements}
                      onChange={(e) => updateField('extra_requirements', e.target.value)}
                      placeholder="Допуски, режим работы, особые условия"
                    />
                  </label>
                </div>
              </div>

              <div className={styles.formSection}>
                <h3 className={styles.sectionHeading}>Компетенции роли</h3>
                <div className={styles.pickerBar}>
                  <input
                    type="search"
                    className={styles.input}
                    value={compSearch}
                    onChange={(e) => setCompSearch(e.target.value)}
                    placeholder="Фильтр карточек компетенций"
                    aria-label="Фильтр карточек компетенций"
                  />
                </div>
                <div className={styles.pickerBar}>
                  <select
                    className={styles.select}
                    value={selectedCompId}
                    onChange={(e) => setSelectedCompId(e.target.value)}
                    aria-label="Выбрать компетенцию"
                  >
                    <option value="">
                      {availableCompetencies.length === 0
                        ? 'Нет доступных карточек'
                        : 'Выберите компетенцию для добавления'}
                    </option>
                    {availableCompetencies.map((comp) => (
                      <option key={comp.id} value={String(comp.id)}>
                        {formatCompetencyTitle(comp.name, comp.grade_label)}
                        {comp.category ? ` (${comp.category})` : ''}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    onClick={() => handleAttachCompetency(selectedCompId)}
                    disabled={!selectedCompId}
                  >
                    Добавить
                  </button>
                </div>

                {form.competencies.length > 0 && (
                  <div className={styles.flatList}>
                    {form.competencies.map((item) => (
                      <div key={item.competency_id} className={styles.flatRow}>
                        <div className={styles.flatRowInfo}>
                          <span className={styles.cellPrimary}>
                            {formatCompetencyTitle(item.name, item.grade_label)}
                          </span>
                        </div>
                        <div className={styles.flatRowActions}>
                          <div className={styles.segmented} role="group" aria-label="Важность компетенции">
                            <button
                              type="button"
                              className={`${styles.segmentedBtn} ${styles.segmentedBtnSm} ${item.is_required ? styles.segmentedBtnActive : ''}`}
                              onClick={() => handleToggleCompetencyRequired(item.competency_id, true)}
                            >
                              Обязательна
                            </button>
                            <button
                              type="button"
                              className={`${styles.segmentedBtn} ${styles.segmentedBtnSm} ${!item.is_required ? styles.segmentedBtnActive : ''}`}
                              onClick={() => handleToggleCompetencyRequired(item.competency_id, false)}
                            >
                              Желательна
                            </button>
                          </div>
                          <button
                            type="button"
                            className={styles.dangerIconBtn}
                            onClick={() => handleRemoveCompetency(item.competency_id)}
                            aria-label={`Убрать компетенцию ${item.name}`}
                          >
                            <CloseIcon size={14} />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className={styles.formSection}>
                <div className={styles.roleTestsHeaderRow}>
                  <h3 className={styles.sectionHeading}>Тесты роли (психологические и профильные)</h3>
                  <button
                    type="button"
                    className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                    onClick={() => setQuickTestOpen((prev) => !prev)}
                  >
                    <PlusIcon size={13} />
                    <span>{quickTestOpen ? 'Скрыть форму' : 'Новый тест'}</span>
                  </button>
                </div>

                {quickTestOpen && (
                  <div className={styles.quickTestBox}>
                    <div className={styles.formGrid}>
                      <label className={`${styles.field} ${styles.fieldFull}`}>
                        <span className={styles.fieldLabel}>Название теста *</span>
                        <input
                          type="text"
                          className={styles.input}
                          value={quickTestForm.title}
                          onChange={(e) => setQuickTestForm({ ...quickTestForm, title: e.target.value })}
                          placeholder="Например, Тест на лидерство"
                        />
                      </label>
                      <label className={styles.field}>
                        <span className={styles.fieldLabel}>Тип теста</span>
                        <select
                          className={styles.select}
                          value={quickTestForm.test_type}
                          onChange={(e) => setQuickTestForm({ ...quickTestForm, test_type: e.target.value })}
                        >
                          <option value="psychological">Психологический</option>
                          <option value="professional">Профессиональный</option>
                        </select>
                      </label>
                      <label className={styles.field}>
                        <span className={styles.fieldLabel}>Проходной балл (%)</span>
                        <input
                          type="number"
                          min="0"
                          max="100"
                          className={styles.input}
                          value={quickTestForm.passing_score}
                          onChange={(e) => setQuickTestForm({ ...quickTestForm, passing_score: e.target.value })}
                        />
                      </label>
                    </div>
                    <div className={styles.quickTestActions}>
                      <button
                        type="button"
                        className={`${styles.primaryBtn} ${styles.secondaryBtnSm}`}
                        disabled={creatingQuickTest}
                        onClick={handleCreateQuickTest}
                      >
                        {creatingQuickTest ? 'Создание…' : 'Создать и привязать'}
                      </button>
                    </div>
                  </div>
                )}

                <div className={styles.pickerBar}>
                  <select
                    className={styles.select}
                    value={selectedTestId}
                    onChange={(e) => setSelectedTestId(e.target.value)}
                    aria-label="Выбрать тест для должности"
                  >
                    <option value="">
                      {availableTests.length === 0
                        ? 'Все доступные тесты уже добавлены'
                        : 'Выберите тест для привязки к роли'}
                    </option>
                    {availableTests.map((t) => (
                      <option key={t.id} value={String(t.id)}>
                        {t.title} ({TEST_TYPE_LABELS[t.test_type] || t.test_type}, порог {t.passing_score}%)
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    onClick={() => handleAttachTest(selectedTestId)}
                    disabled={!selectedTestId}
                  >
                    Добавить
                  </button>
                </div>

                {(form.tests || []).length > 0 && (
                  <div className={styles.flatList}>
                    {form.tests.map((item) => (
                      <div key={item.test_id} className={styles.flatRow}>
                        <div className={styles.flatRowInfo}>
                          <span className={styles.cellPrimary}>{item.title}</span>
                          <span className={styles.fieldHint}>
                            {TEST_TYPE_LABELS[item.test_type] || item.test_type}
                          </span>
                        </div>
                        <div className={styles.flatRowActions}>
                          <input
                            type="number"
                            min="0"
                            max="100"
                            className={`${styles.input} ${styles.roleTestMinInput}`}
                            value={item.min_score}
                            placeholder={`≥${item.passing_score}%`}
                            title="Целевой минимальный балл для этой должности (%)"
                            aria-label={`Минимальный балл для ${item.title}`}
                            onChange={(e) => handleTestMinScoreChange(item.test_id, e.target.value)}
                          />
                          <div className={styles.segmented} role="group" aria-label="Важность теста">
                            <button
                              type="button"
                              className={`${styles.segmentedBtn} ${styles.segmentedBtnSm} ${item.is_required ? styles.segmentedBtnActive : ''}`}
                              onClick={() => handleToggleTestRequired(item.test_id, true)}
                            >
                              Обязат.
                            </button>
                            <button
                              type="button"
                              className={`${styles.segmentedBtn} ${styles.segmentedBtnSm} ${!item.is_required ? styles.segmentedBtnActive : ''}`}
                              onClick={() => handleToggleTestRequired(item.test_id, false)}
                            >
                              Желат.
                            </button>
                          </div>
                          <button
                            type="button"
                            className={styles.dangerIconBtn}
                            onClick={() => handleRemoveTest(item.test_id)}
                            aria-label={`Убрать тест ${item.title}`}
                          >
                            <CloseIcon size={14} />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </form>

            <footer className={styles.drawerFooter}>
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={() => setDrawerOpen(false)}
                disabled={saving}
              >
                Отмена
              </button>
              <button
                type="submit"
                form="staffing-role-form"
                className={styles.primaryBtn}
                disabled={saving}
              >
                {saving ? 'Сохранение...' : 'Сохранить'}
              </button>
            </footer>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Удалить штатную должность?"
        message={
          deleteTarget
            ? `Должность «${deleteTarget.title}» будет удалена из штатного расписания. У закреплённых сотрудников привязка к этой роли обнулится.`
            : ''
        }
        confirmLabel="Удалить"
        cancelLabel="Отмена"
        danger
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </>
  );
}
