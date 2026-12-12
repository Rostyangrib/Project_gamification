import React, { useCallback, useEffect, useState } from 'react';
import { useApi } from '../api/client.js';
import {
  BookIcon,
  ChecklistIcon,
  ChevronIcon,
  ClockIcon,
  DocumentIcon,
  RefreshIcon,
  RouteIcon,
} from '../components/DashboardIcons.jsx';
import RoadmapTimeline from '../components/hr/RoadmapTimeline.jsx';
import {
  COMPETENCY_STATUS_LABELS,
  CRITERION_STATUS_LABELS,
  FORMAL_CHECK_STATUS_LABELS,
  formatCompetencyTitle,
  formatDateRu,
  pluralizeRu,
} from '../utils/hrCompetencies.js';
import styles from '../styles/HrWorkspace.module.css';

const CRITERION_ICONS = {
  moodle_course: BookIcon,
  project_task: ChecklistIcon,
  experience: ClockIcon,
  document: DocumentIcon,
};

function getCompEdgeClass(status) {
  if (status === 'reached') return styles.checkEdgeGreen;
  if (status === 'in_progress') return styles.checkEdgeAmber;
  return styles.checkEdgeRed;
}

function getFormalEdgeClass(status) {
  if (status === 'matched') return styles.checkEdgeGreen;
  if (status === 'missing_data') return styles.checkEdgeAmber;
  return styles.checkEdgeRed;
}

export default function EmployeeRoadmapPage() {
  const api = useApi();

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [activeTab, setActiveTab] = useState('plan');
  const [expandedComps, setExpandedComps] = useState({});
  const [expandedCompletedId, setExpandedCompletedId] = useState(null);

  const loadData = useCallback(
    async (signal, silent = false) => {
      if (!silent) setLoading(true);
      else setRefreshing(true);
      setLoadError('');
      try {
        const res = await api.get('/roadmap/my', signal ? { signal } : {});
        if (signal?.aborted) return;
        setData(res);
        document.title = 'Карта развития';
      } catch (err) {
        if (!signal?.aborted) {
          setLoadError(err?.message || 'Не удалось загрузить карту развития');
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [api],
  );

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal, false);
    return () => controller.abort();
  }, [loadData]);

  const toggleComp = (cid) => {
    setExpandedComps((prev) => ({ ...prev, [cid]: !prev[cid] }));
  };

  const emp = data?.employee;
  const reqs = data?.role_requirements;
  const activePlan = data?.active_plan;
  const completedPlans = data?.completed_plans || [];

  const headerFacts = [
    reqs?.title || emp?.position || null,
    reqs?.department_name || emp?.department || null,
    emp?.manager_name ? `Руководитель: ${emp.manager_name}` : null,
  ].filter(Boolean);

  return (
    <div className={`${styles.page} ${styles.workspacePage}`}>
      <header className={styles.workspaceHeader}>
        <div className={styles.workspaceTopRow}>
          <div className={styles.workspaceTitleBlock}>
            <span className={styles.workspaceBadge} aria-hidden="true">
              <RouteIcon size={19} />
            </span>
            <div className={styles.workspaceTitleCopy}>
              <h1 className={styles.workspaceTitle}>Карта развития</h1>
              {headerFacts.length > 0 && (
                <p className={styles.roadmapDetailFacts}>{headerFacts.join(' · ')}</p>
              )}
            </div>
          </div>

          <div className={styles.workspaceActions}>
            <button
              type="button"
              className={styles.secondaryBtn}
              disabled={loading || refreshing}
              onClick={() => loadData(null, true)}
            >
              <RefreshIcon size={15} />
              <span>Обновить</span>
            </button>
          </div>
        </div>

        <div className={styles.workspaceTabsRow}>
          <nav className={styles.workspaceTabs} aria-label="Разделы карты развития">
            <button
              type="button"
              className={`${styles.workspaceTab} ${styles.workspaceTabBtn} ${
                activeTab === 'plan' ? styles.workspaceTabActive : ''
              }`}
              aria-current={activeTab === 'plan' ? 'page' : undefined}
              onClick={() => setActiveTab('plan')}
            >
              <span>Мой маршрут</span>
              {activePlan && (
                <span className={styles.workspaceTabCount}>
                  {activePlan.completed_items}/{activePlan.total_items}
                </span>
              )}
            </button>
            <button
              type="button"
              className={`${styles.workspaceTab} ${styles.workspaceTabBtn} ${
                activeTab === 'requirements' ? styles.workspaceTabActive : ''
              }`}
              aria-current={activeTab === 'requirements' ? 'page' : undefined}
              onClick={() => setActiveTab('requirements')}
            >
              <span>Требования должности</span>
              {reqs?.competencies && (
                <span className={styles.workspaceTabCount}>{reqs.competencies.length}</span>
              )}
            </button>
          </nav>
        </div>
      </header>

      <div className={`${styles.workspaceBody} ${styles.roadmapDetailBody}`}>
        {loading ? (
          <div className={styles.skeletonList} aria-busy="true" aria-label="Загрузка карты развития">
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
          </div>
        ) : loadError ? (
          <div className={styles.emptyState} role="alert">
            <p className={styles.emptyText}>{loadError}</p>
            <button type="button" className={styles.secondaryBtn} onClick={() => loadData(null, false)}>
              Повторить
            </button>
          </div>
        ) : activeTab === 'plan' ? (
          <>
            {activePlan ? (
              <>
                <div className={styles.roadmapSummaryStrip}>
                  <div className={styles.roadmapSummaryMain}>
                    <span className={styles.tabular}>
                      Выполнено <strong>{activePlan.completed_items}</strong> из{' '}
                      <strong>{activePlan.total_items}</strong>{' '}
                      {pluralizeRu(activePlan.total_items, 'шага', 'шагов', 'шагов')}
                    </span>
                    <div className={styles.roadmapSummaryBarWrap}>
                      <div className={styles.roadmapSummaryTrack}>
                        <span
                          className={styles.roadmapSummaryFill}
                          style={{
                            width: `${activePlan.progress_percent}%`,
                            background: activePlan.progress_percent === 100 ? 'var(--green)' : 'var(--accent)',
                          }}
                        />
                      </div>
                      <strong className={styles.tabular}>{activePlan.progress_percent}%</strong>
                    </div>
                    <span className={styles.tabular}>
                      Срок до <strong>{formatDateRu(activePlan.target_date)}</strong>
                    </span>
                    {activePlan.initial_readiness_percent != null && (
                      <span className={styles.tabular}>
                        Готовность: {activePlan.initial_readiness_percent}% →{' '}
                        <strong>
                          {activePlan.current_readiness_percent ?? activePlan.initial_readiness_percent}%
                        </strong>
                      </span>
                    )}
                  </div>
                </div>

                <RoadmapTimeline plan={activePlan} mode="employee" />
              </>
            ) : (
              <div className={styles.emptyState}>
                <p className={styles.emptyText}>Активного маршрута развития сейчас нет.</p>
                {reqs && (
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    onClick={() => setActiveTab('requirements')}
                  >
                    Посмотреть требования должности
                  </button>
                )}
              </div>
            )}

            {completedPlans.length > 0 && (
              <section className={styles.roadmapHistorySection} aria-label="Завершённые маршруты">
                <div className={styles.roadmapPhaseBar}>
                  <h2 className={styles.roadmapPhaseTitle}>Завершённые маршруты</h2>
                  <span className={`${styles.roadmapPhaseCount} ${styles.tabular}`}>
                    {completedPlans.length}
                  </span>
                </div>
                <div className={styles.roadmapHistoryList}>
                  {completedPlans.map((cp) => {
                    const isOpen = expandedCompletedId === cp.id;
                    return (
                      <div key={cp.id} className={styles.roadmapHistoryItem}>
                        <button
                          type="button"
                          className={styles.roadmapHistoryTrigger}
                          aria-expanded={isOpen}
                          onClick={() => setExpandedCompletedId(isOpen ? null : cp.id)}
                        >
                          <div className={styles.roadmapHistoryTitleWrap}>
                            <strong>{cp.title}</strong>
                            <span className={styles.tabular}>
                              Завершён {formatDateRu(cp.completed_at || cp.target_date)} ·{' '}
                              {cp.completed_items}/{cp.total_items} шагов
                            </span>
                          </div>
                          <ChevronIcon direction={isOpen ? 'down' : 'right'} size={16} />
                        </button>
                        {isOpen && <RoadmapTimeline plan={cp} mode="employee" />}
                      </div>
                    );
                  })}
                </div>
              </section>
            )}
          </>
        ) : !reqs ? (
          <div className={styles.emptyState}>
            <p className={styles.emptyText}>
              Штатная должность пока не закреплена в кадровом профиле. Обратитесь к HR-специалисту.
            </p>
          </div>
        ) : (
          <div className={styles.roadmapReqContainer}>
            {/* Обязанности */}
            {reqs.responsibilities && (
              <section className={styles.roadmapReqSection} aria-label="Обязанности по должности">
                <div className={styles.roadmapPhaseBar}>
                  <h2 className={styles.roadmapPhaseTitle}>Обязанности по должности</h2>
                  {reqs.readiness_percent != null && (
                    <span className={`${styles.roadmapPhaseCount} ${styles.tabular}`}>
                      Готовность: {reqs.readiness_percent}%
                    </span>
                  )}
                </div>
                <div className={styles.roadmapReqProse}>
                  <p>{reqs.responsibilities}</p>
                  {reqs.extra_requirements && (
                    <p className={styles.roadmapReqExtra}>{reqs.extra_requirements}</p>
                  )}
                </div>
              </section>
            )}

            {/* Формальные требования */}
            {(reqs.formal_checks || []).length > 0 && (
              <section className={styles.roadmapReqSection} aria-label="Формальные требования">
                <div className={styles.roadmapPhaseBar}>
                  <h2 className={styles.roadmapPhaseTitle}>Формальные требования</h2>
                </div>
                <div className={styles.checksList}>
                  {reqs.formal_checks.map((ch) => (
                    <div key={ch.key} className={styles.checkItem}>
                      <div className={styles.checkStaticRow}>
                        <span className={`${styles.checkEdgeBar} ${getFormalEdgeClass(ch.status)}`} />
                        <div className={styles.checkItemTitleWrap}>
                          <span className={styles.checkItemName}>{ch.label}</span>
                          <span className={styles.checkItemMeta}>
                            Требуется: {ch.required} · У вас: {ch.actual}
                          </span>
                        </div>
                        <span className={styles.checkCriterionStatus}>
                          {FORMAL_CHECK_STATUS_LABELS[ch.status] || ch.status}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {/* Компетенции должности */}
            <section className={styles.roadmapReqSection} aria-label="Требуемые компетенции">
              <div className={styles.roadmapPhaseBar}>
                <h2 className={styles.roadmapPhaseTitle}>Компетенции должности</h2>
                <span className={`${styles.roadmapPhaseCount} ${styles.tabular}`}>
                  Подтверждено {reqs.required_competencies_reached} из {reqs.required_competencies_total} обязательных
                </span>
              </div>

              {(reqs.competencies || []).length === 0 ? (
                <div className={styles.emptyState}>
                  <p className={styles.emptyText}>Компетенции для вашей должности пока не заданы.</p>
                </div>
              ) : (
                <div className={styles.checksList}>
                  {reqs.competencies.map((comp) => {
                    const isOpen = Boolean(expandedComps[comp.competency_id]);
                    return (
                      <div key={comp.competency_id} className={styles.checkItem}>
                        <button
                          type="button"
                          className={styles.checkItemTrigger}
                          aria-expanded={isOpen}
                          onClick={() => toggleComp(comp.competency_id)}
                        >
                          <span className={`${styles.checkEdgeBar} ${getCompEdgeClass(comp.status)}`} />
                          <div className={styles.checkItemTitleWrap}>
                            <span className={styles.checkItemName}>
                              {formatCompetencyTitle(comp.name, comp.grade_label)}
                            </span>
                            <span className={styles.checkItemMeta}>
                              {comp.is_required ? 'Обязательная' : 'Желательная'} ·{' '}
                              {COMPETENCY_STATUS_LABELS[comp.status] || comp.status}
                            </span>
                          </div>
                          <div className={styles.checkItemRight}>
                            <strong className={styles.tabular}>{comp.progress_percent}%</strong>
                            <ChevronIcon direction={isOpen ? 'down' : 'right'} size={16} />
                          </div>
                        </button>

                        {isOpen && (
                          <div className={styles.checkItemExpand}>
                            {(comp.criteria || []).length === 0 ? (
                              <p className={styles.checkExpandEmpty}>Условия не указаны.</p>
                            ) : (
                              <div className={styles.checkCriteriaList}>
                                {comp.criteria.map((crit) => {
                                  const Icon = CRITERION_ICONS[crit.criterion_type] || ChecklistIcon;
                                  return (
                                    <div key={crit.id} className={styles.checkCriterionRow}>
                                      <span
                                        className={`${styles.critGlyph} ${
                                          crit.status === 'completed'
                                            ? styles.critGlyphDone
                                            : crit.status === 'in_progress'
                                              ? styles.critGlyphProgress
                                              : styles.critGlyphMissing
                                        }`}
                                      />
                                      <span className={styles.checkCriterionIcon}>
                                        <Icon size={15} />
                                      </span>
                                      <div className={styles.checkCriterionCopy}>
                                        <span className={styles.checkCriterionTitle}>{crit.title}</span>
                                        <span className={styles.checkCriterionMeta}>
                                          {crit.is_mandatory ? 'Обязательно' : `+${crit.points} б.`}
                                          {crit.moodle_progress != null ? ` · Moodle ${Math.round(crit.moodle_progress)}%` : ''}
                                          {crit.document_issue ? ` · ${crit.document_issue}` : ''}
                                        </span>
                                      </div>
                                      <span className={styles.checkCriterionStatus}>
                                        {CRITERION_STATUS_LABELS[crit.status] || crit.status}
                                      </span>
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
