import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { canEditHrCatalog } from '../utils/roles.js';
import { computeComparisonSummary, filterComparisonRows, sortComparisonRows } from '../utils/hrGapAnalysis.js';
import { ArrowLeftIcon, CompareIcon, RefreshIcon, SearchIcon } from '../components/DashboardIcons.jsx';
import ComparisonMatrix from '../components/hr/ComparisonMatrix.jsx';
import HeadToHeadComparison from '../components/hr/HeadToHeadComparison.jsx';
import CreateRoadmapDrawer from '../components/hr/CreateRoadmapDrawer.jsx';
import ConfirmDialog from '../mcp/components/ConfirmDialog.tsx';
import styles from '../styles/HrWorkspace.module.css';

function ComparisonHeader({
  data,
  roles,
  refresh,
  busy,
  viewMode,
  setViewMode,
  scope,
  setScope,
  selectedIds,
  clearSelection,
  onOpenHeadToHead,
  onChangeTargetRole,
  filters,
  setFilters,
}) {
  const { role, rows, summary } = data;
  const departments = useMemo(() => {
    const names = new Map(rows.filter((r) => r.department_id != null).map((r) => [r.department_id, r.department]));
    return [...names].sort((a, b) => a[1].localeCompare(b[1], 'ru'));
  }, [rows]);
  const tabs = [
    ['all', 'Все', rows.length],
    ['assigned', 'На должности', summary.assigned_count],
    ['candidates', 'Кандидаты', summary.candidates_count],
    ['selected', 'Выбранные', selectedIds.size],
  ];
  const control = (key) => ({
    value: filters[key],
    onChange: (e) => setFilters({ ...filters, [key]: e.target.value }),
  });
  const selectClass = `${styles.select} ${styles.workspaceFilterSelect}`;
  return (
    <header className={styles.workspaceHeader}>
      <div className={styles.workspaceTopRow}>
        <Link className={styles.backLink} to="/hr/staffing">
          <ArrowLeftIcon size={15} /> Штатное расписание
        </Link>
        <div className={styles.compareHeaderActions}>
          <div className={styles.segmented} role="tablist" aria-label="Режим сравнения">
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'matrix'}
              className={`${styles.segmentedBtn} ${viewMode === 'matrix' ? styles.segmentedBtnActive : ''}`}
              onClick={() => setViewMode('matrix')}
            >
              Матрица
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === '1on1'}
              className={`${styles.segmentedBtn} ${viewMode === '1on1' ? styles.segmentedBtnActive : ''}`}
              onClick={() => setViewMode('1on1')}
            >
              <CompareIcon size={14} /> Сравнение 1-на-1
            </button>
          </div>
          <button className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`} disabled={busy} onClick={refresh}>
            <RefreshIcon size={15} /> Обновить
          </button>
        </div>
      </div>
      <div className={styles.compareTitle}>
        <h1 className={styles.workspaceTitle}>{role.title}</h1>
        {roles.length > 0 && (
          <label className={styles.targetRolePickerWrap}>
            <span>Желаемая должность:</span>
            <select
              className={`${styles.select} ${styles.workspaceFilterSelect}`}
              aria-label="Выбрать желаемую должность"
              value={String(role.id)}
              onChange={(e) => onChangeTargetRole(e.target.value)}
            >
              {roles.map((item) => (
                <option key={item.id} value={String(item.id)}>
                  {[item.title, item.department_name].filter(Boolean).join(' · ')}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {viewMode === 'matrix' && (
        <div className={`${styles.workspaceTabsRow} ${styles.compareTools}`}>
          <nav className={styles.workspaceTabs} aria-label="Группы сотрудников">
            {tabs.map(([key, title, count]) => (
              <button
                key={key}
                type="button"
                aria-pressed={scope === key}
                disabled={key === 'selected' && !count}
                className={`${styles.workspaceTab} ${scope === key ? styles.workspaceTabActive : ''}`}
                onClick={() => setScope(key)}
              >
                {title}
                <span className={`${styles.workspaceTabCount} ${key === 'selected' && count >= 2 ? styles.badgeAccent : ''}`}>
                  {count}
                </span>
              </button>
            ))}
            {selectedIds.size >= 2 && (
              <button
                type="button"
                className={`${styles.primaryBtn} ${styles.secondaryBtnSm}`}
                onClick={onOpenHeadToHead}
              >
                <CompareIcon size={14} />
                <span>Сравнить 1-на-1 ({Math.min(selectedIds.size, 4)})</span>
              </button>
            )}
            {selectedIds.size > 0 && (
              <button type="button" className={styles.backLink} onClick={clearSelection}>
                Сбросить выбор
              </button>
            )}
          </nav>
          <div className={styles.workspaceInlineFilters}>
            <div className={styles.workspaceSearchWrap}>
              <span className={styles.searchIcon}><SearchIcon size={15} /></span>
              <input
                type="search"
                className={`${styles.input} ${styles.workspaceSearchInput}`}
                placeholder="ФИО, почта, отдел"
                aria-label="Поиск по ФИО, почте или отделу"
                {...control('search')}
              />
            </div>
            <select className={selectClass} aria-label="Подразделение" {...control('departmentId')}>
              <option value="">Все отделы</option>
              {departments.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
            <select className={selectClass} aria-label="Статус готовности" {...control('status')}>
              <option value="">Все статусы</option>
              <option value="ready">Готовы</option>
              <option value="partial">Частично</option>
              <option value="gap">С пробелами</option>
            </select>
            <select className={selectClass} aria-label="Сортировка" {...control('sort')}>
              <option value="readiness">Готовность ↓</option>
              <option value="gaps">Пробелы ↑</option>
              <option value="name">ФИО А–Я</option>
            </select>
          </div>
        </div>
      )}
    </header>
  );
}

function ComparisonStats({ rows, vacancies }) {
  const { ready, partial, gap, average } = computeComparisonSummary(rows);
  return (
    <div className={styles.compareStats} aria-live="polite">
      <span>Готовы <b style={{ color: 'var(--green)' }}>{ready}</b></span>
      <span>Частично готовы <b style={{ color: 'var(--amber)' }}>{partial}</b></span>
      <span>Есть пробелы <b style={{ color: 'var(--red)' }}>{gap}</b></span>
      <span>Средняя готовность <b>{average == null ? '—' : `${average}%`}</b></span>
      <span>{vacancies ? <>Вакансий <b>{vacancies}</b></> : 'Укомплектовано'}</span>
    </div>
  );
}

const initialFilters = { search: '', departmentId: '', status: '', sort: 'readiness' };

export default function HrRoleComparisonPage() {
  const { roleId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const api = useApi();
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [roles, setRoles] = useState([]);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [viewMode, setViewModeState] = useState(() => (searchParams.get('mode') === '1on1' ? '1on1' : 'matrix'));
  const [scope, setScope] = useState('all');
  const [filters, setFilters] = useState(initialFilters);
  const [selectedIds, setSelectedIds] = useState(() => {
    const raw = searchParams.get('users') || '';
    const parsed = raw
      .split(',')
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isInteger(n) && n > 0);
    return new Set(parsed);
  });
  const [unassignTarget, setUnassignTarget] = useState(null);
  const [roadmapTarget, setRoadmapTarget] = useState(null);

  const setViewMode = (nextMode) => {
    setViewModeState(nextMode);
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (nextMode === '1on1') next.set('mode', '1on1');
      else next.delete('mode');
      return next;
    }, { replace: true });
  };

  const handleChangeTargetRole = (nextRoleId) => {
    const suffix = viewMode === '1on1' ? '?mode=1on1' : '';
    navigate(`/hr/staffing/${nextRoleId}/compare${suffix}`);
  };

  useEffect(() => {
    const controller = new AbortController();
    api.get('/hr/staffing-roles', { signal: controller.signal }).then(setRoles).catch((err) => {
      if (!controller.signal.aborted) toast.error(err.message);
    });
    return () => controller.abort();
  }, [api, revision]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setBusy(true);
    setError('');
    api.get(`/hr/staffing-roles/${roleId}/gap-matrix`, { signal }).then((result) => {
      if (signal.aborted) return;
      document.title = `${result.role.title} · Сравнение | Кадры и роли`;
      setData(result);
      const ids = new Set(result.rows.map((row) => row.user_id));
      setSelectedIds((prev) => new Set([...prev].filter((id) => ids.has(id))));
      setFilters((prev) => (
        prev.departmentId && !result.rows.some((r) => String(r.department_id) === prev.departmentId)
          ? { ...prev, departmentId: '' }
          : prev
      ));
    }).catch((err) => {
      if (!signal.aborted) setError(err.message);
    }).finally(() => {
      if (!signal.aborted) setBusy(false);
    });
    return () => controller.abort();
  }, [api, roleId, revision]);

  useEffect(() => {
    if (!selectedIds.size && scope === 'selected') setScope('all');
  }, [selectedIds, scope]);

  const rows = useMemo(() => sortComparisonRows(
    filterComparisonRows(data?.rows || [], { ...filters, scope, selectedIds }),
    filters.sort,
  ), [data, filters, scope, selectedIds]);

  function select(ids, checked) {
    const next = new Set(selectedIds);
    for (const id of ids) {
      if (checked) next.add(id);
      else next.delete(id);
    }
    setSelectedIds(next);
  }

  function refresh() {
    setRevision((prev) => prev + 1);
  }

  async function assign(row) {
    setBusy(true);
    try {
      await api.put(`/hr/employees/${row.user_id}/profile`, { staffing_role_id: data.role.id });
      toast.success(`Назначение сохранено. ${row.name} — ${data.role.title}`);
      refresh();
    } catch (err) {
      setBusy(false);
      toast.error(err.message);
    }
  }

  async function confirmUnassign() {
    const row = unassignTarget;
    if (!row) return;
    setUnassignTarget(null);
    setBusy(true);
    try {
      await api.put(`/hr/employees/${row.user_id}/profile`, { staffing_role_id: null });
      toast.success(`${row.name} снят с должности «${data.role.title}»`);
      refresh();
    } catch (err) {
      setBusy(false);
      toast.error(err.message);
    }
  }

  function openDetail(userId, competencyId) {
    const base = `/hr/staffing/${roleId}/compare/${userId}`;
    navigate(competencyId ? `${base}?competency=${competencyId}` : base);
  }

  const canEdit = canEditHrCatalog(user?.role);
  const onAssign = canEdit ? assign : null;
  const onUnassign = canEdit ? (row) => setUnassignTarget(row) : null;
  const onCreateRoadmap = canEdit ? (row) => setRoadmapTarget(row) : null;
  const role = data?.role;
  const hasCompetencies = role?.competencies.length > 0;

  return (
    <div className={`${styles.page} ${styles.workspacePage} ${styles.comparePage}`}>
      {error ? (
        <div className={styles.emptyState} role="alert">
          <p>Не удалось открыть сравнение. {error}</p>
          <Link className={styles.backLink} to="/hr/staffing">Вернуться к должностям</Link>
          <button type="button" className={styles.secondaryBtn} onClick={refresh}>Повторить</button>
        </div>
      ) : !data ? (
        <div className={styles.skeletonList} aria-busy="true" aria-label="Загрузка сравнения">
          {Array.from({ length: 6 }, (_, idx) => <div key={idx} className={styles.skeletonRow} />)}
        </div>
      ) : (
        <>
          <ComparisonHeader
            {...{ data, roles, refresh, busy, viewMode, setViewMode, scope, setScope, selectedIds, filters, setFilters }}
            clearSelection={() => setSelectedIds(new Set())}
            onOpenHeadToHead={() => setViewMode('1on1')}
            onChangeTargetRole={handleChangeTargetRole}
          />
          <div className={styles.workspaceBody}>
            {viewMode === '1on1' ? (
              <HeadToHeadComparison
                targetRoleId={role?.id}
                roles={roles}
                allCandidates={data?.rows || []}
                initialUserIds={[...selectedIds]}
                canEdit={canEdit}
                onTargetRoleChange={handleChangeTargetRole}
                onAssign={onAssign}
                onCreateRoadmap={onCreateRoadmap}
                onDataMutated={refresh}
              />
            ) : (
              <>
                <ComparisonStats rows={rows} vacancies={role.vacancy_count} />
                {!hasCompetencies && (
                  <div className={styles.compareNotice}>
                    К должности ещё не привязаны компетенции
                    <Link to="/hr/staffing">Штатное расписание</Link>
                  </div>
                )}
                {rows.length ? (
                  <ComparisonMatrix
                    {...{ role, rows, selectedIds, select, busy, onAssign, onUnassign, onCreateRoadmap }}
                    onOpen={openDetail}
                  />
                ) : (
                  <div className={styles.emptyState}>
                    <p className={styles.emptyText}>В этой группе нет сотрудников по заданным условиям.</p>
                    <button
                      type="button"
                      className={styles.secondaryBtn}
                      onClick={() => { setFilters(initialFilters); setScope('all'); }}
                    >
                      Сбросить фильтры
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
          <ConfirmDialog
            open={Boolean(unassignTarget)}
            title="Убрать сотрудника с должности?"
            message={
              unassignTarget
                ? `${unassignTarget.name} будет снят с должности «${role.title}». История подтверждённых компетенций и документов сохранится.`
                : ''
            }
            confirmLabel="Убрать с должности"
            cancelLabel="Отмена"
            danger
            onConfirm={confirmUnassign}
            onCancel={() => setUnassignTarget(null)}
          />

          <CreateRoadmapDrawer
            open={Boolean(roadmapTarget)}
            onClose={() => setRoadmapTarget(null)}
            employees={roadmapTarget ? [{ id: roadmapTarget.user_id, name: roadmapTarget.name, department: roadmapTarget.department }] : []}
            staffingRoles={role ? [role] : []}
            defaultUserId={roadmapTarget?.user_id}
            defaultRoleId={role?.id}
            lockEmployee
            lockRole
            onCreated={refresh}
          />
        </>
      )}
    </div>
  );
}
