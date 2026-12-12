import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { canEditHrCatalog } from '../utils/roles.js';
import { BriefcaseIcon } from '../components/DashboardIcons.jsx';
import StaffingRolesSection from '../components/hr/StaffingRolesSection.jsx';
import CompetenciesSection from '../components/hr/CompetenciesSection.jsx';
import EmployeesDirectorySection from '../components/hr/EmployeesDirectorySection.jsx';
import RoadmapsSection from '../components/hr/RoadmapsSection.jsx';
import styles from '../styles/HrWorkspace.module.css';

const TAB_CONFIG = [
  { key: 'staffing', to: '/hr/staffing', label: 'Штатное расписание', title: 'Штатное расписание' },
  { key: 'competencies', to: '/hr/competencies', label: 'Компетенции', title: 'Карточки компетенций' },
  { key: 'employees', to: '/hr/employees', label: 'Сотрудники', title: 'Профили сотрудников' },
  { key: 'roadmaps', to: '/hr/roadmaps', label: 'Карты развития', title: 'Карты развития' },
];

const DIRECTORY_ROLES = new Set(['user', 'manager']);

export default function HrWorkspacePage({ tab = 'staffing' }) {
  const api = useApi();
  const { user } = useAuth();
  const canEdit = canEditHrCatalog(user?.role);

  const [departments, setDepartments] = useState([]);
  const [staffingRoles, setStaffingRoles] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [counts, setCounts] = useState({
    staffing: null,
    competencies: null,
    employees: null,
    roadmaps: null,
  });
  const [actionsSlot, setActionsSlot] = useState(null);
  const [tabControlsSlot, setTabControlsSlot] = useState(null);

  const activeConfig = TAB_CONFIG.find((item) => item.key === tab) || TAB_CONFIG[0];

  useEffect(() => {
    document.title = `${activeConfig.title} | Кадры и роли`;
  }, [activeConfig.title]);

  useEffect(() => {
    let active = true;
    const loadSharedMeta = async () => {
      try {
        const [depts, roles, comps, emps, roadmaps] = await Promise.all([
          api.get('/departments').catch(() => []),
          api.get('/hr/staffing-roles').catch(() => null),
          api.get('/hr/competencies').catch(() => null),
          api.get('/hr/employees').catch(() => null),
          api.get('/hr/roadmaps').catch(() => null),
        ]);
        if (!active) return;
        if (Array.isArray(depts)) setDepartments(depts);
        if (Array.isArray(roles)) setStaffingRoles(roles);
        if (Array.isArray(emps)) setEmployees(emps);
        setCounts((prev) => ({
          staffing: Array.isArray(roles) ? roles.length : prev.staffing,
          competencies: Array.isArray(comps) ? comps.length : prev.competencies,
          employees: Array.isArray(emps)
            ? emps.filter((emp) => DIRECTORY_ROLES.has(emp.role)).length
            : prev.employees,
          roadmaps: Array.isArray(roadmaps) ? roadmaps.length : prev.roadmaps,
        }));
      } catch {
        // Ошибки разделов обрабатываются в самих секциях
      }
    };
    loadSharedMeta();
    return () => {
      active = false;
    };
  }, [api]);

  const handleCountChange = useCallback((sectionKey, value) => {
    setCounts((prev) => (prev[sectionKey] === value ? prev : { ...prev, [sectionKey]: value }));
  }, []);

  const handleStaffingCountChange = useCallback(
    (count) => handleCountChange('staffing', count),
    [handleCountChange],
  );
  const handleCompetenciesCountChange = useCallback(
    (count) => handleCountChange('competencies', count),
    [handleCountChange],
  );
  const handleEmployeesCountChange = useCallback(
    (count) => handleCountChange('employees', count),
    [handleCountChange],
  );
  const handleRoadmapsCountChange = useCallback(
    (count) => handleCountChange('roadmaps', count),
    [handleCountChange],
  );

  return (
    <div className={`${styles.page} ${styles.workspacePage}`}>
      <header className={styles.workspaceHeader}>
        <div className={styles.workspaceTopRow}>
          <div className={styles.workspaceTitleBlock}>
            <span className={styles.workspaceBadge} aria-hidden="true">
              <BriefcaseIcon size={19} />
            </span>
            <div className={styles.workspaceTitleCopy}>
              <h1 className={styles.workspaceTitle}>Кадры и роли</h1>
            </div>
          </div>

          <div ref={setActionsSlot} className={styles.workspaceActions} />
        </div>

        <div className={styles.workspaceTabsRow}>
          <nav className={styles.workspaceTabs} aria-label="Разделы кадрового модуля">
            {TAB_CONFIG.map((item) => {
              const isActive = item.key === activeConfig.key;
              const countValue = counts[item.key];
              return (
                <Link
                  key={item.key}
                  to={item.to}
                  className={`${styles.workspaceTab} ${isActive ? styles.workspaceTabActive : ''}`}
                  aria-current={isActive ? 'page' : undefined}
                >
                  <span>{item.label}</span>
                  {countValue !== null && (
                    <span className={styles.workspaceTabCount}>{countValue}</span>
                  )}
                </Link>
              );
            })}
            {staffingRoles.length > 0 && (
              <Link
                to={`/hr/staffing/${staffingRoles[0].id}/compare`}
                className={styles.workspaceTab}
              >
                <span>Сравнение кандидатов</span>
              </Link>
            )}
          </nav>

          <div ref={setTabControlsSlot} className={styles.workspaceInlineFilters} />
        </div>
      </header>

      <div className={styles.workspaceBody}>
        {activeConfig.key === 'staffing' && (
          <StaffingRolesSection
            canEdit={canEdit}
            departments={departments}
            employees={employees}
            actionsSlot={actionsSlot}
            tabControlsSlot={tabControlsSlot}
            onCountChange={handleStaffingCountChange}
            onRolesChange={setStaffingRoles}
            onEmployeesChange={setEmployees}
          />
        )}

        {activeConfig.key === 'competencies' && (
          <CompetenciesSection
            canEdit={canEdit}
            staffingRoles={staffingRoles}
            actionsSlot={actionsSlot}
            tabControlsSlot={tabControlsSlot}
            onCountChange={handleCompetenciesCountChange}
          />
        )}

        {activeConfig.key === 'employees' && (
          <EmployeesDirectorySection
            departments={departments}
            tabControlsSlot={tabControlsSlot}
            onCountChange={handleEmployeesCountChange}
          />
        )}

        {activeConfig.key === 'roadmaps' && (
          <RoadmapsSection
            canEdit={canEdit}
            departments={departments}
            staffingRoles={staffingRoles}
            employees={employees}
            actionsSlot={actionsSlot}
            tabControlsSlot={tabControlsSlot}
            onCountChange={handleRoadmapsCountChange}
          />
        )}
      </div>
    </div>
  );
}
