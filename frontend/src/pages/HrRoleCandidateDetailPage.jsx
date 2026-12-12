import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { canEditHrCatalog } from '../utils/roles.js';
import {
  ArrowLeftIcon,
  BookIcon,
  ChecklistIcon,
  ChevronIcon,
  ClockIcon,
  DocumentIcon,
  RouteIcon,
} from '../components/DashboardIcons.jsx';
import CreateRoadmapDrawer from '../components/hr/CreateRoadmapDrawer.jsx';
import ConfirmDialog from '../mcp/components/ConfirmDialog.tsx';
import {
  COMPETENCY_STATUS_LABELS,
  CRITERION_STATUS_LABELS,
  FORMAL_CHECK_STATUS_LABELS,
  formatCompetencyTitle,
  getInitials,
} from '../utils/hrCompetencies.js';
import styles from '../styles/HrWorkspace.module.css';

const CRITERION_ICONS = {
  moodle_course: BookIcon,
  project_task: ChecklistIcon,
  experience: ClockIcon,
  document: DocumentIcon,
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

function getCompBarClass(status) {
  if (status === 'reached') return styles.checkEdgeGreen;
  if (status === 'in_progress') return styles.checkEdgeAmber;
  return styles.checkEdgeRed;
}

function getFormalBarClass(status) {
  if (status === 'matched') return styles.checkEdgeGreen;
  if (status === 'missing_data') return styles.checkEdgeAmber;
  return styles.checkEdgeRed;
}

function TimelineDonut({ segments, centerText, ariaLabel }) {
  const size = 48;
  const cx = 24;
  const cy = 24;
  const r = 18.5;
  const strokeWidth = 5.5;
  const circ = 2 * Math.PI * r;
  const activeSegments = segments.filter((seg) => seg.count > 0);
  const total = activeSegments.reduce((sum, seg) => sum + seg.count, 0);

  let offset = 0;
  return (
    <div className={styles.timelineDonutWrap} role="img" aria-label={ariaLabel} title={ariaLabel}>
      <svg width={size} height={size} viewBox="0 0 48 48" fill="none" aria-hidden="true">
        <circle cx={cx} cy={cy} r={r} stroke="var(--surface-3)" strokeWidth={strokeWidth} />
        {total > 0 && activeSegments.map((seg, idx) => {
          const len = (seg.count / total) * circ;
          const dashOffset = -offset;
          offset += len;
          return (
            <circle
              key={idx}
              cx={cx}
              cy={cy}
              r={r}
              stroke={seg.color}
              strokeWidth={strokeWidth}
              strokeDasharray={`${len} ${Math.max(0, circ - len)}`}
              strokeDashoffset={dashOffset}
              transform={`rotate(-90 ${cx} ${cy})`}
            />
          );
        })}
      </svg>
      <span className={styles.timelineDonutLabel}>{centerText}</span>
    </div>
  );
}

function CriterionStatusDot({ status }) {
  if (status === 'completed') {
    return <span className={`${styles.critGlyph} ${styles.critGlyphDone}`} title="Выполнено" />;
  }
  if (status === 'in_progress') {
    return <span className={`${styles.critGlyph} ${styles.critGlyphProgress}`} title="В процессе" />;
  }
  return <span className={`${styles.critGlyph} ${styles.critGlyphMissing}`} title="Не начато" />;
}

function criterionSourceText(crit) {
  if (crit.effective_source === 'moodle') {
    return `Moodle · ${Math.round(crit.moodle_progress ?? (crit.status === 'completed' ? 100 : 0))}%`;
  }
  if (crit.document_issue) return crit.document_issue;
  if (crit.effective_source === 'document' && crit.status === 'completed') return 'Документ · проверен';
  if (crit.status === 'completed') return 'Подтверждено HR';
  if (crit.status === 'in_progress') return 'В процессе';
  return 'Не выполнено';
}

export default function HrRoleCandidateDetailPage() {
  const { roleId, userId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const api = useApi();
  const { user } = useAuth();

  const canEdit = canEditHrCatalog(user?.role);
  const focusedCompId = searchParams.get('competency')
    ? Number(searchParams.get('competency'))
    : null;

  const [role, setRole] = useState(null);
  const [row, setRow] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [expandedComps, setExpandedComps] = useState({});
  const [unassignConfirmOpen, setUnassignConfirmOpen] = useState(false);
  const [roadmapDrawerOpen, setRoadmapDrawerOpen] = useState(false);

  const focusedCompRef = useRef(null);
  const didScrollFocusRef = useRef(false);

  const comparePath = `/hr/staffing/${roleId}/compare`;
  const detailPath = `/hr/staffing/${roleId}/compare/${userId}`;

  const fetchDetail = useCallback(async (signal) => {
    setLoading(true);
    setLoadError('');
    try {
      const result = await api.get(
        `/hr/staffing-roles/${roleId}/gap-matrix?user_ids=${encodeURIComponent(userId)}`,
        signal ? { signal } : {},
      );
      if (signal?.aborted) return null;
      const foundRow = (result.rows || []).find((item) => String(item.user_id) === String(userId));
      if (!foundRow) {
        setRole(result.role || null);
        setRow(null);
        setLoadError('Сотрудник не найден в сравнении по этой должности.');
        return null;
      }
      setRole(result.role);
      setRow(foundRow);
      document.title = `${foundRow.name} · ${result.role.title} | Кадры и роли`;

      setExpandedComps((prev) => {
        const next = { ...prev };
        (foundRow.competencies || []).forEach((comp) => {
          if (focusedCompId) {
            next[comp.competency_id] = comp.competency_id === focusedCompId;
          } else if (next[comp.competency_id] === undefined) {
            next[comp.competency_id] = false;
          }
        });
        return next;
      });
      return foundRow;
    } catch (error) {
      if (!signal?.aborted) {
        setLoadError(error?.message || 'Не удалось загрузить детализацию по должности');
      }
      return null;
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [api, roleId, userId, focusedCompId]);

  useEffect(() => {
    const controller = new AbortController();
    fetchDetail(controller.signal);
    return () => controller.abort();
  }, [fetchDetail]);

  useEffect(() => {
    if (!focusedCompId || loading || didScrollFocusRef.current) return;
    if (focusedCompRef.current) {
      didScrollFocusRef.current = true;
      focusedCompRef.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  }, [focusedCompId, loading]);

  const competencyStats = useMemo(() => {
    const comps = row?.competencies || [];
    const reached = comps.filter((c) => c.status === 'reached').length;
    const inProgress = comps.filter((c) => c.status === 'in_progress').length;
    const missing = comps.filter((c) => c.status === 'missing').length;
    const requiredPending = comps.filter((c) => c.is_required && c.status !== 'reached').length;
    const allOpen = comps.length > 0 && comps.every((c) => Boolean(expandedComps[c.competency_id]));
    return { comps, reached, inProgress, missing, requiredPending, allOpen };
  }, [row, expandedComps]);

  const formalStats = useMemo(() => {
    const checks = row?.formal?.checks || [];
    const total = checks.length;
    const matched = checks.filter((c) => c.status === 'matched').length;
    const mismatch = checks.filter((c) => c.status === 'mismatch').length;
    const missing = checks.filter((c) => c.status === 'missing_data').length;
    return { checks, total, matched, mismatch, missing };
  }, [row]);

  const gapsByCompetency = useMemo(() => {
    const map = new Map();
    for (const gap of [...(row?.gaps || []), ...(row?.optional_gaps || [])]) {
      if (!map.has(gap.competency_id)) map.set(gap.competency_id, []);
      map.get(gap.competency_id).push(gap);
    }
    return map;
  }, [row]);

  const toggleComp = (compId) => {
    setExpandedComps((prev) => ({ ...prev, [compId]: !prev[compId] }));
  };

  const toggleAllComps = () => {
    const nextState = !competencyStats.allOpen;
    const map = {};
    competencyStats.comps.forEach((c) => {
      map[c.competency_id] = nextState;
    });
    setExpandedComps(map);
  };

  const handleAssign = async () => {
    if (!canEdit || !role || !row) return;
    setBusy(true);
    try {
      await api.put(`/hr/employees/${row.user_id}/profile`, { staffing_role_id: role.id });
      toast.success(`Назначение сохранено. ${row.name} — ${role.title}`);
      await fetchDetail();
    } catch (error) {
      toast.error(error?.message || 'Не удалось назначить сотрудника');
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmUnassign = async () => {
    if (!canEdit || !role || !row) return;
    setUnassignConfirmOpen(false);
    setBusy(true);
    try {
      await api.put(`/hr/employees/${row.user_id}/profile`, { staffing_role_id: null });
      toast.success(`${row.name} снят с должности «${role.title}»`);
      const refreshed = await fetchDetail();
      if (!refreshed) {
        navigate(comparePath);
      }
    } catch (error) {
      toast.error(error?.message || 'Не удалось снять сотрудника с должности');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className={`${styles.page} ${styles.workspacePage}`}>
        <header className={`${styles.workspaceHeader} ${styles.detailCompactHeader}`}>
          <div className={styles.workspaceTopRow}>
            <div className={styles.workspaceTitleBlock}>
              <Link to={comparePath} className={styles.profileBackBtn} aria-label="Назад к сравнению">
                <ArrowLeftIcon size={16} />
              </Link>
              <div className={styles.workspaceTitleCopy}>
                <h1 className={styles.workspaceTitle}>Детализация по должности</h1>
                <p className={styles.workspaceMeta}>Загрузка данных…</p>
              </div>
            </div>
          </div>
        </header>
        <div className={styles.workspaceBody}>
          <div className={styles.skeletonList} aria-busy="true">
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
          </div>
        </div>
      </div>
    );
  }

  if (loadError || !row || !role) {
    return (
      <div className={`${styles.page} ${styles.workspacePage}`}>
        <header className={`${styles.workspaceHeader} ${styles.detailCompactHeader}`}>
          <div className={styles.workspaceTopRow}>
            <div className={styles.workspaceTitleBlock}>
              <Link to={comparePath} className={styles.profileBackBtn} aria-label="Назад к сравнению">
                <ArrowLeftIcon size={16} />
              </Link>
              <div className={styles.workspaceTitleCopy}>
                <h1 className={styles.workspaceTitle}>Детализация по должности</h1>
                <p className={styles.workspaceMeta}>{role?.title || 'Сравнение'}</p>
              </div>
            </div>
          </div>
        </header>
        <div className={styles.workspaceBody}>
          <div className={styles.emptyState}>
            <p className={styles.emptyText}>{loadError || 'Данные по сотруднику недоступны.'}</p>
            <Link to={comparePath} className={styles.secondaryBtn}>
              Вернуться к сравнению
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const headerMeta = [
    row.is_assigned_to_role ? 'На должности' : 'Кандидат',
    row.department || null,
    row.email || null,
  ].filter(Boolean);

  const readinessPct = row.readiness_percent;

  const compBreakdown = [
    competencyStats.reached > 0 ? `Подтверждено: ${competencyStats.reached}` : null,
    competencyStats.inProgress > 0 ? `В процессе: ${competencyStats.inProgress}` : null,
    competencyStats.missing > 0 ? `Пробелов: ${competencyStats.missing}` : null,
  ].filter(Boolean);

  const compHeading =
    competencyStats.comps.length === 0
      ? 'Компетенции должности не заданы'
      : competencyStats.requiredPending === 0 && competencyStats.missing === 0 && competencyStats.inProgress === 0
        ? 'Все компетенции должности подтверждены'
        : competencyStats.requiredPending === 0
          ? 'Все обязательные компетенции подтверждены'
          : 'Не все обязательные компетенции подтверждены';

  const compHeadingTone =
    competencyStats.comps.length === 0
      ? ''
      : competencyStats.requiredPending === 0
        ? styles.checksHeadingGreen
        : competencyStats.missing > 0
          ? styles.checksHeadingRed
          : styles.checksHeadingAmber;

  const formalBreakdown = [
    formalStats.matched > 0 ? `Соответствует: ${formalStats.matched}` : null,
    formalStats.mismatch > 0 ? `Расхождений: ${formalStats.mismatch}` : null,
    formalStats.missing > 0 ? `Нет данных: ${formalStats.missing}` : null,
  ].filter(Boolean);

  const formalHeading =
    formalStats.total === 0
      ? 'Формальные требования не заданы'
      : formalStats.mismatch > 0
        ? 'Есть расхождения по формальным требованиям'
        : formalStats.missing > 0
          ? 'Недостаточно данных по формальным требованиям'
          : 'Формальные требования выполнены';

  const formalHeadingTone =
    formalStats.total === 0
      ? ''
      : formalStats.mismatch > 0
        ? styles.checksHeadingRed
        : formalStats.missing > 0
          ? styles.checksHeadingAmber
          : styles.checksHeadingGreen;

  const profileLinkState = {
    backTo: detailPath,
    backLabel: `${row.name} · ${role.title}`,
  };

  return (
    <div className={`${styles.page} ${styles.workspacePage}`}>
      <header className={`${styles.workspaceHeader} ${styles.detailCompactHeader}`}>
        <div className={styles.workspaceTopRow}>
          <div className={styles.workspaceTitleBlock}>
            <Link
              to={comparePath}
              className={styles.profileBackBtn}
              title={`Назад: ${role.title} · Сравнение`}
              aria-label={`Назад: ${role.title} · Сравнение`}
            >
              <ArrowLeftIcon size={16} />
            </Link>

            <span
              className={styles.profileHeaderAvatar}
              style={{ background: avatarColorFor(row.user_id || row.name) }}
              aria-hidden="true"
            >
              {employeeInitials(row)}
            </span>

            <div className={styles.workspaceTitleCopy}>
              <h1 className={styles.workspaceTitle}>{row.name}</h1>
              {headerMeta.length > 0 && (
                <p className={styles.workspaceMeta}>{headerMeta.join(' · ')}</p>
              )}
            </div>
          </div>

          <div className={styles.workspaceActions}>
            <Link
              to={`/hr/employees/${row.user_id}`}
              state={profileLinkState}
              className={styles.secondaryBtn}
            >
              Профиль сотрудника
            </Link>

            {row.roadmap ? (
              <Link
                to={`/hr/roadmaps/${row.roadmap.id}`}
                className={styles.secondaryBtn}
              >
                <RouteIcon size={15} />
                <span>Открыть маршрут</span>
              </Link>
            ) : canEdit && ((row.gaps?.length || 0) > 0 || (row.optional_gaps?.length || 0) > 0) ? (
              <button
                type="button"
                className={row.is_assigned_to_role ? styles.primaryBtn : styles.secondaryBtn}
                disabled={busy}
                onClick={() => setRoadmapDrawerOpen(true)}
              >
                <RouteIcon size={15} />
                <span>Сформировать маршрут</span>
              </button>
            ) : null}

            {canEdit && !row.is_assigned_to_role && (
              <button
                type="button"
                className={styles.primaryBtn}
                disabled={busy}
                onClick={handleAssign}
              >
                Назначить на должность
              </button>
            )}

            {canEdit && row.is_assigned_to_role && (
              <button
                type="button"
                className={`${styles.secondaryBtn} ${styles.unassignBtn}`}
                disabled={busy}
                onClick={() => setUnassignConfirmOpen(true)}
              >
                Убрать с должности
              </button>
            )}
          </div>
        </div>
      </header>

      <div className={styles.workspaceBody}>
        <div className={styles.candidateScrollArea}>
          <main className={styles.candidateSingleMain}>
          <div className={styles.candidateRoleHero}>
            {role.department_name && (
              <span className={styles.candidateRoleCrumb}>{role.department_name}</span>
            )}
            <h2 className={styles.candidateRoleTitle}>{role.title}</h2>
            {role.responsibilities && (
              <p className={styles.candidateRoleDesc}>{role.responsibilities}</p>
            )}
          </div>

          <div className={styles.candidateTimeline}>
            {/* BLOCK 1: КОМПЕТЕНЦИИ ДОЛЖНОСТИ */}
            <div className={styles.timelineBlock}>
              <div className={styles.timelineNode}>
                <TimelineDonut
                  segments={[
                    { count: competencyStats.reached, color: 'var(--green)' },
                    { count: competencyStats.inProgress, color: 'var(--dot-amber)' },
                    { count: competencyStats.missing, color: 'var(--red)' },
                  ]}
                  centerText={readinessPct != null ? `${readinessPct}%` : '—'}
                  ariaLabel={`Готовность по компетенциям: ${readinessPct != null ? `${readinessPct}%` : 'не задано'}`}
                />
              </div>

              <section className={styles.checksBox} aria-label="Компетенции должности">
                <div className={styles.checksBoxHeader}>
                  <div>
                    <div className={`${styles.checksHeading} ${compHeadingTone}`}>
                      {compHeading}
                    </div>
                    {compBreakdown.length > 0 && (
                      <div className={styles.checksSubline}>{compBreakdown.join(' · ')}</div>
                    )}
                  </div>

                  {competencyStats.comps.length > 0 && (
                    <button
                      type="button"
                      className={styles.checksToggleAllBtn}
                      onClick={toggleAllComps}
                    >
                      {competencyStats.allOpen ? 'Свернуть все' : 'Развернуть все'}
                    </button>
                  )}
                </div>

                {competencyStats.comps.length === 0 ? (
                  <div className={styles.checksEmpty}>
                    <span>К должности ещё не привязаны карточки компетенций.</span>
                    <Link to="/hr/staffing" className={styles.checksDetailsLink}>
                      Штатное расписание
                    </Link>
                  </div>
                ) : (
                  <div className={styles.checksList}>
                    {competencyStats.comps.map((comp) => {
                      const isOpen = Boolean(expandedComps[comp.competency_id]);
                      const isFocused = focusedCompId === comp.competency_id;
                      const statusLabel = COMPETENCY_STATUS_LABELS[comp.status] || comp.status;
                      const compGaps = gapsByCompetency.get(comp.competency_id) || [];
                      const thresholdGaps = compGaps.filter((g) => g.criterion_id == null);

                      const progressMeta =
                        comp.rule_mode === 'all_required'
                          ? `${comp.progress_percent}% · условия ${comp.mandatory_done}/${comp.mandatory_total}`
                          : `${comp.progress_percent}% · обяз. ${comp.mandatory_done}/${comp.mandatory_total} · баллы ${comp.optional_points_earned}/${comp.min_optional_points || comp.optional_points_max}`;

                      return (
                        <div
                          key={comp.competency_id}
                          ref={isFocused ? focusedCompRef : null}
                          className={`${styles.checkItem} ${isFocused ? styles.checkItemFocused : ''}`}
                        >
                          <button
                            type="button"
                            className={styles.checkItemTrigger}
                            onClick={() => toggleComp(comp.competency_id)}
                            aria-expanded={isOpen}
                          >
                            <span
                              className={`${styles.checkEdgeBar} ${getCompBarClass(comp.status)}`}
                              title={statusLabel}
                              aria-label={statusLabel}
                            />
                            <span className={`${styles.compChevron} ${isOpen ? styles.compChevronOpen : ''}`}>
                              <ChevronIcon size={15} />
                            </span>
                            <span className={styles.checkItemTitleWrap}>
                              <span className={styles.checkItemName}>
                                {formatCompetencyTitle(comp.name, comp.grade_label)}
                                {comp.is_required && (
                                  <span
                                    className={styles.requiredStar}
                                    title="Обязательная компетенция"
                                    aria-label="Обязательная"
                                  >
                                    *
                                  </span>
                                )}
                              </span>
                            </span>

                            <span className={styles.checkItemRight}>
                              {comp.strength_bonus_points > 0 && (
                                <span className={styles.checkBonusText}>
                                  +{comp.strength_bonus_points} б.
                                </span>
                              )}
                              <span className={styles.checkItemMeta}>{progressMeta}</span>
                            </span>
                          </button>

                          {isOpen && (
                            <div className={styles.checkItemExpand}>
                              {!comp.criteria?.length ? (
                                <p className={styles.checkExpandEmpty}>Условия не заданы.</p>
                              ) : (
                                <div className={styles.checkCriteriaList}>
                                  {comp.criteria.map((crit) => {
                                    const TypeIcon = CRITERION_ICONS[crit.criterion_type] || ChecklistIcon;
                                    const isMandatory = comp.rule_mode === 'all_required' || crit.is_mandatory;
                                    const subMeta = [
                                      isMandatory ? 'Обязательно' : `+${crit.points} б.`,
                                      crit.required_months ? `от ${crit.required_months} мес.` : null,
                                      crit.document_type_label || null,
                                      criterionSourceText(crit),
                                    ].filter(Boolean);

                                    return (
                                      <div key={crit.id} className={styles.checkCriterionRow}>
                                        <CriterionStatusDot status={crit.status} />
                                        <span className={styles.checkCriterionIcon}>
                                          <TypeIcon size={14} />
                                        </span>
                                        <div className={styles.checkCriterionCopy}>
                                          <span className={styles.checkCriterionTitle}>{crit.title}</span>
                                          <span className={styles.checkCriterionMeta}>
                                            {subMeta.join(' · ')}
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

                              {thresholdGaps.map((gap, idx) => (
                                <div key={idx} className={styles.checkThresholdNote}>
                                  <strong>{gap.reason}</strong>
                                  {gap.available_options?.length > 0 && (
                                    <div className={styles.checkThresholdOptions}>
                                      {gap.available_options.map((opt) => (
                                        <span key={opt.criterion_id}>
                                          {opt.title} (+{opt.points} б.
                                          {opt.moodle_progress != null ? `, Moodle ${opt.moodle_progress}%` : ''})
                                        </span>
                                      ))}
                                    </div>
                                  )}
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
            </div>

            {/* BLOCK 2: ФОРМАЛЬНЫЕ ТРЕБОВАНИЯ */}
            <div className={styles.timelineBlock}>
              <div className={styles.timelineNode}>
                <TimelineDonut
                  segments={[
                    { count: formalStats.matched, color: 'var(--green)' },
                    { count: formalStats.missing, color: 'var(--dot-amber)' },
                    { count: formalStats.mismatch, color: 'var(--red)' },
                  ]}
                  centerText={formalStats.total > 0 ? `${formalStats.matched}/${formalStats.total}` : '—'}
                  ariaLabel={`Формальные требования: ${formalStats.matched} из ${formalStats.total}`}
                />
              </div>

              <section className={styles.checksBox} aria-label="Формальные требования">
                <div className={styles.checksBoxHeader}>
                  <div>
                    <div className={`${styles.checksHeading} ${formalHeadingTone}`}>
                      {formalHeading}
                    </div>
                    {formalBreakdown.length > 0 && (
                      <div className={styles.checksSubline}>{formalBreakdown.join(' · ')}</div>
                    )}
                  </div>
                </div>

                {formalStats.total === 0 ? (
                  <div className={styles.checksEmpty}>
                    <span>Для должности не указаны требования по стажу, возрасту, образованию или полу.</span>
                  </div>
                ) : (
                  <div className={styles.checksList}>
                    {formalStats.checks.map((item) => {
                      const statusLabel = FORMAL_CHECK_STATUS_LABELS[item.status] || item.status;
                      return (
                        <div key={item.key} className={styles.checkItem}>
                          <div className={styles.checkStaticRow}>
                            <span
                              className={`${styles.checkEdgeBar} ${getFormalBarClass(item.status)}`}
                              title={statusLabel}
                              aria-label={statusLabel}
                            />
                            <span className={styles.checkItemTitleWrap}>
                              <span className={styles.checkItemName}>
                                {item.label}: {item.actual}
                              </span>
                            </span>
                            <span className={styles.checkItemRight}>
                              <span className={styles.checkItemMeta}>
                                Требуется: {item.required}
                              </span>
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
            </div>
          </div>
          </main>
        </div>
      </div>

      <ConfirmDialog
        open={unassignConfirmOpen}
        title="Убрать сотрудника с должности?"
        message={`${row.name} будет снят с должности «${role.title}». История подтверждённых компетенций и документов сохранится.`}
        confirmLabel="Убрать с должности"
        cancelLabel="Отмена"
        danger
        onConfirm={handleConfirmUnassign}
        onCancel={() => setUnassignConfirmOpen(false)}
      />

      <CreateRoadmapDrawer
        open={roadmapDrawerOpen}
        onClose={() => setRoadmapDrawerOpen(false)}
        employees={[{ id: row.user_id, name: row.name, department: row.department }]}
        staffingRoles={[role]}
        defaultUserId={row.user_id}
        defaultRoleId={role.id}
        lockEmployee
        lockRole
        onCreated={() => fetchDetail()}
      />
    </div>
  );
}
