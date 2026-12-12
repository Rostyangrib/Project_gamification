import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../../api/client.js';
import { ChevronIcon, RouteIcon, SearchIcon } from '../DashboardIcons.jsx';
import { getInitials, pluralizeRu } from '../../utils/hrCompetencies.js';
import { ROADMAP_STATUS_LABELS, formatDateRangeRu } from '../../utils/hrRoadmaps.js';
import CreateRoadmapDrawer from './CreateRoadmapDrawer.jsx';
import styles from '../../styles/HrWorkspace.module.css';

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

function getPlanStatusBadgeClass(status) {
  if (status === 'active') return styles.badgeOrange;
  if (status === 'completed') return styles.badgeGreen;
  return styles.badgeNeutral;
}

export default function RoadmapsSection({
  canEdit = false,
  departments = [],
  staffingRoles = [],
  employees = [],
  actionsSlot = null,
  tabControlsSlot = null,
  onCountChange = null,
}) {
  const api = useApi();
  const navigate = useNavigate();

  const [plans, setPlans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [departmentFilter, setDepartmentFilter] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [createOpen, setCreateOpen] = useState(false);

  const fetchPlans = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.get('/hr/roadmaps');
      const list = Array.isArray(data) ? data : [];
      setPlans(list);
      onCountChange?.(list.length);
    } catch (error) {
      toast.error(error?.message || 'Не удалось загрузить карты развития');
    } finally {
      setLoading(false);
    }
  }, [api, onCountChange]);

  useEffect(() => {
    fetchPlans();
  }, [fetchPlans]);

  const filteredPlans = useMemo(() => {
    const q = search.trim().toLowerCase();
    return plans.filter((plan) => {
      if (statusFilter && plan.status !== statusFilter) return false;
      if (departmentFilter && String(plan.employee?.department_id ?? '') !== departmentFilter) return false;
      if (roleFilter && String(plan.target_role_id ?? '') !== roleFilter) return false;
      if (!q) return true;
      return (
        String(plan.employee?.name || '').toLowerCase().includes(q) ||
        String(plan.employee?.email || '').toLowerCase().includes(q) ||
        String(plan.employee?.department || '').toLowerCase().includes(q) ||
        String(plan.target_role_title || '').toLowerCase().includes(q) ||
        String(plan.title || '').toLowerCase().includes(q)
      );
    });
  }, [plans, search, statusFilter, departmentFilter, roleFilter]);

  const hasActiveFilters = Boolean(search.trim() || statusFilter || departmentFilter || roleFilter);

  const resetFilters = () => {
    setSearch('');
    setStatusFilter('');
    setDepartmentFilter('');
    setRoleFilter('');
  };

  const actionsNode = canEdit ? (
    <button
      type="button"
      className={styles.primaryBtn}
      onClick={() => setCreateOpen(true)}
    >
      <RouteIcon size={16} />
      <span>Сформировать маршрут</span>
    </button>
  ) : null;

  const inlineFiltersNode = (
    <>
      <div className={`${styles.workspaceSearchWrap} ${styles.roadmapsFilterSearch}`}>
        <span className={styles.searchIcon}>
          <SearchIcon size={15} />
        </span>
        <input
          type="search"
          className={`${styles.input} ${styles.workspaceSearchInput}`}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="ФИО или должность…"
          aria-label="Поиск по ФИО или должности"
        />
      </div>

      <select
        className={`${styles.select} ${styles.workspaceFilterSelect} ${styles.roadmapsFilterSelect}`}
        value={statusFilter}
        onChange={(e) => setStatusFilter(e.target.value)}
        aria-label="Статус маршрута"
      >
        <option value="">Все статусы</option>
        <option value="active">Активные</option>
        <option value="draft">Черновики</option>
        <option value="completed">Завершённые</option>
        <option value="archived">Архив</option>
      </select>

      <select
        className={`${styles.select} ${styles.workspaceFilterSelect} ${styles.roadmapsFilterSelect}`}
        value={departmentFilter}
        onChange={(e) => setDepartmentFilter(e.target.value)}
        aria-label="Подразделение"
      >
        <option value="">Все подразделения</option>
        {departments.map((dept) => (
          <option key={dept.id} value={String(dept.id)}>
            {dept.name}
          </option>
        ))}
      </select>

      <select
        className={`${styles.select} ${styles.workspaceFilterSelect} ${styles.roadmapsFilterSelect}`}
        value={roleFilter}
        onChange={(e) => setRoleFilter(e.target.value)}
        aria-label="Целевая должность"
      >
        <option value="">Все должности</option>
        {staffingRoles.map((role) => (
          <option key={role.id} value={String(role.id)}>
            {role.title}
          </option>
        ))}
      </select>
    </>
  );

  return (
    <>
      {actionsSlot && actionsNode ? createPortal(actionsNode, actionsSlot) : null}
      {tabControlsSlot ? createPortal(inlineFiltersNode, tabControlsSlot) : null}

      <div className={styles.staffingSplit}>
        <section className={styles.staffingListPane} aria-label="Реестр карт развития">
          <div className={styles.roadmapsListHeader}>
            <span>Сотрудник</span>
            <span className={styles.employeesHideMobile}>Целевая должность</span>
            <span>Статус</span>
            <span>Прогресс</span>
            <span className={styles.employeesHideTablet}>Готовность</span>
            <span className={styles.employeesHideMobile}>Срок</span>
            <span aria-hidden="true" />
          </div>

          <div className={styles.staffingListScroll}>
            {loading ? (
              <div className={styles.skeletonList} aria-busy="true" aria-label="Загрузка карт развития">
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
              </div>
            ) : filteredPlans.length === 0 ? (
              <div className={styles.emptyState}>
                <p className={styles.emptyText}>
                  {plans.length === 0
                    ? 'Карт развития пока нет. Сформируйте первый маршрут для сотрудника или кандидата.'
                    : 'По заданным фильтрам карты развития не найдены.'}
                </p>
                {hasActiveFilters ? (
                  <button type="button" className={styles.secondaryBtn} onClick={resetFilters}>
                    Сбросить фильтры
                  </button>
                ) : canEdit ? (
                  <button type="button" className={styles.primaryBtn} onClick={() => setCreateOpen(true)}>
                    <RouteIcon size={16} />
                    <span>Сформировать маршрут</span>
                  </button>
                ) : null}
              </div>
            ) : (
              filteredPlans.map((plan) => {
                const emp = plan.employee;
                const initPct = plan.initial_readiness_percent;
                const curPct = plan.current_readiness_percent;
                const readinessText =
                  initPct != null && curPct != null
                    ? `${initPct}% → ${curPct}%`
                    : curPct != null
                      ? `${curPct}%`
                      : '—';

                return (
                  <button
                    key={plan.id}
                    type="button"
                    className={styles.roadmapsListRow}
                    onClick={() => navigate(`/hr/roadmaps/${plan.id}`)}
                  >
                    <span className={styles.employeesIdentity}>
                      <span
                        className={styles.employeesAvatarCircle}
                        style={{ background: avatarColorFor(emp?.id || emp?.name) }}
                        aria-hidden="true"
                      >
                        {getInitials(emp?.first_name, emp?.last_name, emp?.name || emp?.email)}
                      </span>
                      <span className={styles.staffingRowText}>
                        <span className={styles.staffingRowTitle}>{emp?.name || 'Сотрудник'}</span>
                        <span className={styles.staffingRowMeta}>{emp?.department || 'Без подразделения'}</span>
                      </span>
                    </span>

                    <span className={`${styles.employeesCellTruncate} ${styles.employeesHideMobile}`}>
                      <span className={styles.roadmapRoleInline}>
                        <span className={styles.staffingRowTitle}>{plan.target_role_title || '—'}</span>
                        {plan.is_candidate && (
                          <span className={`${styles.badge} ${styles.badgeNeutral}`}>Кандидат</span>
                        )}
                      </span>
                    </span>

                    <span>
                      <span className={`${styles.badge} ${getPlanStatusBadgeClass(plan.status)}`}>
                        {ROADMAP_STATUS_LABELS[plan.status] || plan.status}
                      </span>
                    </span>

                    <span className={styles.roadmapProgressCell}>
                      <span className={styles.roadmapProgressTop}>
                        <strong className={styles.tabular}>
                          {plan.completed_items} / {plan.total_items}
                        </strong>
                        {plan.overdue_items_count > 0 && (
                          <span className={styles.roadmapOverdueLabel}>
                            {plan.overdue_items_count}{' '}
                            {pluralizeRu(plan.overdue_items_count, 'просрочен', 'просрочено', 'просрочено')}
                          </span>
                        )}
                      </span>
                      <span className={styles.compThinBar}>
                        <span
                          style={{
                            width: `${plan.progress_percent}%`,
                            background:
                              plan.overdue_items_count > 0
                                ? 'var(--dot-red)'
                                : plan.progress_percent === 100
                                  ? 'var(--dot-green)'
                                  : 'var(--accent)',
                          }}
                        />
                      </span>
                    </span>

                    <span className={`${styles.tabular} ${styles.employeesHideTablet} ${styles.roadmapReadinessCell}`}>
                      {readinessText}
                    </span>

                    <span className={`${styles.tabular} ${styles.employeesHideMobile} ${styles.roadmapPeriodCell}`}>
                      {formatDateRangeRu(plan.start_date, plan.target_date)}
                    </span>

                    <span className={styles.roadmapRowChevron} aria-hidden="true">
                      <ChevronIcon direction="right" size={16} />
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </section>
      </div>

      <CreateRoadmapDrawer
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        employees={employees}
        staffingRoles={staffingRoles}
        onCreated={fetchPlans}
      />
    </>
  );
}
