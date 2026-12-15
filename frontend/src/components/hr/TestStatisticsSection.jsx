import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../../api/client.js';
import { useAuth } from '../../context/AuthContext.jsx';
import { canEditHrCatalog } from '../../utils/roles.js';
import { CloseIcon, PlusIcon, RefreshIcon } from '../DashboardIcons.jsx';
import styles from '../../styles/HrWorkspace.module.css';

const TEST_TYPE_LABELS = {
  psychological: 'Психологический',
  professional: 'Профессиональный',
};

const TEST_STATUS_LABELS = {
  assigned: 'Назначен',
  in_progress: 'В процессе',
  completed: 'Пройден',
  overdue: 'Просрочен',
};

function rowTone(emp) {
  if (emp.passed) return 'green';
  if (emp.failed || emp.is_overdue) return 'red';
  return 'amber';
}

function rowStatusText(emp) {
  if (emp.passed) return 'Пройден';
  if (emp.failed) return 'Ниже порога';
  if (emp.is_overdue) return 'Просрочен';
  return TEST_STATUS_LABELS[emp.status] || emp.status;
}

export default function TestStatisticsSection() {
  const api = useApi();
  const { user } = useAuth();
  const canEditTests = canEditHrCatalog(user?.role);

  const [testType, setTestType] = useState('all');
  const [attentionOnly, setAttentionOnly] = useState(false);
  const [selectedTestId, setSelectedTestId] = useState('');
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [employees, setEmployees] = useState([]);
  const [moodleCourses, setMoodleCourses] = useState([]);

  // Модалка создания теста
  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState({
    title: '',
    test_type: 'psychological',
    passing_score: '70',
    description: '',
    moodle_course_id: '',
  });
  const [saving, setSaving] = useState(false);

  // Модалка назначения теста сотрудникам
  const [assignOpen, setAssignOpen] = useState(false);
  const [assignForm, setAssignForm] = useState({
    test_id: '',
    user_ids: [],
    due_date: '',
    notes: '',
  });

  // Модалка ввода результата
  const [scoreModal, setScoreModal] = useState(null);

  const loadStats = useCallback(async (signal) => {
    setLoading(true);
    setError('');
    try {
      const qs = new URLSearchParams();
      if (testType !== 'all') qs.set('test_type', testType);
      if (attentionOnly) qs.set('attention_only', 'true');
      if (selectedTestId) qs.set('test_id', String(selectedTestId));
      const data = await api.get(`/hr/tests/statistics?${qs.toString()}`, signal ? { signal } : {});
      if (signal?.aborted) return;
      setStats(data);
      if (data?.selected_test && String(data.selected_test.id) !== String(selectedTestId)) {
        setSelectedTestId(String(data.selected_test.id));
      } else if (!data?.selected_test) {
        setSelectedTestId('');
      }
    } catch (err) {
      if (!signal?.aborted) setError(err?.message || 'Не удалось загрузить статистику по тестам');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [api, testType, attentionOnly, selectedTestId]);

  useEffect(() => {
    const controller = new AbortController();
    loadStats(controller.signal);
    return () => controller.abort();
  }, [loadStats]);

  const loadAuxiliary = useCallback(async () => {
    const [emps, courses] = await Promise.all([
      api.get('/hr/employees').catch(() => []),
      canEditTests ? api.get('/hr/moodle-courses').catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
    ]);
    if (Array.isArray(emps)) {
      setEmployees(emps.filter((e) => ['user', 'manager'].includes(e.role)));
    }
    if (Array.isArray(courses?.items)) {
      setMoodleCourses(courses.items);
    }
  }, [api, canEditTests]);

  const openCreateModal = () => {
    setCreateForm({
      title: '',
      test_type: 'psychological',
      passing_score: '70',
      description: '',
      moodle_course_id: '',
    });
    setCreateOpen(true);
    void loadAuxiliary();
  };

  const openAssignModal = (defaultTestId = '') => {
    setAssignForm({
      test_id: defaultTestId ? String(defaultTestId) : (selectedTestId || String(stats?.tests?.[0]?.id || '')),
      user_ids: [],
      due_date: '',
      notes: '',
    });
    setAssignOpen(true);
    void loadAuxiliary();
  };

  const handleCreateTest = async (e) => {
    e.preventDefault();
    if (!createForm.title.trim()) {
      toast.error('Укажите название теста');
      return;
    }
    const passing = Number(createForm.passing_score);
    if (!Number.isFinite(passing) || passing < 0 || passing > 100) {
      toast.error('Проходной балл должен быть от 0 до 100');
      return;
    }
    setSaving(true);
    try {
      const created = await api.post('/hr/tests', {
        title: createForm.title.trim(),
        test_type: createForm.test_type,
        passing_score: passing,
        description: createForm.description.trim(),
        moodle_course_id: createForm.moodle_course_id ? Number(createForm.moodle_course_id) : null,
      });
      toast.success(`Тест «${created.title}» добавлен`);
      setCreateOpen(false);
      setSelectedTestId(String(created.id));
      await loadStats();
    } catch (err) {
      toast.error(err?.message || 'Не удалось создать тест');
    } finally {
      setSaving(false);
    }
  };

  const handleAssignSubmit = async (e) => {
    e.preventDefault();
    if (!assignForm.test_id) {
      toast.error('Выберите тест');
      return;
    }
    if (!assignForm.user_ids.length) {
      toast.error('Выберите хотя бы одного сотрудника');
      return;
    }
    setSaving(true);
    try {
      const res = await api.post(`/hr/tests/${assignForm.test_id}/assign`, {
        user_ids: assignForm.user_ids,
        due_date: assignForm.due_date || null,
        notes: assignForm.notes.trim(),
        enrol_moodle: true,
      });
      toast.success(`Тест назначен (${res.assigned_new} новых, ${res.updated_existing} обновлено)`);
      if (Array.isArray(res?.moodle_warnings) && res.moodle_warnings.length > 0) {
        toast(res.moodle_warnings[0], { duration: 5000 });
      }
      setAssignOpen(false);
      setSelectedTestId(String(assignForm.test_id));
      await loadStats();
    } catch (err) {
      toast.error(err?.message || 'Не удалось назначить тест');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveScore = async (e) => {
    e.preventDefault();
    if (!scoreModal) return;
    const scoreVal = scoreModal.score === '' ? null : Number(scoreModal.score);
    if (scoreVal !== null && (!Number.isFinite(scoreVal) || scoreVal < 0 || scoreVal > 100)) {
      toast.error('Укажите балл от 0 до 100');
      return;
    }
    setSaving(true);
    try {
      await api.patch(`/hr/test-assignments/${scoreModal.assignmentId}`, {
        status: scoreVal !== null ? 'completed' : scoreModal.status,
        score: scoreVal,
      });
      toast.success('Результат теста обновлён');
      setScoreModal(null);
      await loadStats();
    } catch (err) {
      toast.error(err?.message || 'Не удалось обновить результат');
    } finally {
      setSaving(false);
    }
  };

  const toggleAssignUser = (uid) => {
    setAssignForm((prev) => ({
      ...prev,
      user_ids: prev.user_ids.includes(uid)
        ? prev.user_ids.filter((id) => id !== uid)
        : [...prev.user_ids, uid],
    }));
  };

  const summary = stats?.summary;
  const tests = stats?.tests || [];
  const selected = stats?.selected_test || null;

  return (
    <section className={styles.testStatsPanel} aria-labelledby="test-stats-heading">
      <header className={styles.testStatsHeader}>
        <div>
          <h2 id="test-stats-heading">Статистика по тестам (психологические и профильные)</h2>
          <p>Контроль прохождения тестов по сотрудникам: кто сдал успешно, а кто отстаёт или не набрал порог</p>
        </div>
        <div className={styles.testStatsHeaderActions}>
          <button
            type="button"
            className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
            disabled={loading}
            onClick={() => loadStats()}
          >
            <RefreshIcon size={14} />
            <span>Обновить</span>
          </button>
          <button
            type="button"
            className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
            onClick={() => openAssignModal(selected?.id)}
            disabled={!tests.length}
          >
            <span>Назначить тест</span>
          </button>
          {canEditTests && (
            <button
              type="button"
              className={`${styles.primaryBtn} ${styles.secondaryBtnSm}`}
              onClick={openCreateModal}
            >
              <PlusIcon size={14} />
              <span>Новый тест</span>
            </button>
          )}
        </div>
      </header>

      {summary && (
        <div className={styles.testStatsKpiStrip}>
          <div className={styles.testStatsKpi}>
            <span>Всего тестов</span>
            <strong className={styles.tabular}>{summary.total_tests}</strong>
            <small>Псих: {summary.psychological_tests} · Проф: {summary.professional_tests}</small>
          </div>
          <div className={styles.testStatsKpi}>
            <span>Назначений</span>
            <strong className={styles.tabular}>{summary.total_assignments}</strong>
            <small>В работе: {summary.in_progress_count}</small>
          </div>
          <div className={styles.testStatsKpi}>
            <span>Прошли успешно</span>
            <strong className={styles.tabular} style={{ color: 'var(--green)' }}>{summary.passed_count}</strong>
            <small>Ср. балл: {summary.avg_score != null ? `${summary.avg_score}%` : '—'}</small>
          </div>
          <div className={styles.testStatsKpi}>
            <span>Отстают / не сдали</span>
            <strong className={styles.tabular} style={{ color: summary.lagging_count > 0 ? 'var(--red)' : 'var(--green)' }}>
              {summary.lagging_count}
            </strong>
            <small>Просрочено: {summary.overdue_count} · Ниже порога: {summary.failed_count}</small>
          </div>
        </div>
      )}

      <div className={styles.testStatsFilters}>
        <div className={styles.segmented} role="tablist" aria-label="Тип тестов">
          {[
            ['all', 'Все тесты'],
            ['psychological', 'Психологические'],
            ['professional', 'Профессиональные'],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={testType === key}
              className={`${styles.segmentedBtn} ${testType === key ? styles.segmentedBtnActive : ''}`}
              onClick={() => setTestType(key)}
            >
              {label}
            </button>
          ))}
        </div>

        <label className={styles.testStatsAttentionToggle}>
          <input
            type="checkbox"
            checked={attentionOnly}
            onChange={(e) => setAttentionOnly(e.target.checked)}
          />
          <span>Только требующие внимания</span>
        </label>

        {tests.length > 0 && (
          <select
            className={`${styles.select} ${styles.testStatsSelect}`}
            aria-label="Выбрать тест для детализации"
            value={selectedTestId}
            onChange={(e) => setSelectedTestId(e.target.value)}
          >
            {tests.map((t) => (
              <option key={t.id} value={String(t.id)}>
                {t.title} ({TEST_TYPE_LABELS[t.test_type] || t.test_type}) — {t.passed_count}/{t.assigned_count}
              </option>
            ))}
          </select>
        )}
      </div>

      {error ? (
        <p className={styles.roadmapAiError} role="alert">{error}</p>
      ) : loading && !stats ? (
        <div className={styles.skeletonList} aria-busy="true">
          <div className={styles.skeletonRow} />
          <div className={styles.skeletonRow} />
        </div>
      ) : !selected ? (
        <div className={styles.emptyState}>
          <p className={styles.emptyText}>
            {attentionOnly
              ? 'Тестов, требующих внимания, сейчас нет.'
              : 'По выбранным фильтрам тесты ещё не добавлены.'}
          </p>
        </div>
      ) : (
        <div className={styles.testStatsSelectedBox}>
          <div className={styles.testStatsSelectedHead}>
            <div>
              <div className={styles.h2hTagLine}>
                <h3>{selected.title}</h3>
                <span className={styles.tag}>
                  {TEST_TYPE_LABELS[selected.test_type] || selected.test_type}
                </span>
                <span className={styles.fieldHint}>Порог ≥ {selected.passing_score}%</span>
              </div>
              {selected.linked_roles?.length > 0 && (
                <p className={styles.roadmapAiHint}>
                  Привязан к должностям: {selected.linked_roles.join(', ')}
                </p>
              )}
            </div>
            <div className={styles.testStatsSelectedCounters}>
              <span>Назначено: <strong>{selected.assigned_count}</strong></span>
              <span>Прошли: <strong style={{ color: 'var(--green)' }}>{selected.passed_count}</strong></span>
              <span>Отстают: <strong style={{ color: selected.lagging_count > 0 ? 'var(--red)' : 'var(--muted)' }}>{selected.lagging_count}</strong></span>
              <span>Средний балл: <strong>{selected.avg_score != null ? `${selected.avg_score}%` : '—'}</strong></span>
            </div>
          </div>

          {selected.employees?.length ? (
            <div className={styles.h2hTableWrap}>
              <table className={styles.h2hTable}>
                <thead>
                  <tr>
                    <th>Сотрудник</th>
                    <th>Подразделение</th>
                    <th>Статус</th>
                    <th>Результат</th>
                    <th>Срок</th>
                    <th>Действие</th>
                  </tr>
                </thead>
                <tbody>
                  {selected.employees.map((emp) => {
                    const tone = rowTone(emp);
                    return (
                      <tr key={`${selected.id}-${emp.user_id}`}>
                        <td>
                          <Link to={`/hr/employees/${emp.user_id}`} className={styles.roadmapDetailEmpLink}>
                            {emp.name}
                          </Link>
                          {emp.position && <div className={styles.fieldHint}>{emp.position}</div>}
                        </td>
                        <td>{emp.department || '—'}</td>
                        <td>
                          <span className={`${styles.h2hPill} ${styles[`h2hPill_${tone}`]}`}>
                            {rowStatusText(emp)}
                          </span>
                        </td>
                        <td className={styles.tabular}>
                          {emp.score != null ? (
                            <strong>{emp.score}%</strong>
                          ) : (
                            <span className={styles.fieldHint}>—</span>
                          )}
                        </td>
                        <td className={styles.tabular}>{emp.due_date || '—'}</td>
                        <td>
                          {emp.assignment_id ? (
                            <button
                              type="button"
                              className={styles.h2hLinkBtn}
                              onClick={() =>
                                setScoreModal({
                                  assignmentId: emp.assignment_id,
                                  userName: emp.name,
                                  testTitle: selected.title,
                                  score: emp.score ?? '',
                                  status: emp.status === 'overdue' ? 'assigned' : emp.status,
                                })
                              }
                            >
                              {emp.score != null ? 'Изменить' : 'Внести балл'}
                            </button>
                          ) : (
                            <span className={styles.fieldHint}>из Moodle</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div className={styles.testStatsEmptyRoster}>
              <span>На этот тест ещё никто не назначен.</span>
              <button
                type="button"
                className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                onClick={() => openAssignModal(selected.id)}
              >
                Назначить сотрудников
              </button>
            </div>
          )}
        </div>
      )}

      {/* Модальное окно создания теста */}
      {createOpen && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !saving) setCreateOpen(false);
          }}
        >
          <div className={styles.roadmapModal} role="dialog" aria-modal="true" aria-labelledby="new-test-title">
            <h2 id="new-test-title" className={styles.roadmapModalTitle}>Новый тест</h2>
            <p className={styles.roadmapModalText}>
              Добавьте психологический или профильный тест для назначения сотрудникам и привязки к должностям.
            </p>
            <form onSubmit={handleCreateTest} className={styles.h2hModalForm}>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Название теста *</span>
                <input
                  type="text"
                  required
                  className={styles.input}
                  value={createForm.title}
                  onChange={(e) => setCreateForm({ ...createForm, title: e.target.value })}
                  placeholder="Например, Тест на лидерство"
                />
              </label>
              <div className={styles.formGrid}>
                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Тип теста</span>
                  <select
                    className={styles.select}
                    value={createForm.test_type}
                    onChange={(e) => setCreateForm({ ...createForm, test_type: e.target.value })}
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
                    value={createForm.passing_score}
                    onChange={(e) => setCreateForm({ ...createForm, passing_score: e.target.value })}
                  />
                </label>
              </div>
              {moodleCourses.length > 0 && (
                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Связать с курсом Moodle (опционально)</span>
                  <select
                    className={styles.select}
                    value={createForm.moodle_course_id}
                    onChange={(e) => setCreateForm({ ...createForm, moodle_course_id: e.target.value })}
                  >
                    <option value="">Без привязки к Moodle</option>
                    {moodleCourses.map((c) => (
                      <option key={c.id} value={String(c.id)}>
                        {c.fullname}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Описание</span>
                <textarea
                  rows={2}
                  className={styles.textarea}
                  value={createForm.description}
                  onChange={(e) => setCreateForm({ ...createForm, description: e.target.value })}
                />
              </label>
              <div className={styles.roadmapModalActions}>
                <button type="button" className={styles.secondaryBtn} disabled={saving} onClick={() => setCreateOpen(false)}>
                  Отмена
                </button>
                <button type="submit" className={styles.primaryBtn} disabled={saving}>
                  {saving ? 'Сохранение…' : 'Создать тест'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Модальное окно назначения теста */}
      {assignOpen && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !saving) setAssignOpen(false);
          }}
        >
          <div className={styles.roadmapModal} role="dialog" aria-modal="true" aria-labelledby="assign-test-title">
            <h2 id="assign-test-title" className={styles.roadmapModalTitle}>Назначить тест сотрудникам</h2>
            <form onSubmit={handleAssignSubmit} className={styles.h2hModalForm}>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Тест *</span>
                <select
                  className={styles.select}
                  required
                  value={assignForm.test_id}
                  onChange={(e) => setAssignForm({ ...assignForm, test_id: e.target.value })}
                >
                  <option value="">Выберите тест</option>
                  {tests.map((t) => (
                    <option key={t.id} value={String(t.id)}>
                      {t.title} ({TEST_TYPE_LABELS[t.test_type] || t.test_type})
                    </option>
                  ))}
                </select>
              </label>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Срок прохождения (опционально)</span>
                <input
                  type="date"
                  className={styles.input}
                  value={assignForm.due_date}
                  onChange={(e) => setAssignForm({ ...assignForm, due_date: e.target.value })}
                />
              </label>
              <div className={styles.field}>
                <span className={styles.fieldLabel}>Сотрудники ({assignForm.user_ids.length} выбрано)</span>
                <div className={styles.assignEmpList}>
                  {employees.map((emp) => (
                    <label key={emp.id} className={styles.roadmapCheckboxRow}>
                      <input
                        type="checkbox"
                        checked={assignForm.user_ids.includes(emp.id)}
                        onChange={() => toggleAssignUser(emp.id)}
                      />
                      <span>
                        {emp.name || emp.email}
                        {emp.department ? ` · ${emp.department}` : ''}
                      </span>
                    </label>
                  ))}
                </div>
              </div>
              <div className={styles.roadmapModalActions}>
                <button type="button" className={styles.secondaryBtn} disabled={saving} onClick={() => setAssignOpen(false)}>
                  Отмена
                </button>
                <button type="submit" className={styles.primaryBtn} disabled={saving}>
                  {saving ? 'Назначение…' : 'Назначить'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Модальное окно ввода результата */}
      {scoreModal && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !saving) setScoreModal(null);
          }}
        >
          <div className={styles.roadmapModal} role="dialog" aria-modal="true" aria-labelledby="stats-score-title">
            <h2 id="stats-score-title" className={styles.roadmapModalTitle}>Результат теста</h2>
            <p className={styles.roadmapModalText}>
              {scoreModal.userName} · «{scoreModal.testTitle}»
            </p>
            <form onSubmit={handleSaveScore} className={styles.h2hModalForm}>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Статус</span>
                <select
                  className={styles.select}
                  value={scoreModal.status}
                  onChange={(e) => setScoreModal({ ...scoreModal, status: e.target.value })}
                >
                  <option value="assigned">Назначен</option>
                  <option value="in_progress">В процессе</option>
                  <option value="completed">Завершён</option>
                </select>
              </label>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Балл (0–100%)</span>
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="0.5"
                  className={styles.input}
                  value={scoreModal.score}
                  onChange={(e) => setScoreModal({ ...scoreModal, score: e.target.value })}
                  placeholder="Например, 82"
                />
              </label>
              <div className={styles.roadmapModalActions}>
                <button type="button" className={styles.secondaryBtn} disabled={saving} onClick={() => setScoreModal(null)}>
                  Отмена
                </button>
                <button type="submit" className={styles.primaryBtn} disabled={saving}>
                  {saving ? 'Сохранение…' : 'Сохранить'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
