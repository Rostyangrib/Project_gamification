import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../../api/client.js';
import {
  CheckIcon,
  CloseIcon,
  PlusIcon,
  RouteIcon,
} from '../DashboardIcons.jsx';
import {
  COMPETENCY_STATUS_LABELS,
  FORMAL_CHECK_STATUS_LABELS,
  formatCompetencyTitle,
  getInitials,
  pluralizeRu,
} from '../../utils/hrCompetencies.js';
import styles from '../../styles/HrWorkspace.module.css';

const TEST_TYPE_LABELS = {
  psychological: 'Психологический',
  professional: 'Профессиональный',
};

const TEST_STATUS_LABELS = {
  not_assigned: 'Не назначен',
  assigned: 'Назначен',
  in_progress: 'В процессе',
  completed: 'Завершён',
  overdue: 'Просрочен',
};

function testStatusTone(testRow) {
  if (testRow.passed) return 'green';
  if (testRow.failed || testRow.is_overdue) return 'red';
  if (testRow.status === 'assigned' || testRow.status === 'in_progress') return 'amber';
  return 'neutral';
}

function testStatusText(testRow) {
  if (testRow.passed) {
    return testRow.score != null ? `Пройден · ${testRow.score}%` : 'Пройден';
  }
  if (testRow.failed) {
    return `Ниже порога · ${testRow.score}%`;
  }
  if (testRow.is_overdue) return 'Просрочен';
  return TEST_STATUS_LABELS[testRow.status] || testRow.status;
}

function compStatusTone(status) {
  if (status === 'reached') return 'green';
  if (status === 'in_progress') return 'amber';
  return 'red';
}

function formalStatusTone(status) {
  if (status === 'matched') return 'green';
  if (status === 'mismatch') return 'red';
  return 'amber';
}

export default function HeadToHeadComparison({
  targetRoleId,
  roles = [],
  allCandidates = [],
  initialUserIds = [],
  canEdit = false,
  onTargetRoleChange,
  onAssign = null,
  onCreateRoadmap = null,
  onDataMutated = null,
}) {
  const api = useApi();

  const [pickedIds, setPickedIds] = useState(() => {
    const valid = initialUserIds.filter((id) => allCandidates.some((c) => c.user_id === id));
    if (valid.length >= 2) return valid.slice(0, 4);
    const defaults = [...valid];
    for (const row of allCandidates) {
      if (defaults.length >= 2) break;
      if (!defaults.includes(row.user_id)) defaults.push(row.user_id);
    }
    return defaults;
  });

  const [comparison, setComparison] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [catalogTests, setCatalogTests] = useState([]);
  const [quickAssignTestId, setQuickAssignTestId] = useState('');
  const [busyKey, setBusyKey] = useState('');
  const [scoreEditor, setScoreEditor] = useState(null); // { assignmentId, userName, testTitle, score, status }

  useEffect(() => {
    api.get('/hr/tests').then((list) => {
      if (Array.isArray(list)) setCatalogTests(list);
    }).catch(() => {});
  }, [api]);

  useEffect(() => {
    setPickedIds((prev) => {
      const validIds = new Set(allCandidates.map((c) => c.user_id));
      const kept = prev.filter((id) => validIds.has(id));
      if (kept.length >= 2) return kept;
      const filled = [...kept];
      for (const row of allCandidates) {
        if (filled.length >= 2) break;
        if (!filled.includes(row.user_id)) filled.push(row.user_id);
      }
      return filled;
    });
  }, [allCandidates]);

  const loadComparison = useCallback(async (signal) => {
    const validIds = pickedIds.filter(Boolean);
    if (!targetRoleId || validIds.length === 0) {
      setComparison(null);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const result = await api.get(
        `/hr/employees/compare?target_role_id=${encodeURIComponent(targetRoleId)}&user_ids=${encodeURIComponent(validIds.join(','))}`,
        signal ? { signal } : {},
      );
      if (!signal?.aborted) setComparison(result);
    } catch (err) {
      if (!signal?.aborted) setError(err?.message || 'Не удалось загрузить сравнение сотрудников');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [api, targetRoleId, pickedIds]);

  useEffect(() => {
    const controller = new AbortController();
    loadComparison(controller.signal);
    return () => controller.abort();
  }, [loadComparison]);

  const handleCandidateSlotChange = (index, rawValue) => {
    const uid = Number(rawValue);
    if (!uid) return;
    setPickedIds((prev) => {
      const next = [...prev];
      const existingIdx = next.indexOf(uid);
      if (existingIdx !== -1 && existingIdx !== index) {
        next[existingIdx] = prev[index];
      }
      next[index] = uid;
      return next;
    });
  };

  const handleAddCandidateSlot = () => {
    if (pickedIds.length >= 4) return;
    const nextCandidate = allCandidates.find((c) => !pickedIds.includes(c.user_id));
    if (!nextCandidate) return;
    setPickedIds((prev) => [...prev, nextCandidate.user_id]);
  };

  const handleRemoveCandidateSlot = (index) => {
    if (pickedIds.length <= 2) return;
    setPickedIds((prev) => prev.filter((_, idx) => idx !== index));
  };

  const handleAssignTestToUser = async (testId, userId, testTitle, userName) => {
    const key = `assign-${testId}-${userId}`;
    setBusyKey(key);
    try {
      const res = await api.post(`/hr/tests/${testId}/assign`, {
        user_ids: [userId],
        enrol_moodle: true,
      });
      toast.success(`Тест «${testTitle}» назначен: ${userName}`);
      if (Array.isArray(res?.moodle_warnings) && res.moodle_warnings.length > 0) {
        toast(res.moodle_warnings[0], { duration: 5000 });
      }
      await loadComparison();
      onDataMutated?.();
    } catch (err) {
      toast.error(err?.message || 'Не удалось назначить тест');
    } finally {
      setBusyKey('');
    }
  };

  const handleAssignCatalogTestToAll = async () => {
    const tid = Number(quickAssignTestId);
    if (!tid || !pickedIds.length) return;
    const test = catalogTests.find((t) => t.id === tid);
    setBusyKey(`assign-all-${tid}`);
    try {
      await api.post(`/hr/tests/${tid}/assign`, {
        user_ids: pickedIds,
        enrol_moodle: true,
      });
      toast.success(`Тест «${test?.title || ''}» назначен выбранным кандидатам`);
      setQuickAssignTestId('');
      await loadComparison();
      onDataMutated?.();
    } catch (err) {
      toast.error(err?.message || 'Не удалось назначить тест');
    } finally {
      setBusyKey('');
    }
  };

  const handleSaveScore = async (e) => {
    e.preventDefault();
    if (!scoreEditor) return;
    const numScore = scoreEditor.score === '' ? null : Number(scoreEditor.score);
    if (numScore !== null && (!Number.isFinite(numScore) || numScore < 0 || numScore > 100)) {
      toast.error('Укажите балл от 0 до 100');
      return;
    }
    setBusyKey(`score-${scoreEditor.assignmentId}`);
    try {
      await api.patch(`/hr/test-assignments/${scoreEditor.assignmentId}`, {
        status: numScore !== null ? 'completed' : scoreEditor.status,
        score: numScore,
      });
      toast.success('Результат теста сохранён');
      setScoreEditor(null);
      await loadComparison();
      onDataMutated?.();
    } catch (err) {
      toast.error(err?.message || 'Не удалось сохранить результат');
    } finally {
      setBusyKey('');
    }
  };

  const candidates = comparison?.candidates || [];
  const targetRole = comparison?.target_role || null;
  const roleTests = targetRole?.tests || [];
  const roleComps = targetRole?.competencies || [];
  const formalChecks = useMemo(
    () => (candidates[0]?.formal?.checks || []).map((c) => ({ key: c.key, label: c.label, required: c.required })),
    [candidates],
  );
  const allOtherTestMeta = useMemo(() => {
    const map = new Map();
    for (const cand of candidates) {
      for (const t of cand.other_tests || []) {
        if (!map.has(t.test_id)) {
          map.set(t.test_id, { test_id: t.test_id, title: t.title, test_type: t.test_type, min_score: t.min_score });
        }
      }
    }
    return [...map.values()];
  }, [candidates]);

  const gridStyle = {
    '--h2h-cols': Math.max(1, candidates.length),
  };

  return (
    <div className={styles.h2hWrap}>
      {/* Панель выбора целевой (желаемой) должности и кандидатов */}
      <section className={styles.h2hToolbar} aria-label="Параметры сравнения 1-на-1">
        <div className={styles.h2hRolePicker}>
          <span className={styles.h2hPickerLabel}>Желаемая (целевая) должность</span>
          <select
            className={`${styles.select} ${styles.h2hRoleSelect}`}
            aria-label="Выбрать желаемую должность"
            value={String(targetRoleId || '')}
            onChange={(e) => onTargetRoleChange?.(e.target.value)}
          >
            {roles.map((r) => (
              <option key={r.id} value={String(r.id)}>
                {[r.title, r.department_name].filter(Boolean).join(' · ')}
              </option>
            ))}
          </select>
        </div>

        <div className={styles.h2hCandidatePickers}>
          {pickedIds.map((uid, idx) => (
            <div key={idx} className={styles.h2hSlot}>
              <label className={styles.h2hSlotField}>
                <span className={styles.h2hPickerLabel}>Кандидат {idx + 1}</span>
                <select
                  className={styles.select}
                  aria-label={`Выбрать кандидата ${idx + 1}`}
                  value={String(uid || '')}
                  onChange={(e) => handleCandidateSlotChange(idx, e.target.value)}
                >
                  {allCandidates.map((emp) => (
                    <option key={emp.user_id} value={String(emp.user_id)}>
                      {emp.name} ({emp.current_role_title || emp.department || 'Сотрудник'})
                    </option>
                  ))}
                </select>
              </label>
              {pickedIds.length > 2 && (
                <button
                  type="button"
                  className={styles.iconBtn}
                  onClick={() => handleRemoveCandidateSlot(idx)}
                  aria-label="Убрать кандидата из сравнения"
                  title="Убрать кандидата"
                >
                  <CloseIcon size={14} />
                </button>
              )}
            </div>
          ))}
          {pickedIds.length < 4 && allCandidates.length > pickedIds.length && (
            <button
              type="button"
              className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
              onClick={handleAddCandidateSlot}
            >
              <PlusIcon size={14} />
              <span>Добавить кандидата</span>
            </button>
          )}
        </div>
      </section>

      {error && (
        <div className={styles.compareNotice} role="alert">
          <span>{error}</span>
          <button type="button" className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`} onClick={() => loadComparison()}>
            Повторить
          </button>
        </div>
      )}

      {loading && !comparison ? (
        <div className={styles.skeletonList} aria-busy="true">
          <div className={styles.skeletonRow} />
          <div className={styles.skeletonRow} />
          <div className={styles.skeletonRow} />
        </div>
      ) : !candidates.length ? (
        <div className={styles.emptyState}>
          <p className={styles.emptyText}>Выберите хотя бы двух сотрудников для сравнения под целевую должность.</p>
        </div>
      ) : (
        <>
          {comparison?.recommendation_reason && (
            <div className={styles.h2hRecommendation} role="status">
              <CheckIcon size={17} />
              <span>{comparison.recommendation_reason}</span>
            </div>
          )}

          {/* Карточки кандидатов */}
          <div className={styles.h2hCardsGrid} style={gridStyle}>
            {candidates.map((cand) => {
              const isWinner = comparison?.recommended_user_id === cand.user_id;
              const fit = cand.overall_fit_percent;
              const fitTone = fit == null ? 'neutral' : fit >= 80 ? 'green' : fit >= 50 ? 'amber' : 'red';
              return (
                <article
                  key={cand.user_id}
                  className={`${styles.h2hCard} ${isWinner ? styles.h2hCardWinner : ''}`}
                >
                  <div className={styles.h2hCardTop}>
                    <div className={styles.h2hCardIdentity}>
                      <span className={styles.h2hAvatar}>
                        {getInitials(cand.first_name, cand.last_name, cand.name)}
                      </span>
                      <div>
                        <div className={styles.h2hNameRow}>
                          <Link to={`/hr/employees/${cand.user_id}`} className={styles.h2hNameLink}>
                            {cand.name}
                          </Link>
                          {isWinner && (
                            <span className={`${styles.badge} ${styles.badgeGreen}`}>Лучше подходит</span>
                          )}
                        </div>
                        <p className={styles.h2hSubline}>
                          Текущая: <strong>{cand.current_role_title}</strong>
                          {cand.department ? ` · ${cand.department}` : ''}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className={styles.h2hFitBlock}>
                    <div className={styles.h2hFitRow}>
                      <span>Соответствие должности «{targetRole?.title}»</span>
                      <strong className={`${styles.h2hFitValue} ${styles.tabular}`}>
                        {fit == null ? '—' : `${fit}%`}
                      </strong>
                    </div>
                    <div className={styles.compThinBar}>
                      <span
                        style={{
                          width: `${fit ?? 0}%`,
                          background: fitTone === 'neutral' ? 'var(--muted)' : `var(--dot-${fitTone})`,
                        }}
                      />
                    </div>
                    <div className={styles.h2hMiniMetrics}>
                      <span>
                        Компетенции: <strong className={styles.tabular}>{cand.competency_readiness_percent ?? '—'}%</strong>
                      </span>
                      <span>
                        Тесты роли:{' '}
                        <strong className={styles.tabular}>
                          {cand.tests_total_count > 0 ? `${cand.tests_passed_count}/${cand.tests_total_count}` : 'нет'}
                        </strong>
                      </span>
                      <span>
                        Пробелов: <strong className={styles.tabular}>{cand.gaps_summary?.total_blocking_gaps ?? 0}</strong>
                      </span>
                    </div>
                  </div>

                  <div className={styles.h2hCardActions}>
                    {canEdit && onAssign && !cand.is_already_on_target_role && (
                      <button
                        type="button"
                        className={`${styles.primaryBtn} ${styles.secondaryBtnSm}`}
                        onClick={() => onAssign({ user_id: cand.user_id, name: cand.name })}
                      >
                        Назначить на должность
                      </button>
                    )}
                    {canEdit && onCreateRoadmap && (
                      <button
                        type="button"
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                        onClick={() =>
                          onCreateRoadmap({
                            user_id: cand.user_id,
                            name: cand.name,
                            department: cand.department,
                          })
                        }
                      >
                        <RouteIcon size={14} />
                        <span>Карта развития</span>
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          {/* Блок 1: Психологические и профильные тесты целевой должности */}
          <section className={styles.h2hSection}>
            <div className={styles.h2hSectionHead}>
              <div>
                <h3>Психологические и профильные тесты целевой должности</h3>
                <p>Тесты, привязанные к «{targetRole?.title}», и результаты кандидатов</p>
              </div>
              {catalogTests.length > 0 && (
                <div className={styles.h2hQuickAssign}>
                  <select
                    className={`${styles.select} ${styles.workspaceFilterSelect}`}
                    aria-label="Назначить тест кандидатам"
                    value={quickAssignTestId}
                    onChange={(e) => setQuickAssignTestId(e.target.value)}
                  >
                    <option value="">Назначить тест кандидатам…</option>
                    {catalogTests.map((t) => (
                      <option key={t.id} value={String(t.id)}>
                        {t.title} ({TEST_TYPE_LABELS[t.test_type] || t.test_type})
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                    disabled={!quickAssignTestId || busyKey.startsWith('assign-all-')}
                    onClick={handleAssignCatalogTestToAll}
                  >
                    Назначить всем
                  </button>
                </div>
              )}
            </div>

            {roleTests.length === 0 ? (
              <p className={styles.inspectorEmptyText}>
                К должности «{targetRole?.title}» ещё не привязаны тесты. Привяжите нужные психологические или
                профильные тесты в{' '}
                <Link to="/hr/staffing" className={styles.roadmapDetailEmpLink}>
                  Штатном расписании
                </Link>
                .
              </p>
            ) : (
              <div className={styles.h2hTableWrap}>
                <table className={styles.h2hTable}>
                  <thead>
                    <tr>
                      <th>Тест и требования</th>
                      {candidates.map((cand) => (
                        <th key={cand.user_id}>{cand.name}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {roleTests.map((rt) => (
                      <tr key={rt.test_id}>
                        <td>
                          <div className={styles.h2hCriterionCell}>
                            <strong>{rt.title}</strong>
                            <div className={styles.h2hTagLine}>
                              <span className={styles.tag}>
                                {TEST_TYPE_LABELS[rt.test_type] || rt.test_type}
                              </span>
                              <span className={styles.fieldHint}>
                                Порог ≥ {rt.effective_min_score}% · {rt.is_required ? 'Обязательный' : 'Желательный'}
                              </span>
                            </div>
                          </div>
                        </td>
                        {candidates.map((cand) => {
                          const row = (cand.role_tests || []).find((item) => item.test_id === rt.test_id);
                          const tone = row ? testStatusTone(row) : 'neutral';
                          const assignKey = `assign-${rt.test_id}-${cand.user_id}`;
                          return (
                            <td key={cand.user_id}>
                              <div className={styles.h2hTestCell}>
                                <span className={`${styles.h2hPill} ${styles[`h2hPill_${tone}`]}`}>
                                  {row ? testStatusText(row) : 'Не назначен'}
                                </span>
                                <div className={styles.h2hTestCellActions}>
                                  {(!row || row.status === 'not_assigned') ? (
                                    <button
                                      type="button"
                                      className={styles.h2hLinkBtn}
                                      disabled={busyKey === assignKey}
                                      onClick={() => handleAssignTestToUser(rt.test_id, cand.user_id, rt.title, cand.name)}
                                    >
                                      {busyKey === assignKey ? 'Назначаем…' : 'Назначить тест'}
                                    </button>
                                  ) : row.assignment_id ? (
                                    <button
                                      type="button"
                                      className={styles.h2hLinkBtn}
                                      onClick={() =>
                                        setScoreEditor({
                                          assignmentId: row.assignment_id,
                                          userName: cand.name,
                                          testTitle: rt.title,
                                          score: row.score ?? '',
                                          status: row.status === 'overdue' ? 'assigned' : row.status,
                                        })
                                      }
                                    >
                                      {row.score != null ? 'Изменить балл' : 'Внести результат'}
                                    </button>
                                  ) : null}
                                </div>
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {allOtherTestMeta.length > 0 && (
              <div className={styles.h2hOtherTests}>
                <h4>Дополнительные тесты кандидатов (вне требований роли)</h4>
                <div className={styles.h2hTableWrap}>
                  <table className={styles.h2hTable}>
                    <thead>
                      <tr>
                        <th>Тест</th>
                        {candidates.map((cand) => (
                          <th key={cand.user_id}>{cand.name}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {allOtherTestMeta.map((meta) => (
                        <tr key={meta.test_id}>
                          <td>
                            <div className={styles.h2hCriterionCell}>
                              <strong>{meta.title}</strong>
                              <span className={styles.tag}>
                                {TEST_TYPE_LABELS[meta.test_type] || meta.test_type}
                              </span>
                            </div>
                          </td>
                          {candidates.map((cand) => {
                            const row = (cand.other_tests || []).find((t) => t.test_id === meta.test_id);
                            const tone = row ? testStatusTone(row) : 'neutral';
                            return (
                              <td key={cand.user_id}>
                                <span className={`${styles.h2hPill} ${styles[`h2hPill_${tone}`]}`}>
                                  {row ? testStatusText(row) : 'Не назначен'}
                                </span>
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </section>

          {/* Блок 2: Компетенции целевой должности */}
          <section className={styles.h2hSection}>
            <div className={styles.h2hSectionHead}>
              <div>
                <h3>Компетенции целевой должности</h3>
                <p>Сравнение уровня подтверждения компетенций для «{targetRole?.title}»</p>
              </div>
            </div>
            {roleComps.length === 0 ? (
              <p className={styles.inspectorEmptyText}>К этой должности компетенции ещё не привязаны.</p>
            ) : (
              <div className={styles.h2hTableWrap}>
                <table className={styles.h2hTable}>
                  <thead>
                    <tr>
                      <th>Компетенция</th>
                      {candidates.map((cand) => (
                        <th key={cand.user_id}>{cand.name}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {roleComps.map((rc) => (
                      <tr key={rc.competency_id}>
                        <td>
                          <div className={styles.h2hCriterionCell}>
                            <strong>{formatCompetencyTitle(rc.name, rc.grade_label)}</strong>
                            <span className={styles.fieldHint}>
                              {rc.is_required ? 'Обязательная' : 'Желательная'}
                            </span>
                          </div>
                        </td>
                        {candidates.map((cand) => {
                          const evalComp = (cand.competencies || []).find(
                            (c) => c.competency_id === rc.competency_id,
                          );
                          const tone = evalComp ? compStatusTone(evalComp.status) : 'red';
                          return (
                            <td key={cand.user_id}>
                              <div className={styles.h2hTestCell}>
                                <span className={`${styles.h2hPill} ${styles[`h2hPill_${tone}`]}`}>
                                  {evalComp
                                    ? `${COMPETENCY_STATUS_LABELS[evalComp.status] || evalComp.status} (${evalComp.progress_percent ?? 0}%)`
                                    : 'Пробел'}
                                </span>
                                {evalComp && evalComp.criteria_total > 0 && (
                                  <small className={styles.fieldHint}>
                                    Условий: {evalComp.criteria_completed}/{evalComp.criteria_total}
                                  </small>
                                )}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Блок 3: Формальные требования целевой должности */}
          {formalChecks.length > 0 && (
            <section className={styles.h2hSection}>
              <div className={styles.h2hSectionHead}>
                <div>
                  <h3>Формальные требования</h3>
                  <p>Соответствие стажа, образования и прочих критериев</p>
                </div>
              </div>
              <div className={styles.h2hTableWrap}>
                <table className={styles.h2hTable}>
                  <thead>
                    <tr>
                      <th>Требование</th>
                      {candidates.map((cand) => (
                        <th key={cand.user_id}>{cand.name}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {formalChecks.map((fc) => (
                      <tr key={fc.key}>
                        <td>
                          <div className={styles.h2hCriterionCell}>
                            <strong>{fc.label}</strong>
                            <span className={styles.fieldHint}>Требуется: {fc.required}</span>
                          </div>
                        </td>
                        {candidates.map((cand) => {
                          const ch = (cand.formal?.checks || []).find((item) => item.key === fc.key);
                          const tone = ch ? formalStatusTone(ch.status) : 'amber';
                          return (
                            <td key={cand.user_id}>
                              <div className={styles.h2hTestCell}>
                                <span className={`${styles.h2hPill} ${styles[`h2hPill_${tone}`]}`}>
                                  {ch ? FORMAL_CHECK_STATUS_LABELS[ch.status] || ch.status : 'Нет данных'}
                                </span>
                                {ch?.actual && <small className={styles.fieldHint}>Факт: {ch.actual}</small>}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}

      {/* Модальное окно внесения результата теста */}
      {scoreEditor && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !busyKey) setScoreEditor(null);
          }}
        >
          <div className={styles.roadmapModal} role="dialog" aria-modal="true" aria-labelledby="score-editor-title">
            <h2 id="score-editor-title" className={styles.roadmapModalTitle}>Результат теста</h2>
            <p className={styles.roadmapModalText}>
              {scoreEditor.userName} · «{scoreEditor.testTitle}»
            </p>
            <form onSubmit={handleSaveScore} className={styles.h2hModalForm}>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Статус прохождения</span>
                <select
                  className={styles.select}
                  value={scoreEditor.status}
                  onChange={(e) => setScoreEditor({ ...scoreEditor, status: e.target.value })}
                >
                  <option value="assigned">Назначен</option>
                  <option value="in_progress">В процессе</option>
                  <option value="completed">Завершён</option>
                </select>
              </label>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Результат (баллы от 0 до 100%)</span>
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="0.5"
                  className={styles.input}
                  value={scoreEditor.score}
                  onChange={(e) => setScoreEditor({ ...scoreEditor, score: e.target.value })}
                  placeholder="Например, 85"
                />
              </label>
              <div className={styles.roadmapModalActions}>
                <button
                  type="button"
                  className={styles.secondaryBtn}
                  onClick={() => setScoreEditor(null)}
                  disabled={Boolean(busyKey)}
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  className={styles.primaryBtn}
                  disabled={Boolean(busyKey)}
                >
                  {busyKey ? 'Сохранение…' : 'Сохранить'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
