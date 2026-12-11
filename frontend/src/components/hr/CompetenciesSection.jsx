import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import toast from 'react-hot-toast';
import { useApi } from '../../api/client.js';
import {
  BookIcon,
  ChecklistIcon,
  ClockIcon,
  CloseIcon,
  DocumentIcon,
  EditIcon,
  PlusIcon,
  RefreshIcon,
  SearchIcon,
  TrashIcon,
} from '../DashboardIcons.jsx';
import ConfirmDialog from '../../mcp/components/ConfirmDialog.tsx';
import {
  CRITERION_TYPE_LABELS,
  formatCompetencyRuleSummary,
  formatCompetencyTitle,
  formatCriteriaBreakdown,
  pluralizeRu,
  validateCompetencyForm,
} from '../../utils/hrCompetencies.js';
import styles from '../../styles/HrWorkspace.module.css';

const EMPTY_FORM = {
  name: '',
  grade_label: '',
  category: '',
  description: '',
  rule_mode: 'all_required',
  min_optional_points: 0,
  min_optional_count: 0,
  criteria: [],
};

const CRITERION_ICONS = {
  moodle_course: BookIcon,
  project_task: ChecklistIcon,
  experience: ClockIcon,
  document: DocumentIcon,
};

const QUICK_ADD_TYPES = [
  { type: 'moodle_course', label: 'Курс Moodle', icon: BookIcon },
  { type: 'project_task', label: 'Проектное задание', icon: ChecklistIcon },
  { type: 'experience', label: 'Опыт / стажировка', icon: ClockIcon },
  { type: 'document', label: 'Документ', icon: DocumentIcon },
];

function getCompetencySeverity(comp) {
  const criteriaTotal =
    comp?.criteria_count !== undefined
      ? Number(comp.criteria_count)
      : Array.isArray(comp?.criteria)
        ? comp.criteria.length
        : 0;
  if (criteriaTotal <= 0) return 'red';
  if (Number(comp?.roles_count ?? 0) <= 0) return 'amber';
  return 'green';
}

function formatCriterionDetail(crit) {
  const parts = [CRITERION_TYPE_LABELS[crit.criterion_type] || crit.criterion_type];
  if (crit.criterion_type === 'moodle_course' && crit.moodle_course_name && crit.moodle_course_name !== crit.title) {
    parts.push(crit.moodle_course_name);
  }
  if (crit.criterion_type === 'experience' && crit.required_months) {
    parts.push(`${crit.required_months} мес.`);
  }
  if (crit.criterion_type === 'document' && crit.document_type_label) {
    parts.push(crit.document_type_label);
  }
  if (crit.target_duration_days) {
    parts.push(`срок ${crit.target_duration_days} дн.`);
  }
  return parts.join(' · ');
}

export default function CompetenciesSection({
  canEdit,
  staffingRoles = [],
  actionsSlot = null,
  tabControlsSlot = null,
  onCountChange,
}) {
  const api = useApi();
  const keyCounterRef = useRef(1);

  const [competencies, setCompetencies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [selectedCompId, setSelectedCompId] = useState(null);

  const [moodleCourses, setMoodleCourses] = useState([]);
  const [moodleWarning, setMoodleWarning] = useState(null);
  const [refreshingMoodle, setRefreshingMoodle] = useState(false);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingComp, setEditingComp] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [showErrors, setShowErrors] = useState(false);
  const [saving, setSaving] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState(null);

  const nextLocalKey = () => {
    keyCounterRef.current += 1;
    return `crit_${keyCounterRef.current}`;
  };

  const fetchCompetencies = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.get('/hr/competencies');
      const list = Array.isArray(data) ? data : [];
      setCompetencies(list);
      onCountChange?.(list.length);
    } catch (error) {
      toast.error(error?.message || 'Не удалось загрузить карточки компетенций');
    } finally {
      setLoading(false);
    }
  }, [api, onCountChange]);

  const fetchMoodleCourses = useCallback(async (refresh = false) => {
    if (refresh) setRefreshingMoodle(true);
    try {
      const data = await api.get(`/hr/moodle-courses${refresh ? '?refresh=true' : ''}`);
      setMoodleCourses(Array.isArray(data?.items) ? data.items : []);
      setMoodleWarning(data?.warning || null);
      if (refresh) {
        if (data?.warning) {
          toast.error(data.warning);
        } else {
          toast.success('Список курсов Moodle обновлён');
        }
      }
    } catch (error) {
      if (refresh) {
        toast.error(error?.message || 'Не удалось обновить курсы Moodle');
      }
    } finally {
      if (refresh) setRefreshingMoodle(false);
    }
  }, [api]);

  useEffect(() => {
    fetchCompetencies();
    fetchMoodleCourses(false);
  }, [fetchCompetencies, fetchMoodleCourses]);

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

  const categories = useMemo(() => {
    const set = new Set();
    competencies.forEach((c) => {
      if (c.category && c.category.trim()) set.add(c.category.trim());
    });
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'ru'));
  }, [competencies]);

  const filteredCompetencies = useMemo(() => {
    const q = search.trim().toLowerCase();
    return competencies.filter((c) => {
      if (categoryFilter && (c.category || '').trim() !== categoryFilter) return false;
      if (!q) return true;
      return (
        String(c.name || '').toLowerCase().includes(q) ||
        String(c.grade_label || '').toLowerCase().includes(q) ||
        String(c.category || '').toLowerCase().includes(q) ||
        String(c.description || '').toLowerCase().includes(q)
      );
    });
  }, [competencies, search, categoryFilter]);

  useEffect(() => {
    if (selectedCompId === null) return;
    if (!filteredCompetencies.some((comp) => comp.id === selectedCompId)) {
      setSelectedCompId(null);
    }
  }, [filteredCompetencies, selectedCompId]);

  useEffect(() => {
    if (selectedCompId === null || drawerOpen || deleteTarget) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') setSelectedCompId(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selectedCompId, drawerOpen, deleteTarget]);

  const selectedComp = useMemo(
    () => (selectedCompId === null ? null : filteredCompetencies.find((c) => c.id === selectedCompId) || null),
    [filteredCompetencies, selectedCompId],
  );

  const linkedRoles = useMemo(() => {
    if (!selectedComp || !Array.isArray(staffingRoles)) return [];
    const matched = [];
    for (const role of staffingRoles) {
      const link = (role.competencies || []).find(
        (item) => Number(item.competency_id) === Number(selectedComp.id),
      );
      if (link) {
        matched.push({
          id: role.id,
          title: role.title,
          department_name: role.department_name,
          is_required: Boolean(link.is_required),
        });
      }
    }
    return matched;
  }, [selectedComp, staffingRoles]);

  const validation = useMemo(() => validateCompetencyForm(form), [form]);
  const thresholdError = validation.fieldErrors.min_optional_points || validation.fieldErrors.min_optional_count;

  const openCreateDrawer = () => {
    setEditingComp(null);
    setForm(EMPTY_FORM);
    setShowErrors(false);
    setDrawerOpen(true);
  };

  const openEditDrawer = (comp) => {
    setEditingComp(comp);
    setForm({
      name: comp.name || '',
      grade_label: comp.grade_label || '',
      category: comp.category || '',
      description: comp.description || '',
      rule_mode: comp.rule_mode || 'all_required',
      min_optional_points: comp.min_optional_points ?? 0,
      min_optional_count: comp.min_optional_count ?? 0,
      criteria: (comp.criteria || []).map((crit) => ({
        _key: `existing_${crit.id}`,
        id: crit.id,
        criterion_type: crit.criterion_type,
        title: crit.title || '',
        description: crit.description || '',
        is_mandatory: Boolean(crit.is_mandatory),
        points: crit.points ?? 0,
        moodle_course_id: crit.moodle_course_id ?? '',
        moodle_course_name: crit.moodle_course_name || '',
        manual_course: crit.criterion_type === 'moodle_course' && !crit.moodle_course_id,
        required_months: crit.required_months ?? '',
        document_type_label: crit.document_type_label || '',
        target_duration_days: crit.target_duration_days ?? '',
      })),
    });
    setShowErrors(false);
    setDrawerOpen(true);
  };

  const addCriterion = (criterionType) => {
    const isFlexible = form.rule_mode === 'mandatory_and_points';
    const newRow = {
      _key: nextLocalKey(),
      id: null,
      criterion_type: criterionType,
      title: '',
      description: '',
      is_mandatory: !isFlexible,
      points: isFlexible ? 2 : 0,
      moodle_course_id: '',
      moodle_course_name: '',
      manual_course: criterionType === 'moodle_course' && moodleCourses.length === 0,
      required_months: criterionType === 'experience' ? 3 : '',
      document_type_label: '',
      target_duration_days: '',
    };
    setForm((prev) => ({
      ...prev,
      criteria: [...prev.criteria, newRow],
    }));
  };

  const updateCriterion = (key, patch) => {
    setForm((prev) => ({
      ...prev,
      criteria: prev.criteria.map((row) => (row._key === key ? { ...row, ...patch } : row)),
    }));
  };

  const removeCriterion = (key) => {
    setForm((prev) => ({
      ...prev,
      criteria: prev.criteria.filter((row) => row._key !== key),
    }));
  };

  const handleRuleModeChange = (mode) => {
    setForm((prev) => ({
      ...prev,
      rule_mode: mode,
      min_optional_points: mode === 'all_required' ? 0 : prev.min_optional_points,
      min_optional_count: mode === 'all_required' ? 0 : prev.min_optional_count,
    }));
  };

  const handleSelectMoodleCourse = (row, courseIdStr) => {
    if (!courseIdStr) {
      updateCriterion(row._key, { moodle_course_id: '', moodle_course_name: '' });
      return;
    }
    const course = moodleCourses.find((c) => String(c.id) === String(courseIdStr));
    const prevCourseName = row.moodle_course_name || '';
    const shouldAutofillTitle = !row.title.trim() || row.title.trim() === prevCourseName.trim();
    updateCriterion(row._key, {
      moodle_course_id: Number(courseIdStr),
      moodle_course_name: course?.fullname || '',
      title: shouldAutofillTitle && course?.fullname ? course.fullname : row.title,
    });
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setShowErrors(true);
    if (!validation.valid) return;

    const isAllRequired = form.rule_mode === 'all_required';
    const payload = {
      name: form.name.trim(),
      grade_label: form.grade_label.trim(),
      category: form.category.trim(),
      description: form.description.trim(),
      rule_mode: form.rule_mode,
      min_optional_points: isAllRequired ? 0 : Number(form.min_optional_points || 0),
      min_optional_count: isAllRequired ? 0 : Number(form.min_optional_count || 0),
      criteria: form.criteria.map((row, index) => {
        const isMandatory = isAllRequired ? true : Boolean(row.is_mandatory);
        const courseId =
          row.criterion_type === 'moodle_course' && !row.manual_course && row.moodle_course_id !== ''
            ? Number(row.moodle_course_id)
            : null;
        return {
          ...(row.id ? { id: row.id } : {}),
          criterion_type: row.criterion_type,
          title: row.title.trim(),
          description: row.description.trim(),
          is_mandatory: isMandatory,
          points: isMandatory ? 0 : Number(row.points || 0),
          moodle_course_id: courseId,
          moodle_course_name:
            row.criterion_type === 'moodle_course'
              ? (row.moodle_course_name || row.title).trim() || null
              : null,
          required_months:
            row.criterion_type === 'experience' && row.required_months !== ''
              ? Number(row.required_months)
              : null,
          document_type_label:
            row.criterion_type === 'document'
              ? row.document_type_label.trim() || null
              : null,
          target_duration_days:
            row.target_duration_days !== '' ? Number(row.target_duration_days) : null,
          order_index: index,
        };
      }),
    };

    setSaving(true);
    try {
      if (editingComp) {
        const updated = await api.put(`/hr/competencies/${editingComp.id}`, payload);
        setCompetencies((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
        setSelectedCompId(updated.id);
        toast.success('Карточка компетенции обновлена');
      } else {
        const created = await api.post('/hr/competencies', payload);
        setCompetencies((prev) => {
          const next = [...prev, created].sort((a, b) => a.name.localeCompare(b.name, 'ru'));
          onCountChange?.(next.length);
          return next;
        });
        setSelectedCompId(created.id);
        toast.success('Карточка компетенции создана');
      }
      setDrawerOpen(false);
    } catch (error) {
      toast.error(error?.message || 'Не удалось сохранить карточку компетенции');
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const target = deleteTarget;
    setDeleteTarget(null);
    try {
      await api.delete(`/hr/competencies/${target.id}`);
      setCompetencies((prev) => {
        const next = prev.filter((c) => c.id !== target.id);
        onCountChange?.(next.length);
        return next;
      });
      setSelectedCompId((prev) => (prev === target.id ? null : prev));
      toast.success('Карточка компетенции удалена');
    } catch (error) {
      toast.error(error?.message || 'Не удалось удалить карточку компетенции');
    }
  };

  const resetFilters = () => {
    setSearch('');
    setCategoryFilter('');
  };

  const hasActiveFilters = Boolean(search.trim() || categoryFilter);

  const primaryActionNode = canEdit ? (
    <button type="button" className={styles.primaryBtn} onClick={openCreateDrawer}>
      <PlusIcon size={15} />
      <span>Новая компетенция</span>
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
          placeholder="Поиск компетенции..."
          aria-label="Поиск по названию или разряду"
        />
      </div>

      <select
        className={`${styles.select} ${styles.workspaceFilterSelect}`}
        value={categoryFilter}
        onChange={(e) => setCategoryFilter(e.target.value)}
        aria-label="Фильтр по категории"
      >
        <option value="">Все категории</option>
        {categories.map((cat) => (
          <option key={cat} value={cat}>
            {cat}
          </option>
        ))}
      </select>
    </>
  );

  const selectedCriteria = Array.isArray(selectedComp?.criteria) ? selectedComp.criteria : [];
  const selectedMandatoryCount = selectedCriteria.filter((c) => Boolean(c.is_mandatory)).length;
  const selectedOptionalCount = selectedCriteria.length - selectedMandatoryCount;

  const getCriteriaTypeCounts = (comp) => {
    const counts = { moodle_course: 0, project_task: 0, experience: 0, document: 0 };
    if (comp?.criteria_by_type && typeof comp.criteria_by_type === 'object') {
      for (const key of Object.keys(counts)) {
        counts[key] = Number(comp.criteria_by_type[key] || 0);
      }
      return counts;
    }
    if (Array.isArray(comp?.criteria)) {
      for (const item of comp.criteria) {
        if (item?.criterion_type && item.criterion_type in counts) {
          counts[item.criterion_type] += 1;
        }
      }
    }
    return counts;
  };

  return (
    <>
      {actionsSlot && primaryActionNode ? createPortal(primaryActionNode, actionsSlot) : null}
      {tabControlsSlot ? createPortal(inlineFiltersNode, tabControlsSlot) : null}

      <div className={`${styles.staffingSplit} ${selectedComp ? styles.staffingSplitOpen : ''}`}>
        <section className={styles.staffingListPane} aria-label="Список карточек компетенций">
          <div className={styles.competenciesGridHeader}>
            <span>Компетенция</span>
            <span>Категория</span>
            <span className={styles.alignRight}>Курсы</span>
            <span className={styles.alignRight}>Задания</span>
            <span className={styles.alignRight}>Опыт</span>
            <span className={styles.alignRight}>Документы</span>
            <span className={`${styles.listWideOnly} ${styles.alignRightCell}`}>Правило зачёта</span>
          </div>

          <div className={styles.staffingListScroll}>
            {loading ? (
              <div className={styles.skeletonList} aria-busy="true" aria-label="Загрузка компетенций">
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
              </div>
            ) : filteredCompetencies.length === 0 ? (
              <div className={styles.emptyState}>
                <p className={styles.emptyText}>
                  {competencies.length === 0
                    ? 'Карточки компетенций ещё не созданы.'
                    : 'По заданным фильтрам компетенции не найдены.'}
                </p>
                {hasActiveFilters ? (
                  <button type="button" className={styles.secondaryBtn} onClick={resetFilters}>
                    Сбросить фильтры
                  </button>
                ) : (
                  canEdit && (
                    <button type="button" className={styles.primaryBtn} onClick={openCreateDrawer}>
                      <PlusIcon size={15} />
                      <span>Новая компетенция</span>
                    </button>
                  )
                )}
              </div>
            ) : (
              filteredCompetencies.map((comp) => {
                const isSelected = selectedComp?.id === comp.id;
                const severity = getCompetencySeverity(comp);
                const dotClass =
                  severity === 'green'
                    ? styles.dotGreen
                    : severity === 'red'
                      ? styles.dotRed
                      : styles.dotAmber;
                const ruleSummary = formatCompetencyRuleSummary(comp);
                const countsByType = getCriteriaTypeCounts(comp);

                return (
                  <button
                    key={comp.id}
                    type="button"
                    className={`${styles.competenciesGridRow} ${isSelected ? styles.staffingRowSelected : ''}`}
                    onClick={() => setSelectedCompId((prev) => (prev === comp.id ? null : comp.id))}
                    aria-pressed={isSelected}
                  >
                    <span className={styles.staffingRowMain}>
                      <span className={`${styles.staffingDot} ${dotClass}`} aria-hidden="true" />
                      <span className={styles.staffingRowTitle}>
                        {formatCompetencyTitle(comp.name, comp.grade_label)}
                      </span>
                    </span>

                    <span className={styles.gridCellMuted}>{comp.category || '—'}</span>

                    <span className={`${countsByType.moodle_course > 0 ? styles.gridCellValue : styles.gridCellMuted} ${styles.tabular} ${styles.alignRight}`}>
                      {countsByType.moodle_course > 0 ? countsByType.moodle_course : '—'}
                    </span>

                    <span className={`${countsByType.project_task > 0 ? styles.gridCellValue : styles.gridCellMuted} ${styles.tabular} ${styles.alignRight}`}>
                      {countsByType.project_task > 0 ? countsByType.project_task : '—'}
                    </span>

                    <span className={`${countsByType.experience > 0 ? styles.gridCellValue : styles.gridCellMuted} ${styles.tabular} ${styles.alignRight}`}>
                      {countsByType.experience > 0 ? countsByType.experience : '—'}
                    </span>

                    <span className={`${countsByType.document > 0 ? styles.gridCellValue : styles.gridCellMuted} ${styles.tabular} ${styles.alignRight}`}>
                      {countsByType.document > 0 ? countsByType.document : '—'}
                    </span>

                    <span className={`${styles.listWideOnly} ${styles.alignRightCell}`}>
                      <span className={`${styles.tag} ${styles.tabular}`}>{ruleSummary}</span>
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </section>

        {selectedComp && (
          <aside className={styles.staffingInspector} aria-label="Детали выбранной компетенции">
            <div className={styles.inspectorHead}>
              <div className={styles.inspectorTitleRow}>
                <h2 className={styles.inspectorTitle}>
                  {formatCompetencyTitle(selectedComp.name, selectedComp.grade_label)}
                </h2>
                <div className={styles.inspectorActions}>
                  {canEdit && (
                    <>
                      <button
                        type="button"
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                        onClick={() => openEditDrawer(selectedComp)}
                      >
                        <EditIcon size={14} />
                        <span>Изменить</span>
                      </button>
                      <button
                        type="button"
                        className={styles.dangerIconBtn}
                        onClick={() => setDeleteTarget(selectedComp)}
                        aria-label={`Удалить компетенцию ${selectedComp.name}`}
                        title="Удалить компетенцию"
                      >
                        <TrashIcon size={14} />
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    className={styles.iconBtn}
                    onClick={() => setSelectedCompId(null)}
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
                <span className={styles.inspectorStatLabel}>Условий</span>
                <div className={styles.inspectorStatValue}>
                  <span>{selectedCriteria.length}</span>
                </div>
              </div>

              <div className={styles.inspectorStat}>
                <span className={styles.inspectorStatLabel}>Правило зачёта</span>
                <div className={styles.inspectorStatValue}>
                  {formatCompetencyRuleSummary(selectedComp)}
                </div>
              </div>

              <div className={styles.inspectorStat}>
                <span className={styles.inspectorStatLabel}>В должностях</span>
                <div className={styles.inspectorStatValue}>
                  <span>{selectedComp.roles_count ?? linkedRoles.length}</span>
                </div>
              </div>
            </div>

            <div className={styles.inspectorBody}>
              <section className={styles.inspectorSection}>
                <h3 className={styles.inspectorSectionTitle}>Описание</h3>
                {selectedComp.description && String(selectedComp.description).trim() ? (
                  <p className={styles.inspectorText}>{selectedComp.description}</p>
                ) : (
                  <p className={styles.inspectorEmptyText}>Описание компетенции не заполнено.</p>
                )}
              </section>

              <section className={styles.inspectorSection}>
                <h3 className={styles.inspectorSectionTitle}>Параметры зачёта</h3>
                <dl className={styles.inspectorPropGrid}>
                  <dt>Режим зачёта</dt>
                  <dd>
                    {selectedComp.rule_mode === 'mandatory_and_points'
                      ? 'Обязательные + баллы / доп. условия'
                      : 'Все условия обязательны'}
                  </dd>
                  <dt>Состав условий</dt>
                  <dd>{formatCriteriaBreakdown(selectedComp)}</dd>
                  {selectedComp.rule_mode === 'mandatory_and_points' && selectedOptionalCount > 0 && (
                    <>
                      <dt>Порог доп. условий</dt>
                      <dd className={styles.tabular}>
                        {Number(selectedComp.min_optional_points || 0) > 0
                          ? `Минимум ${selectedComp.min_optional_points} б.`
                          : Number(selectedComp.min_optional_count || 0) > 0
                            ? `Минимум ${selectedComp.min_optional_count} из ${selectedOptionalCount}`
                            : 'Без порога'}
                      </dd>
                    </>
                  )}
                </dl>
              </section>

              <section className={styles.inspectorSection}>
                <h3 className={styles.inspectorSectionTitle}>
                  Условия подтверждения ({selectedCriteria.length})
                </h3>
                {selectedCriteria.length > 0 ? (
                  <table className={styles.inspectorCompTable}>
                    <tbody>
                      {selectedCriteria.map((crit, index) => {
                        const TypeIcon = CRITERION_ICONS[crit.criterion_type] || ChecklistIcon;
                        return (
                          <tr key={crit.id ?? `${crit.criterion_type}_${index}`}>
                            <td>
                              <div className={styles.criterionTitleStack}>
                                <span className={styles.criterionListIcon} aria-hidden="true">
                                  <TypeIcon size={14} />
                                </span>
                                <div>
                                  <span className={styles.inspectorCompName}>{crit.title}</span>
                                  <span className={styles.criterionMetaSub}>
                                    {formatCriterionDetail(crit)}
                                  </span>
                                </div>
                              </div>
                            </td>
                            <td className={styles.alignRight}>
                              {crit.is_mandatory || selectedComp.rule_mode === 'all_required' ? (
                                <span className={`${styles.badge} ${styles.badgeAccent}`}>
                                  Обязательное
                                </span>
                              ) : (
                                <span className={`${styles.badge} ${styles.badgeNeutral}`}>
                                  +{crit.points ?? 0} б.
                                </span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                ) : (
                  <p className={styles.inspectorEmptyText}>
                    Условия подтверждения пока не добавлены.
                  </p>
                )}
              </section>

              <section className={styles.inspectorSection}>
                <h3 className={styles.inspectorSectionTitle}>
                  Используется в должностях ({selectedComp.roles_count ?? linkedRoles.length})
                </h3>
                {linkedRoles.length > 0 ? (
                  <div className={styles.inspectorEmpList}>
                    {linkedRoles.map((role) => (
                      <span key={role.id} className={styles.tag}>
                        {role.title}
                        {role.is_required ? ' · обяз.' : ' · жел.'}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className={styles.inspectorEmptyText}>
                    {Number(selectedComp.roles_count ?? 0) > 0
                      ? `Привязана к ${selectedComp.roles_count} ${pluralizeRu(
                          selectedComp.roles_count,
                          'должности',
                          'должностям',
                          'должностям',
                        )} в штатном расписании.`
                      : 'Эта компетенция пока не привязана ни к одной должности.'}
                  </p>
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
          <div
            className={`${styles.drawer} ${styles.drawerWide}`}
            role="dialog"
            aria-modal="true"
            aria-labelledby="competency-drawer-title"
          >
            <header className={styles.drawerHeader}>
              <h2 id="competency-drawer-title">
                {editingComp ? 'Редактирование компетенции' : 'Конструктор компетенции'}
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

            <form id="competency-form" className={styles.drawerBody} onSubmit={handleSubmit} noValidate>
              <div className={`${styles.formSection} ${styles.formSectionFirst}`}>
                <div className={styles.formGrid}>
                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Название компетенции *</span>
                    <input
                      type="text"
                      className={`${styles.input} ${showErrors && validation.fieldErrors.name ? styles.inputError : ''}`}
                      value={form.name}
                      onChange={(e) => setForm((prev) => ({ ...prev, name: e.target.value }))}
                      placeholder="Например, Токарь"
                    />
                    {showErrors && validation.fieldErrors.name && (
                      <p className={styles.fieldError}>{validation.fieldErrors.name}</p>
                    )}
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Класс / разряд</span>
                    <input
                      type="text"
                      className={styles.input}
                      value={form.grade_label}
                      onChange={(e) => setForm((prev) => ({ ...prev, grade_label: e.target.value }))}
                      placeholder="Например, 3 разряд или Senior"
                    />
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Категория</span>
                    <input
                      type="text"
                      className={styles.input}
                      value={form.category}
                      onChange={(e) => setForm((prev) => ({ ...prev, category: e.target.value }))}
                      placeholder="Например, Производство, Охрана труда, Менеджмент"
                    />
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Описание</span>
                    <textarea
                      className={styles.textarea}
                      value={form.description}
                      onChange={(e) => setForm((prev) => ({ ...prev, description: e.target.value }))}
                      placeholder="Краткое содержание и критерии уровня"
                    />
                  </label>
                </div>
              </div>

              <div className={styles.formSection}>
                <h3 className={styles.sectionHeading}>Правило зачёта</h3>
                <div className={styles.segmented} role="group" aria-label="Режим зачёта компетенции">
                  <button
                    type="button"
                    className={`${styles.segmentedBtn} ${form.rule_mode === 'all_required' ? styles.segmentedBtnActive : ''}`}
                    onClick={() => handleRuleModeChange('all_required')}
                  >
                    Все условия обязательны
                  </button>
                  <button
                    type="button"
                    className={`${styles.segmentedBtn} ${form.rule_mode === 'mandatory_and_points' ? styles.segmentedBtnActive : ''}`}
                    onClick={() => handleRuleModeChange('mandatory_and_points')}
                  >
                    Обязательные + баллы
                  </button>
                </div>

                {form.rule_mode === 'mandatory_and_points' && (
                  <>
                    <div className={styles.formGrid} style={{ marginTop: '12px' }}>
                      <label className={styles.field}>
                        <span className={styles.fieldLabel}>Порог баллов</span>
                        <input
                          type="number"
                          min="0"
                          step="1"
                          className={`${styles.input} ${styles.tabular} ${validation.fieldErrors.min_optional_points ? styles.inputError : ''}`}
                          value={form.min_optional_points}
                          onChange={(e) =>
                            setForm((prev) => ({ ...prev, min_optional_points: e.target.value }))
                          }
                        />
                      </label>

                      <label className={styles.field}>
                        <span className={styles.fieldLabel}>Мин. доп. условий</span>
                        <input
                          type="number"
                          min="0"
                          step="1"
                          className={`${styles.input} ${styles.tabular} ${validation.fieldErrors.min_optional_count ? styles.inputError : ''}`}
                          value={form.min_optional_count}
                          onChange={(e) =>
                            setForm((prev) => ({ ...prev, min_optional_count: e.target.value }))
                          }
                        />
                      </label>
                    </div>

                    <div className={styles.ruleSummary}>
                      Обязательных: <strong>{validation.stats.mandatoryCount}</strong>
                      {' · '}Доп. условий: <strong>{validation.stats.optionalCount}</strong>
                      {' '}(сумма {validation.stats.optionalPointsSum} б.)
                      {' · '}Порог: <strong>{Number(form.min_optional_points || 0)} б.</strong>
                    </div>

                    {thresholdError && <p className={styles.fieldError}>{thresholdError}</p>}
                  </>
                )}
              </div>

              <div className={styles.formSection}>
                <h3 className={styles.sectionHeading}>Условия подтверждения</h3>
                <div className={styles.quickAddRow}>
                  {QUICK_ADD_TYPES.map(({ type, label, icon: TypeIcon }) => (
                    <button
                      key={type}
                      type="button"
                      className={styles.quickAddBtn}
                      onClick={() => addCriterion(type)}
                    >
                      <PlusIcon size={14} />
                      <TypeIcon size={14} />
                      <span>{label}</span>
                    </button>
                  ))}
                </div>

                {showErrors && validation.fieldErrors.criteria && (
                  <p className={styles.fieldError}>{validation.fieldErrors.criteria}</p>
                )}

                {form.criteria.map((row) => {
                  const TypeIcon = CRITERION_ICONS[row.criterion_type] || ChecklistIcon;
                  const rowErr = validation.criteriaErrors[row._key] || {};
                  const isFlexible = form.rule_mode === 'mandatory_and_points';

                  return (
                    <div key={row._key} className={styles.criterionRow}>
                      <div className={styles.criterionHeader}>
                        <span className={styles.criterionTypeBadge}>
                          <TypeIcon size={15} />
                          <span>{CRITERION_TYPE_LABELS[row.criterion_type]}</span>
                        </span>

                        <div className={styles.criterionHeaderControls}>
                          {isFlexible && (
                            <>
                              <div className={styles.segmented} role="group" aria-label="Тип зачёта условия">
                                <button
                                  type="button"
                                  className={`${styles.segmentedBtn} ${styles.segmentedBtnSm} ${row.is_mandatory ? styles.segmentedBtnActive : ''}`}
                                  onClick={() => updateCriterion(row._key, { is_mandatory: true, points: 0 })}
                                >
                                  Обязательно
                                </button>
                                <button
                                  type="button"
                                  className={`${styles.segmentedBtn} ${styles.segmentedBtnSm} ${!row.is_mandatory ? styles.segmentedBtnActive : ''}`}
                                  onClick={() =>
                                    updateCriterion(row._key, {
                                      is_mandatory: false,
                                      points: Number(row.points) > 0 ? row.points : 2,
                                    })
                                  }
                                >
                                  По баллам
                                </button>
                              </div>

                              {!row.is_mandatory && (
                                <label className={styles.pointsWrap}>
                                  <span>Баллы</span>
                                  <input
                                    type="number"
                                    min="0"
                                    step="1"
                                    className={`${styles.input} ${styles.pointsInput} ${showErrors && rowErr.points ? styles.inputError : ''}`}
                                    value={row.points}
                                    onChange={(e) => updateCriterion(row._key, { points: e.target.value })}
                                    aria-label="Баллы за условие"
                                  />
                                </label>
                              )}
                            </>
                          )}

                          <button
                            type="button"
                            className={styles.dangerIconBtn}
                            onClick={() => removeCriterion(row._key)}
                            aria-label="Удалить условие"
                            title="Удалить условие"
                          >
                            <TrashIcon size={14} />
                          </button>
                        </div>
                      </div>

                      <div className={styles.formGrid}>
                        {row.criterion_type === 'moodle_course' && (
                          <div className={`${styles.field} ${styles.fieldFull}`}>
                            <div className={styles.fieldLabel}>
                              <span>Курс Moodle</span>
                              <label className={styles.checkboxLabel}>
                                <input
                                  type="checkbox"
                                  checked={Boolean(row.manual_course)}
                                  onChange={(e) =>
                                    updateCriterion(row._key, {
                                      manual_course: e.target.checked,
                                      moodle_course_id: e.target.checked ? '' : row.moodle_course_id,
                                    })
                                  }
                                />
                                <span>Указать курс вручную</span>
                              </label>
                            </div>

                            {!row.manual_course && (
                              <div className={styles.inlineRow}>
                                <select
                                  className={styles.select}
                                  value={row.moodle_course_id === '' ? '' : String(row.moodle_course_id)}
                                  onChange={(e) => handleSelectMoodleCourse(row, e.target.value)}
                                >
                                  <option value="">Выберите курс из Moodle</option>
                                  {moodleCourses.map((course) => (
                                    <option key={course.id} value={String(course.id)}>
                                      {course.fullname}
                                    </option>
                                  ))}
                                </select>
                                <button
                                  type="button"
                                  className={styles.iconBtn}
                                  onClick={() => fetchMoodleCourses(true)}
                                  disabled={refreshingMoodle}
                                  title="Обновить список курсов из Moodle"
                                  aria-label="Обновить список курсов из Moodle"
                                >
                                  <RefreshIcon size={15} />
                                </button>
                              </div>
                            )}
                            {moodleWarning && !row.manual_course && moodleCourses.length === 0 && (
                              <p className={styles.warningNote}>{moodleWarning}</p>
                            )}
                          </div>
                        )}

                        <label className={`${styles.field} ${styles.fieldFull}`}>
                          <span className={styles.fieldLabel}>
                            {row.criterion_type === 'project_task'
                              ? 'Название задания *'
                              : row.criterion_type === 'document'
                                ? 'Название условия *'
                                : 'Название *'}
                          </span>
                          <input
                            type="text"
                            className={`${styles.input} ${showErrors && rowErr.title ? styles.inputError : ''}`}
                            value={row.title}
                            onChange={(e) => updateCriterion(row._key, { title: e.target.value })}
                            placeholder={
                              row.criterion_type === 'moodle_course'
                                ? 'Название курса'
                                : row.criterion_type === 'project_task'
                                  ? 'Например, Изготовление эталонной детали на станке'
                                  : row.criterion_type === 'experience'
                                    ? 'Например, Стажировка на участке ЧПУ'
                                    : 'Например, Действующий диплом сварщика'
                            }
                          />
                          {showErrors && rowErr.title && <p className={styles.fieldError}>{rowErr.title}</p>}
                        </label>

                        {row.criterion_type === 'project_task' && (
                          <label className={`${styles.field} ${styles.fieldFull}`}>
                            <span className={styles.fieldLabel}>Ожидаемый результат</span>
                            <input
                              type="text"
                              className={styles.input}
                              value={row.description}
                              onChange={(e) => updateCriterion(row._key, { description: e.target.value })}
                              placeholder="Краткое описание подтверждаемого результата"
                            />
                          </label>
                        )}

                        {row.criterion_type === 'experience' && (
                          <label className={styles.field}>
                            <span className={styles.fieldLabel}>Срок опыта (мес.)</span>
                            <input
                              type="number"
                              min="1"
                              step="1"
                              className={`${styles.input} ${styles.tabular} ${showErrors && rowErr.required_months ? styles.inputError : ''}`}
                              value={row.required_months}
                              onChange={(e) => updateCriterion(row._key, { required_months: e.target.value })}
                              placeholder="6"
                            />
                            {showErrors && rowErr.required_months && (
                              <p className={styles.fieldError}>{rowErr.required_months}</p>
                            )}
                          </label>
                        )}

                        {row.criterion_type === 'document' && (
                          <label className={styles.field}>
                            <span className={styles.fieldLabel}>Требуемый документ</span>
                            <input
                              type="text"
                              className={styles.input}
                              value={row.document_type_label}
                              onChange={(e) => updateCriterion(row._key, { document_type_label: e.target.value })}
                              placeholder="Например, Диплом сварщика"
                            />
                          </label>
                        )}

                        <label className={styles.field}>
                          <span className={styles.fieldLabel}>Срок (дней)</span>
                          <input
                            type="number"
                            min="1"
                            step="1"
                            className={`${styles.input} ${styles.tabular} ${showErrors && rowErr.target_duration_days ? styles.inputError : ''}`}
                            value={row.target_duration_days}
                            onChange={(e) => updateCriterion(row._key, { target_duration_days: e.target.value })}
                            placeholder="Необязательно"
                          />
                          {showErrors && rowErr.target_duration_days && (
                            <p className={styles.fieldError}>{rowErr.target_duration_days}</p>
                          )}
                        </label>
                      </div>
                    </div>
                  );
                })}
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
                form="competency-form"
                className={styles.primaryBtn}
                disabled={saving || Boolean(thresholdError)}
              >
                {saving ? 'Сохранение...' : 'Сохранить'}
              </button>
            </footer>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Удалить карточку компетенции?"
        message={
          deleteTarget
            ? `Карточка «${formatCompetencyTitle(deleteTarget.name, deleteTarget.grade_label)}» будет удалена вместе со всеми условиями и отметками у сотрудников.`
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
