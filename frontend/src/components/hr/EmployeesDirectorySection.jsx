import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../../api/client.js';
import { ChevronIcon, CompareIcon, SearchIcon } from '../DashboardIcons.jsx';
import {
  formatExperienceYears,
  getInitials,
  pluralizeRu,
} from '../../utils/hrCompetencies.js';
import styles from '../../styles/HrWorkspace.module.css';

const VISIBLE_EMPLOYEE_ROLES = new Set(['user', 'manager']);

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

export default function EmployeesDirectorySection({
  departments,
  tabControlsSlot = null,
  onCountChange,
}) {
  const api = useApi();
  const navigate = useNavigate();

  const [employees, setEmployees] = useState([]);
  const [staffingRoles, setStaffingRoles] = useState([]);
  const [loading, setLoading] = useState(true);

  const [search, setSearch] = useState('');
  const [departmentFilter, setDepartmentFilter] = useState('');
  const [roleFilter, setRoleFilter] = useState('');

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const [empsData, rolesData] = await Promise.all([
        api.get('/hr/employees'),
        api.get('/hr/staffing-roles'),
      ]);
      const list = Array.isArray(empsData)
        ? empsData.filter((emp) => VISIBLE_EMPLOYEE_ROLES.has(emp.role))
        : [];
      setEmployees(list);
      setStaffingRoles(Array.isArray(rolesData) ? rolesData : []);
      onCountChange?.(list.length);
    } catch (error) {
      toast.error(error?.message || 'Не удалось загрузить список сотрудников');
    } finally {
      setLoading(false);
    }
  }, [api, onCountChange]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  const filteredEmployees = useMemo(() => {
    const q = search.trim().toLowerCase();
    return employees.filter((emp) => {
      if (departmentFilter && String(emp.department_id ?? '') !== departmentFilter) {
        return false;
      }
      if (roleFilter === 'unassigned') {
        if (emp.staffing_role_id !== null && emp.staffing_role_id !== undefined) return false;
      } else if (roleFilter && String(emp.staffing_role_id ?? '') !== roleFilter) {
        return false;
      }
      if (!q) return true;
      return (
        String(emp.name || '').toLowerCase().includes(q) ||
        String(emp.email || '').toLowerCase().includes(q) ||
        String(emp.department || '').toLowerCase().includes(q) ||
        String(emp.staffing_role_title || emp.position || '').toLowerCase().includes(q)
      );
    });
  }, [employees, search, departmentFilter, roleFilter]);

  const openProfile = (userId) => {
    navigate(`/hr/employees/${userId}`);
  };

  const resetFilters = () => {
    setSearch('');
    setDepartmentFilter('');
    setRoleFilter('');
  };

  const hasActiveFilters = Boolean(search.trim() || departmentFilter || roleFilter);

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
          placeholder="Поиск сотрудника..."
          aria-label="Поиск по ФИО, email или роли"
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

      <select
        className={`${styles.select} ${styles.workspaceFilterSelect}`}
        value={roleFilter}
        onChange={(e) => setRoleFilter(e.target.value)}
        aria-label="Фильтр по штатной роли"
      >
        <option value="">Все штатные роли</option>
        <option value="unassigned">Без штатной роли</option>
        {staffingRoles.map((role) => (
          <option key={role.id} value={String(role.id)}>
            {role.title}
          </option>
        ))}
      </select>

      {staffingRoles.length > 0 && (
        <button
          type="button"
          className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
          onClick={() => navigate(`/hr/staffing/${roleFilter && roleFilter !== 'unassigned' ? roleFilter : staffingRoles[0].id}/compare?mode=1on1`)}
        >
          <CompareIcon size={14} />
          <span>Сравнить 1-на-1</span>
        </button>
      )}
    </>
  );

  return (
    <>
      {tabControlsSlot ? createPortal(inlineFiltersNode, tabControlsSlot) : null}

      <div className={styles.staffingSplit}>
        <section className={styles.staffingListPane} aria-label="Реестр сотрудников">
          <div className={styles.employeesListGridHeader}>
            <span>Сотрудник</span>
            <span className={styles.employeesHideMobile}>Должность и отдел</span>
            <span className={styles.employeesHideMobile}>Стаж</span>
            <span className={styles.employeesHideTablet}>Документы</span>
            <span>Компетенции</span>
            <span className={styles.employeesHideTablet}>Курсы Moodle</span>
            <span aria-hidden="true" />
          </div>

          <div className={styles.staffingListScroll}>
            {loading ? (
              <div className={styles.skeletonList} aria-busy="true" aria-label="Загрузка реестра сотрудников">
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
                <div className={styles.skeletonRow} />
              </div>
            ) : filteredEmployees.length === 0 ? (
              <div className={styles.emptyState}>
                <p className={styles.emptyText}>
                  {employees.length === 0
                    ? 'В доступных подразделениях пока нет активных сотрудников.'
                    : 'По заданным фильтрам сотрудники не найдены.'}
                </p>
                {hasActiveFilters && (
                  <button type="button" className={styles.secondaryBtn} onClick={resetFilters}>
                    Сбросить фильтры
                  </button>
                )}
              </div>
            ) : (
              filteredEmployees.map((emp) => {
                const compPct =
                  emp.competencies_total > 0
                    ? Math.round((emp.competencies_reached / emp.competencies_total) * 100)
                    : 0;
                const roleLabel = emp.staffing_role_title || emp.position || 'Роль не назначена';

                return (
                  <button
                    key={emp.id}
                    type="button"
                    className={styles.employeesListRow}
                    onClick={() => openProfile(emp.id)}
                  >
                    <span className={styles.employeesIdentity}>
                      <span
                        className={styles.employeesAvatarCircle}
                        style={{ background: avatarColorFor(emp.id || emp.name) }}
                        aria-hidden="true"
                      >
                        {employeeInitials(emp)}
                      </span>
                      <span className={styles.staffingRowText}>
                        <span className={styles.staffingRowTitle}>{emp.name || emp.email}</span>
                        <span className={styles.staffingRowMeta}>{emp.email || '—'}</span>
                      </span>
                    </span>

                    <span className={`${styles.employeesCellTruncate} ${styles.employeesHideMobile}`}>
                      <span className={styles.staffingRowTitle}>{roleLabel}</span>
                      <span className={styles.staffingRowMeta}>{emp.department || 'Без подразделения'}</span>
                    </span>

                    <span className={`${styles.tabular} ${styles.employeesHideMobile}`}>
                      {formatExperienceYears(emp.experience_years)}
                    </span>

                    <span className={styles.employeesHideTablet}>
                      {emp.documents_total === 0 ? (
                        <span className={styles.staffingRowMeta}>—</span>
                      ) : (() => {
                        const verified = emp.documents_verified ?? 0;
                        const pending = emp.documents_pending ?? 0;
                        const expired = emp.documents_expired ?? 0;
                        const rejected = Math.max(0, (emp.documents_total ?? 0) - verified - pending - expired);
                        const issuesTotal = pending + expired + rejected;
                        const issueLines = [
                          expired > 0
                            ? `${expired} ${pluralizeRu(expired, 'просрочен', 'просрочено', 'просрочено')}`
                            : null,
                          pending > 0 ? `${pending} на проверке` : null,
                          rejected > 0
                            ? `${rejected} ${pluralizeRu(rejected, 'отклонён', 'отклонено', 'отклонено')}`
                            : null,
                        ].filter(Boolean);

                        return (
                          <span
                            className={`${styles.docsCompactWrap} ${styles.tabular}`}
                            aria-label={
                              issueLines.length
                                ? `Подтверждено: ${verified}; проблемы: ${issueLines.join(', ')}`
                                : `Подтверждено документов: ${verified}`
                            }
                          >
                            <span className={styles.docsVerifiedNum}>{verified}</span>
                            {issuesTotal > 0 && (
                              <>
                                <span
                                  className={`${styles.docsIssuesNum} ${
                                    expired > 0 || rejected > 0 ? styles.docsIssuesRed : styles.docsIssuesAmber
                                  }`}
                                >
                                  ({issuesTotal})
                                </span>
                                <span className={styles.docsHoverTooltip} role="tooltip">
                                  {issueLines.map((line) => (
                                    <span key={line}>{line}</span>
                                  ))}
                                </span>
                              </>
                            )}
                          </span>
                        );
                      })()}
                    </span>

                    <span className={styles.employeesCompCell}>
                      {emp.competencies_total === 0 ? (
                        <span className={styles.staffingRowMeta}>—</span>
                      ) : (
                        <>
                          <span className={styles.staffingRatio}>
                            {emp.competencies_reached} / {emp.competencies_total}
                          </span>
                          <span className={styles.progressTrack} aria-hidden="true">
                            <span
                              className={`${styles.progressFill} ${
                                emp.competencies_reached === emp.competencies_total
                                  ? styles.progressFillDone
                                  : ''
                              }`}
                              style={{ width: `${compPct}%`, display: 'block' }}
                            />
                          </span>
                        </>
                      )}
                    </span>

                    <span className={`${styles.employeesMoodleCell} ${styles.employeesHideTablet}`}>
                      {emp.moodle_total_count > 0 ? `${emp.moodle_completed_count} завершено` : '—'}
                    </span>

                    <span className={styles.employeesRowChevron} aria-hidden="true">
                      <ChevronIcon size={16} />
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </section>
      </div>
    </>
  );
}
