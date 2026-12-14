import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import {
  CalendarIcon, CheckIcon, ChevronIcon, CloseIcon, EditIcon, MoreIcon,
  PlusIcon, RefreshIcon, SearchIcon, TrashIcon, TrophyIcon, UsersIcon,
} from '../components/DashboardIcons.jsx';
import ConfirmDialog from '../mcp/components/ConfirmDialog.tsx';
import TaskComplexity from '../components/TaskComplexity.jsx';
import styles from '../styles/ManagerPage.module.css';
import { taskPath } from '../utils/dashboard.js';
import { filterCompetitions, getCompetitionStatus } from '../utils/managerDashboard.js';
import { getDefaultRouteForRole } from '../utils/roles.js';

const PAGE_SIZE = 8;
const emptyCompetition = { title: '', start_date: '', end_date: '' };
let nextTaskDraftId = 0;
const createTaskDraft = () => ({
  draftId: nextTaskDraftId++,
  title: '', description: '', due_date: '', user_ids: [], tag_ids: [],
  assessment: null, assessing: false, points: '', adjustmentReason: '',
});

function taskAssessmentPayload(task) {
  if (task.assessing) throw new Error('Дождитесь оценки задачи');
  if (!task.assessment) throw new Error(`Оцените задачу «${task.title.trim()}» перед сохранением`);

  const points = Number(task.points);
  if (!Number.isInteger(points) || points < 1 || points > 100) {
    throw new Error('Укажите целое число баллов от 1 до 100');
  }
  const reason = task.adjustmentReason.trim();
  if (points !== task.assessment.analysis.estimated_points && !reason) {
    throw new Error('Укажите причину корректировки баллов');
  }
  return {
    title: task.title.trim(), description: task.description.trim(), token: task.assessment.token, points, reason,
  };
}

const toInputDate = (value) => {
  if (!value) return '';
  const date = new Date(value);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
};

const toApiDate = (value) => {
  const date = new Date(value);
  const offset = -date.getTimezoneOffset();
  const sign = offset >= 0 ? '+' : '-';
  const pad = (numberValue) => String(Math.abs(numberValue)).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:00${sign}${pad(Math.floor(Math.abs(offset) / 60))}:${pad(offset % 60)}`;
};

const formatDate = (value) =>
  new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(value));

const formatDateTime = (value) =>
  value
    ? new Intl.DateTimeFormat('ru-RU', {
        day: 'numeric',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }).format(new Date(value))
    : '–';

const number = (value) => new Intl.NumberFormat('ru-RU').format(value ?? 0);

function MetricCell({ label, value, subtext, isLive }) {
  return (
    <div className={styles.metricCell}>
      <div className={styles.metricTopRow}>
        <span className={styles.metricLabel}>{label}</span>
        {isLive && (
          <span className={styles.livePulseWrap} aria-label="В реальном времени">
            <span className={styles.livePulseDot} aria-hidden="true" />
            <span>Live</span>
          </span>
        )}
      </div>
      <span className={styles.metricValue}>{value}</span>
      {subtext && <span className={styles.metricSubtext}>{subtext}</span>}
    </div>
  );
}

function StatusBadge({ competition }) {
  const status = getCompetitionStatus(competition);
  return (
    <span className={`${styles.statusBadge} ${styles[status.key]}`}>
      <span className={styles.statusDot} />
      {status.label}
    </span>
  );
}

function Dialog({ title, children, onClose, wide = false }) {
  const dialogRef = React.useRef(null);
  const onCloseRef = React.useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        onCloseRef.current();
        return;
      }
      if (e.key === 'Tab' && dialogRef.current) {
        const focusable = dialogRef.current.querySelectorAll(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
        );
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (e.shiftKey) {
          if (document.activeElement === first) {
            e.preventDefault();
            last.focus();
          }
        } else {
          if (document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);

    const timer = setTimeout(() => {
      if (dialogRef.current) {
        const firstInput =
          dialogRef.current.querySelector('input:not([disabled]), select:not([disabled]), textarea:not([disabled])') ||
          dialogRef.current.querySelector('button:not([disabled])');
        if (firstInput) firstInput.focus();
      }
    }, 50);

    return () => {
      document.body.style.overflow = originalOverflow;
      window.removeEventListener('keydown', handleKeyDown);
      clearTimeout(timer);
    };
  }, []);

  return (
    <div className={styles.dialogBackdrop} role="presentation" onMouseDown={onClose}>
      <section
        ref={dialogRef}
        className={`${styles.dialog} ${wide ? styles.dialogWide : ''}`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className={styles.dialogHeader}>
          <div>
            <h2>{title}</h2>
            <p>Заполните необходимые поля и подтвердите сохранение.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Закрыть" className={styles.dialogCloseBtn}>
            <CloseIcon size={18} />
          </button>
        </header>
        {children}
      </section>
    </div>
  );
}

export default function ManagerPage() {
  const { isAuthenticated, user } = useAuth();
  const api = useApi();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();

  const [overview, setOverview] = useState({ items: [], totals: null });
  const [users, setUsers] = useState([]);
  const [tags, setTags] = useState([]);
  const [statuses, setStatuses] = useState([]);

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [query, setQuery] = useState(params.get('q') || '');
  const [expandedId, setExpandedId] = useState(Number(params.get('competition')) || null);
  const [activeTabs, setActiveTabs] = useState({});
  const [details, setDetails] = useState({ participants: {}, tasks: {}, leaderboard: {}, pending: {} });
  const [detailLoading, setDetailLoading] = useState('');

  // Модальные диалоги форм
  const [dialog, setDialog] = useState(null);
  const [draft, setDraft] = useState(emptyCompetition);
  const [draftParticipants, setDraftParticipants] = useState([]);
  const [draftTasks, setDraftTasks] = useState(() => [createTaskDraft()]);
  const [submitting, setSubmitting] = useState(false);
  const [participantSearch, setParticipantSearch] = useState('');
  const [taskComposer, setTaskComposer] = useState(null);

  // Модальные диалоги подтверждения удаления
  const [confirmDeleteComp, setConfirmDeleteComp] = useState(null);
  const [confirmDeleteTaskData, setConfirmDeleteTaskData] = useState(null);

  const statusFilter = params.get('status') || 'all';
  const periodFilter = params.get('period') || 'all';
  const page = Math.max(1, Number(params.get('page')) || 1);

  const setParam = (key, value, { resetPage = true } = {}) => {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (!value || value === 'all') next.delete(key);
      else next.set(key, value);
      if (resetPage && key !== 'page') next.delete('page');
      return next;
    }, { replace: true });
  };

  const loadDashboard = async (quiet = false) => {
    quiet ? setRefreshing(true) : setLoading(true);
    try {
      const [overviewData, userData, tagData, statusData] = await Promise.all([
        api.get('/manager/competitions-overview'),
        api.get('/participants/users'),
        api.get('/tags'),
        api.get('/task-statuses'),
      ]);
      setOverview(overviewData || { items: [], totals: null });
      setUsers(userData || []);
      setTags(tagData || []);
      setStatuses(statusData || []);
    } catch (err) {
      toast.error(err.message || 'Не удалось загрузить данные');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    document.title = 'Соревнования | Геймификация предприятий';
    if (!isAuthenticated) navigate('/login');
    else if (!['admin', 'manager'].includes(user?.role)) navigate(getDefaultRouteForRole(user?.role), { replace: true });
    else void loadDashboard();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated, user?.role]);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed === (params.get('q') || '')) return undefined;
    const timer = setTimeout(() => setParam('q', trimmed), 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  const counts = useMemo(
    () =>
      overview.items.reduce(
        (acc, item) => {
          acc.all += 1;
          acc[getCompetitionStatus(item).key] += 1;
          return acc;
        },
        { all: 0, active: 0, upcoming: 0, completed: 0 }
      ),
    [overview.items]
  );

  const filtered = useMemo(() => {
    const normalized = (params.get('q') || '').toLocaleLowerCase('ru-RU');
    return filterCompetitions(overview.items, { query: normalized, status: statusFilter, period: periodFilter });
  }, [overview.items, params, periodFilter, statusFilter]);

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, pageCount);
  const visibleItems = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
  const userMap = useMemo(() => Object.fromEntries(users.map((item) => [item.id, item])), [users]);

  const loadDetail = async (competitionId, tab, force = false) => {
    if (!force && details[tab]?.[competitionId]) return details[tab][competitionId];
    const endpoints = {
      participants: `/participants/competition/${competitionId}`,
      tasks: `/manager/competitions/${competitionId}/tasks`,
      leaderboard: `/leaderboard/${competitionId}`,
      pending: `/competitions/${competitionId}/pending-tasks`,
    };
    if (!endpoints[tab]) return;
    setDetailLoading(`${tab}-${competitionId}`);
    try {
      const data = await api.get(endpoints[tab]);
      setDetails((current) => ({
        ...current,
        [tab]: { ...current[tab], [competitionId]: data || [] },
      }));
      return data || [];
    } catch (err) {
      toast.error(err.message || 'Не удалось загрузить подробности');
      return null;
    } finally {
      setDetailLoading('');
    }
  };

  const toggleRow = (competitionId) => {
    const next = expandedId === competitionId ? null : competitionId;
    setExpandedId(next);
    setParam('competition', next ? String(next) : '', { resetPage: false });
    if (next) setActiveTabs((current) => ({ ...current, [next]: current[next] || 'overview' }));
  };

  const selectTab = (competitionId, tab) => {
    setActiveTabs((current) => ({ ...current, [competitionId]: tab }));
    loadDetail(competitionId, tab);
  };

  const openTaskComposer = async (competitionId) => {
    const participants = await loadDetail(competitionId, 'participants');
    if (participants === null) return;
    setTaskComposer({ ...createTaskDraft(), competitionId });
  };

  const openCreate = () => {
    setDraft(emptyCompetition);
    setDraftParticipants([]);
    setDraftTasks([createTaskDraft()]);
    setDialog({ type: 'create' });
  };

  const openEdit = (competition) => {
    setDraft({
      title: competition.title,
      start_date: toInputDate(competition.start_date),
      end_date: toInputDate(competition.end_date),
    });
    setDialog({ type: 'edit', competition });
  };

  const submitCompetition = async (event) => {
    event.preventDefault();
    if (!draft.title.trim() || !draft.start_date || !draft.end_date) {
      toast.error('Заполните название и даты соревнования');
      return;
    }
    if (new Date(draft.end_date) <= new Date(draft.start_date)) {
      toast.error('Дата окончания должна быть позже даты начала');
      return;
    }
    if (dialog.type === 'create' && !draftParticipants.length) {
      toast.error('Выберите хотя бы одного участника');
      return;
    }
    setSubmitting(true);
    try {
      const payload = {
        title: draft.title.trim(),
        start_date: toApiDate(draft.start_date),
        end_date: toApiDate(draft.end_date),
      };
      if (dialog.type === 'edit') {
        await api.put(`/competitions/${dialog.competition.id}`, payload);
        toast.success('Соревнование успешно обновлено');
      } else {
        const validTasks = draftTasks.filter((task) =>
          task.title.trim() || task.description.trim() || task.due_date || task.user_ids.length || task.tag_ids.length
        );
        if (!validTasks.length || validTasks.some((task) =>
          !task.title.trim() || !task.description.trim() || !task.due_date || !task.user_ids.length
        )) {
          throw new Error('Заполните название, описание, срок и исполнителей для каждой задачи');
        }
        const tasksToCreate = validTasks.map((task) => ({
          message: task.title.trim(),
          assessment: taskAssessmentPayload(task),
          user_ids: task.user_ids,
          due_date: task.due_date,
          tag_ids: task.tag_ids,
        }));
        const competition = await api.post('/competitions', payload);
        await Promise.all(
          draftParticipants.map((userId) =>
            api.post('/participants', { competition_id: competition.id, user_id: userId })
          )
        );
        const failedTasks = [];
        for (const task of tasksToCreate) {
          const result = await api.post('/chat', {
            ...task,
            competition_id: competition.id,
          });
          if (!result?.task_created) failedTasks.push(task.message);
        }
        if (failedTasks.length) {
          toast.error(`Соревнование создано. Не удалось создать задачи: ${failedTasks.join(', ')}`);
        } else {
          toast.success('Соревнование и задачи успешно созданы');
        }
      }
      setDialog(null);
      await loadDashboard(true);
    } catch (err) {
      toast.error(err.message || 'Операция не выполнена');
    } finally {
      setSubmitting(false);
    }
  };

  const executeRemoveCompetition = async () => {
    if (!confirmDeleteComp) return;
    const comp = confirmDeleteComp;
    setConfirmDeleteComp(null);
    try {
      await api.delete(`/competitions/${comp.id}`);
      toast.success('Соревнование удалено');
      setExpandedId(null);
      await loadDashboard(true);
    } catch (err) {
      toast.error(err.message || 'Не удалось удалить соревнование');
    }
  };

  const toggleParticipant = async (competitionId, userId, assigned) => {
    setSubmitting(true);
    try {
      if (assigned) {
        await api.delete(`/participants/competition/${competitionId}/user/${userId}`);
        toast.success('Участник исключён');
      } else {
        await api.post('/participants', { competition_id: competitionId, user_id: userId });
        toast.success('Участник добавлен');
      }
      await Promise.all([
        loadDetail(competitionId, 'participants', true),
        details.leaderboard?.[competitionId] ? loadDetail(competitionId, 'leaderboard', true) : Promise.resolve(),
        loadDashboard(true),
      ]);
    } catch (err) {
      toast.error(err.message || 'Не удалось изменить состав участников');
    } finally {
      setSubmitting(false);
    }
  };

  const confirmTask = async (competitionId, taskId) => {
    setSubmitting(true);
    try {
      await api.put(`/manager/tasks/${taskId}/confirm`, {});
      await Promise.all([
        loadDetail(competitionId, 'pending', true),
        loadDetail(competitionId, 'tasks', true),
        details.leaderboard?.[competitionId] ? loadDetail(competitionId, 'leaderboard', true) : Promise.resolve(),
        loadDashboard(true),
      ]);
      toast.success('Задача подтверждена, баллы начислены');
    } catch (err) {
      toast.error(err.message || 'Не удалось подтвердить задачу');
    } finally {
      setSubmitting(false);
    }
  };

  const executeRemoveTask = async () => {
    if (!confirmDeleteTaskData) return;
    const { competitionId, task } = confirmDeleteTaskData;
    setConfirmDeleteTaskData(null);
    setSubmitting(true);
    try {
      await api.delete(`/manager/tasks/${task.id}`);
      await Promise.all([
        loadDetail(competitionId, 'pending', true),
        loadDetail(competitionId, 'tasks', true),
        details.leaderboard?.[competitionId] ? loadDetail(competitionId, 'leaderboard', true) : Promise.resolve(),
        loadDashboard(true),
      ]);
      toast.success('Задача удалена');
    } catch (err) {
      toast.error(err.message || 'Не удалось удалить задачу');
    } finally {
      setSubmitting(false);
    }
  };

  const submitNewTask = async (event) => {
    event.preventDefault();
    if (!taskComposer.title.trim() || !taskComposer.description.trim() || !taskComposer.due_date || !taskComposer.user_ids.length) {
      toast.error('Заполните название, описание, срок и исполнителей');
      return;
    }
    setSubmitting(true);
    try {
      const result = await api.post('/chat', {
        message: taskComposer.title.trim(),
        assessment: taskAssessmentPayload(taskComposer),
        user_ids: taskComposer.user_ids,
        due_date: taskComposer.due_date,
        competition_id: taskComposer.competitionId,
        tag_ids: taskComposer.tag_ids.length ? taskComposer.tag_ids : undefined,
      });
      if (!result?.task_created) throw new Error(result?.reply || 'Сервис не создал задачу');
      await loadDetail(taskComposer.competitionId, 'tasks', true);
      await loadDashboard(true);
      setTaskComposer(null);
      toast.success('Задача успешно создана');
    } catch (err) {
      toast.error(err.message || 'Не удалось создать задачу');
    } finally {
      setSubmitting(false);
    }
  };

  if (!isAuthenticated || !['admin', 'manager'].includes(user?.role)) return null;
  const totals = overview.totals;

  return (
    <main className={styles.page}>
      {/* Верхняя панель заголовка */}
      <header className={styles.pageHeader}>
        <div className={styles.headerTitleGroup}>
          <h1 className={`${styles.pageTitle} platform-page-title`}>Соревнования</h1>
        </div>

        <div className={styles.headerActions}>
          <div className={styles.searchWrapper}>
            <SearchIcon className={styles.searchIcon} />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Поиск соревнований…"
              aria-label="Поиск по соревнованиям"
              className={styles.searchInput}
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery('')}
                className={styles.searchClearBtn}
                aria-label="Очистить поиск"
              >
                <CloseIcon size={12} />
              </button>
            )}
          </div>

          <button type="button" className={styles.btnPrimary} onClick={openCreate}>
            <PlusIcon size={16} />
            <span>Создать соревнование</span>
          </button>
        </div>
      </header>

      {/* Единая лента ключевых показателей платформы */}
      <section className={styles.metricRibbon} aria-label="Сводная статистика платформы">
        {loading ? (
          <div className={styles.metricSkeletonRibbon}>
            <div className={styles.metricSkeletonCell}>
              <div className={styles.skeletonBarShort} />
              <div className={styles.skeletonBarTall} />
            </div>
            <div className={styles.metricSkeletonCell}>
              <div className={styles.skeletonBarShort} />
              <div className={styles.skeletonBarTall} />
            </div>
            <div className={styles.metricSkeletonCell}>
              <div className={styles.skeletonBarShort} />
              <div className={styles.skeletonBarTall} />
            </div>
            <div className={styles.metricSkeletonCell}>
              <div className={styles.skeletonBarShort} />
              <div className={styles.skeletonBarTall} />
            </div>
          </div>
        ) : (
          <>
            <MetricCell
              label="Всего соревнований"
              value={number(totals?.competitions)}
              subtext="В системе за все время"
            />
            <MetricCell
              label="Активные турниры"
              value={number(counts.active)}
              subtext="Доступны участникам"
              isLive
            />
            <MetricCell
              label="Всего участников"
              value={number(totals?.users)}
              subtext="Зарегистрировано в базе"
            />
            <MetricCell
              label="Выполнено заданий"
              value={number(totals?.completed_tasks)}
              subtext="Решено и зачтено"
            />
          </>
        )}
      </section>

      {/* Панель инструментов: Сегментированные табы и фильтры */}
      <section className={styles.toolbarSection}>
        <div className={styles.segmentedTabs} role="tablist">
          {[
            ['all', 'Все'],
            ['active', 'Активные'],
            ['upcoming', 'Предстоящие'],
            ['completed', 'Завершённые'],
          ].map(([key, label]) => (
            <button
              key={key}
              role="tab"
              aria-selected={statusFilter === key}
              className={`${styles.tabBtn} ${statusFilter === key ? styles.tabBtnActive : ''}`}
              onClick={() => setParam('status', key)}
            >
              <span>{label}</span>
              <span className={styles.tabCountPill}>{counts[key]}</span>
            </button>
          ))}
        </div>

        <div className={styles.filterControls}>
          <label className={styles.periodFilterLabel}>
            <CalendarIcon size={16} />
            <select
              value={periodFilter}
              onChange={(event) => setParam('period', event.target.value)}
              aria-label="Фильтр по периоду"
              className={styles.periodSelect}
            >
              <option value="all">Все периоды</option>
              <option value="active">Текущий период</option>
              <option value="upcoming">Будущие турниры</option>
              <option value="completed">Прошедшие</option>
            </select>
          </label>

          <button
            type="button"
            className={styles.refreshBtn}
            onClick={() => loadDashboard(true)}
            disabled={refreshing}
            aria-label="Обновить список"
            title="Обновить данные"
          >
            <RefreshIcon size={16} className={refreshing ? styles.spinning : ''} />
          </button>
        </div>
      </section>

      {/* Таблица соревнований */}
      <section className={styles.tableCard} aria-busy={loading}>
        <div className={styles.tableScrollContainer}>
          <div className={styles.tableHeaderRow}>
            <span>Название соревнования</span>
            <span>Сроки проведения</span>
            <span>Статус</span>
            <span className={styles.alignCenter}>Участники</span>
            <span className={styles.alignCenter}>Задания</span>
            <span>Прогресс</span>
            <span className={styles.alignRight}>Действия</span>
          </div>

          {loading ? (
            <div className={styles.loadingList}>
              {Array.from({ length: 4 }).map((_, index) => (
                <div key={index} className={styles.rowSkeleton} />
              ))}
            </div>
          ) : visibleItems.length === 0 ? (
            <div className={styles.emptyCard}>
              <div className={styles.emptyIconWrap}>
                <TrophyIcon size={32} />
              </div>
              <h2 className={styles.emptyTitle}>
                {overview.items.length ? 'Ничего не найдено' : 'Соревнований пока нет'}
              </h2>
              <p className={styles.emptyDesc}>
                {overview.items.length
                  ? 'Попробуйте изменить параметры поиска или сбросить активные фильтры.'
                  : 'Создайте первое корпоративное соревнование, чтобы вовлечь сотрудников.'}
              </p>
              {(query || statusFilter !== 'all' || periodFilter !== 'all') && (
                <button
                  type="button"
                  className={styles.btnSecondary}
                  onClick={() => {
                    setQuery('');
                    setParams({});
                  }}
                >
                  Сбросить все фильтры
                </button>
              )}
            </div>
          ) : (
            visibleItems.map((competition) => {
              const open = expandedId === competition.id;
              const tab = activeTabs[competition.id] || 'overview';
              const compPercent = Math.min(100, Math.max(0, competition.completion_percent || 0));
              const isComplete = compPercent === 100;

              return (
                <article className={styles.competitionArticle} key={competition.id} id={`competition-${competition.id}`}>
                  <div
                    className={`${styles.tableRow} ${open ? styles.tableRowExpanded : ''}`}
                    onClick={() => toggleRow(competition.id)}
                  >
                    <div className={styles.titleCell}>
                      <button
                        type="button"
                        className={`${styles.rowAccordionTrigger} ${open ? styles.chevronOpen : ''}`}
                        onClick={(event) => {
                          event.stopPropagation();
                          toggleRow(competition.id);
                        }}
                        aria-expanded={open}
                        aria-controls={`competition-panel-${competition.id}`}
                        aria-label={open ? `Свернуть соревнование «${competition.title}»` : `Раскрыть соревнование «${competition.title}»`}
                      >
                        <span className={`${styles.chevronIcon} ${open ? styles.chevronRotated : ''}`}>
                          <ChevronIcon direction="right" size={16} />
                        </span>
                      </button>
                      <span className={styles.trophyIconWrap}>
                        <TrophyIcon size={18} />
                      </span>
                      <div className={styles.titleTextCol}>
                        <strong className={styles.compTitle}>{competition.title}</strong>
                        {competition.pending_tasks_count > 0 && (
                          <span className={styles.pendingIndicatorChip}>
                            {competition.pending_tasks_count} на подтверждении
                          </span>
                        )}
                      </div>
                    </div>

                    <div className={styles.periodCell}>
                      <strong>
                        {formatDate(competition.start_date)} – {formatDate(competition.end_date)}
                      </strong>
                      <small>{getCompetitionStatus(competition).label}</small>
                    </div>

                    <div>
                      <StatusBadge competition={competition} />
                    </div>

                    <div className={styles.alignCenter}>
                      <span className={styles.countBadge}>{competition.participants_count}</span>
                    </div>

                    <div className={styles.alignCenter}>
                      <span className={styles.countBadge}>{competition.tasks_count}</span>
                    </div>

                    <div className={styles.progressCell}>
                      <div className={styles.progressTrack}>
                        <div
                          className={`${styles.progressBar} ${isComplete ? styles.progressBarDone : ''}`}
                          style={{ transform: `scaleX(${compPercent / 100})` }}
                        />
                      </div>
                      <span className={`${styles.progressText} ${isComplete ? styles.progressTextDone : ''}`}>
                        {compPercent}%
                      </span>
                    </div>

                    <div className={styles.actionCell}>
                      <button
                        type="button"
                        className={styles.moreBtn}
                        onClick={(event) => {
                          event.stopPropagation();
                          openEdit(competition);
                        }}
                        aria-label={`Редактировать соревнование «${competition.title}»`}
                        title="Редактировать соревнование"
                      >
                        <MoreIcon size={16} />
                      </button>
                    </div>
                  </div>

                  {/* Раскрывающийся блок деталей турнира */}
                  {open && (
                    <div className={styles.expandedPanel} id={`competition-panel-${competition.id}`}>
                      <div className={styles.expandedToolbar}>
                        <nav className={styles.expandedNav} role="tablist">
                          {[
                            ['overview', 'Обзор'],
                            ['participants', `Участники (${competition.participants_count})`],
                            ['tasks', `Задания (${competition.tasks_count})`],
                            ['leaderboard', 'Таблица лидеров'],
                            ...(competition.pending_tasks_count
                              ? [['pending', `Ожидают подтверждения (${competition.pending_tasks_count})`]]
                              : []),
                          ].map(([key, label]) => (
                            <button
                              key={key}
                              role="tab"
                              aria-selected={tab === key}
                              className={`${styles.expandedNavBtn} ${tab === key ? styles.expandedNavBtnActive : ''}`}
                              onClick={() => selectTab(competition.id, key)}
                            >
                              {label}
                            </button>
                          ))}
                        </nav>

                        <div className={styles.expandedActionBtns}>
                          <button
                            type="button"
                            className={styles.btnSecondarySm}
                            onClick={() => openEdit(competition)}
                          >
                            <EditIcon size={14} />
                            <span>Редактировать</span>
                          </button>
                          <button
                            type="button"
                            className={styles.btnSecondarySm}
                            onClick={() => selectTab(competition.id, 'participants')}
                          >
                            <UsersIcon size={14} />
                            <span>Участники</span>
                          </button>
                          <button
                            type="button"
                            className={styles.btnDangerSm}
                            onClick={() => setConfirmDeleteComp(competition)}
                          >
                            <TrashIcon size={14} />
                            <span>Удалить</span>
                          </button>
                        </div>
                      </div>

                      {/* Вкладка Обзор */}
                      {tab === 'overview' && (
                        <div className={styles.overviewSummaryBar}>
                          <div className={styles.overviewMetaBlock}>
                            <h3 className={styles.overviewCompTitle}>{competition.title}</h3>
                            <ul className={styles.overviewMetaList}>
                              <li>
                                <CalendarIcon size={16} />
                                <span>
                                  {formatDate(competition.start_date)} – {formatDate(competition.end_date)}
                                </span>
                              </li>
                              <li>
                                <UsersIcon size={16} />
                                <span>{competition.participants_count} участников</span>
                              </li>
                              <li>
                                <TrophyIcon size={16} />
                                <span>{competition.tasks_count} заданий сформировано</span>
                              </li>
                              <li>
                                <CheckIcon size={16} />
                                <span>{competition.completed_tasks_count} успешно выполнено</span>
                              </li>
                            </ul>
                          </div>

                          <div className={styles.overviewScoreBlock}>
                            <span className={styles.scoreLabel}>Всего начислено баллов</span>
                            <div className={styles.scoreRow}>
                              <strong className={styles.scoreNumber}>{number(competition.awarded_points)}</strong>
                              <span className={styles.scoreUnitLabel}>pts</span>
                            </div>
                            <div className={styles.overviewProgressRow}>
                              <div className={styles.overviewProgressTrack}>
                                <div
                                  className={styles.overviewProgressBar}
                                  style={{
                                    transform: `scaleX(${Math.min(100, Math.max(0, competition.completion_percent || 0)) / 100})`,
                                  }}
                                />
                              </div>
                              <span className={styles.scoreProgressText}>
                                {competition.completion_percent}%
                              </span>
                            </div>
                          </div>
                        </div>
                      )}

                      {/* Дочерние вкладки: Участники, Задания, Лидерборд, Pending */}
                      {tab !== 'overview' && (
                        <DetailPanel
                          tab={tab}
                          competition={competition}
                          data={details[tab]?.[competition.id]}
                          loading={detailLoading === `${tab}-${competition.id}`}
                          users={users}
                          userMap={userMap}
                          statuses={statuses}
                          participantSearch={participantSearch}
                          setParticipantSearch={setParticipantSearch}
                          submitting={submitting}
                          onToggleParticipant={toggleParticipant}
                          onConfirm={confirmTask}
                          onRemoveTask={(compId, task) => setConfirmDeleteTaskData({ competitionId: compId, task })}
                          onAddTask={() => void openTaskComposer(competition.id)}
                        />
                      )}
                    </div>
                  )}
                </article>
              );
            })
          )}
        </div>

        {/* Пагинация */}
        {!loading && filtered.length > PAGE_SIZE && (
          <footer className={styles.paginationFooter}>
            <span className={styles.paginationInfo}>
              Показано {(safePage - 1) * PAGE_SIZE + 1}–{Math.min(safePage * PAGE_SIZE, filtered.length)} из{' '}
              {filtered.length}
            </span>
            <div className={styles.paginationControls}>
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setParam('page', String(safePage - 1))}
                aria-label="Предыдущая страница"
                className={styles.pageNavBtn}
              >
                <ChevronIcon direction="left" size={16} />
              </button>
              <span className={styles.pageIndicator}>
                {safePage} / {pageCount}
              </span>
              <button
                type="button"
                disabled={safePage >= pageCount}
                onClick={() => setParam('page', String(safePage + 1))}
                aria-label="Следующая страница"
                className={styles.pageNavBtn}
              >
                <ChevronIcon direction="right" size={16} />
              </button>
            </div>
          </footer>
        )}
      </section>

      {/* Модальное окно создания / редактирования соревнования */}
      {dialog && (
        <Dialog
          title={dialog.type === 'create' ? 'Создать соревнование' : `Редактировать «${dialog.competition.title}»`}
          onClose={() => setDialog(null)}
          wide={dialog.type === 'create'}
        >
          <CompetitionForm
            draft={draft}
            setDraft={setDraft}
            isCreate={dialog.type === 'create'}
            users={users}
            tags={tags}
            selectedUsers={draftParticipants}
            setSelectedUsers={setDraftParticipants}
            tasks={draftTasks}
            setTasks={setDraftTasks}
            submitting={submitting}
            onSubmit={submitCompetition}
            onCancel={() => setDialog(null)}
          />
        </Dialog>
      )}

      {/* Модальное окно создания отдельной задачи */}
      {taskComposer && (
        <Dialog title="Добавить задачу в соревнование" onClose={() => setTaskComposer(null)}>
          <TaskComposer
            value={taskComposer}
            setValue={setTaskComposer}
            users={(details.participants[taskComposer.competitionId] || []).map((entry) => entry.user)}
            tags={tags}
            competition={overview.items.find((item) => item.id === taskComposer.competitionId)}
            submitting={submitting}
            onSubmit={submitNewTask}
          />
        </Dialog>
      )}

      {/* Диалог подтверждения удаления соревнования */}
      <ConfirmDialog
        open={Boolean(confirmDeleteComp)}
        title="Удаление соревнования"
        message={
          confirmDeleteComp
            ? `Вы уверены, что хотите удалить соревнование «${confirmDeleteComp.title}»?\nВсе назначенные задачи будут аннулированы, а участники исключены. Это действие нельзя отменить.`
            : ''
        }
        confirmLabel="Удалить соревнование"
        cancelLabel="Отмена"
        danger
        onConfirm={executeRemoveCompetition}
        onCancel={() => setConfirmDeleteComp(null)}
      />

      {/* Диалог подтверждения удаления задачи */}
      <ConfirmDialog
        open={Boolean(confirmDeleteTaskData)}
        title="Удаление задачи"
        message={
          confirmDeleteTaskData
            ? `Удалить задачу «${confirmDeleteTaskData.task.title}»?\nНазначенные баллы за неё не будут начислены. Действие необратимо.`
            : ''
        }
        confirmLabel="Удалить задачу"
        cancelLabel="Отмена"
        danger
        onConfirm={executeRemoveTask}
        onCancel={() => setConfirmDeleteTaskData(null)}
      />
    </main>
  );
}

function DetailPanel({
  tab,
  competition,
  data,
  loading,
  users,
  userMap,
  statuses,
  participantSearch,
  setParticipantSearch,
  submitting,
  onToggleParticipant,
  onConfirm,
  onRemoveTask,
  onAddTask,
}) {
  const [subTab, setSubTab] = useState('assigned');

  if (loading || !data) {
    return (
      <div className={styles.detailLoading}>
        <span className={styles.spinner} />
        <span>Загрузка подробностей соревнования…</span>
      </div>
    );
  }

  if (tab === 'participants') {
    const assigned = new Set(data.map((item) => item.user_id));
    const allMatching = users.filter((item) =>
      `${item.first_name} ${item.last_name} ${item.email}`
        .toLocaleLowerCase('ru-RU')
        .includes(participantSearch.toLocaleLowerCase('ru-RU'))
    );
    const assignedMembers = allMatching.filter((item) => assigned.has(item.id));
    const availableMembers = allMatching.filter((item) => !assigned.has(item.id));
    const list = subTab === 'assigned' ? assignedMembers : availableMembers;

    return (
      <div className={styles.participantsPanel}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px', flexWrap: 'wrap' }}>
          <div className={styles.participantSubTabs} role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={subTab === 'assigned'}
              className={`${styles.participantSubTabBtn} ${subTab === 'assigned' ? styles.participantSubTabBtnActive : ''}`}
              onClick={() => setSubTab('assigned')}
            >
              <span>В турнире</span>
              <span className={styles.participantSubTabCount}>{data.length}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={subTab === 'available'}
              className={`${styles.participantSubTabBtn} ${subTab === 'available' ? styles.participantSubTabBtnActive : ''}`}
              onClick={() => setSubTab('available')}
            >
              <span>Добавить участников</span>
              <span className={styles.participantSubTabCount}>{Math.max(0, users.length - data.length)}</span>
            </button>
          </div>

          <div className={styles.participantSearchBox}>
            <SearchIcon size={16} />
            <input
              value={participantSearch}
              onChange={(event) => setParticipantSearch(event.target.value)}
              placeholder="Поиск сотрудников по имени или email…"
              className={styles.participantSearchInput}
            />
          </div>
        </div>

        {list.length === 0 ? (
          <EmptyDetail
            text={
              subTab === 'assigned'
                ? (participantSearch ? 'Участники с таким именем или email не найдены' : 'В турнире пока нет добавленных участников. Перейдите во вкладку «Добавить участников».')
                : (participantSearch ? 'Сотрудники не найдены' : 'Все доступные сотрудники уже включены в турнир')
            }
          />
        ) : (
          <div className={styles.rosterWrapper}>
            <div className={styles.rosterHeader}>
              <span>Сотрудник</span>
              <span>Email</span>
              <span style={{ textAlign: 'right' }}>Действие</span>
            </div>
            <div className={styles.rosterList}>
              {list.map((item) => {
                const isAssigned = assigned.has(item.id);
                const initials = `${item.first_name?.[0] || ''}${item.last_name?.[0] || ''}`.toUpperCase();
                return (
                  <div key={item.id} className={styles.rosterRow}>
                    <div className={styles.rosterUserCol}>
                      <span className={styles.memberAvatar}>{initials || '??'}</span>
                      <div className={styles.memberInfo}>
                        <strong>
                          {item.first_name} {item.last_name}
                        </strong>
                        <small className={styles.memberEmailMobile}>{item.email}</small>
                      </div>
                    </div>
                    <div className={styles.rosterEmailCol}>
                      <span>{item.email}</span>
                    </div>
                    <div className={styles.rosterActionCol}>
                      <button
                        type="button"
                        disabled={submitting}
                        className={isAssigned ? styles.btnRemoveParticipant : styles.btnAddParticipant}
                        onClick={() => onToggleParticipant(competition.id, item.id, isAssigned)}
                      >
                        {isAssigned ? 'Исключить' : 'Добавить'}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    );
  }

  if (tab === 'leaderboard') {
    return (
      <div className={styles.leaderboardList}>
        {data.length ? (
          data.map((item, index) => {
            const rank = index + 1;
            return (
              <div key={`${item.first_name}-${item.last_name}-${index}`} className={styles.leaderboardRow}>
                <span
                  className={`${styles.rankBadge} ${
                    rank === 1
                      ? styles.rankGold
                      : rank === 2
                        ? styles.rankSilver
                        : rank === 3
                          ? styles.rankBronze
                          : ''
                  }`}
                >
                  {rank}
                </span>
                <div className={styles.leaderboardUserCol}>
                  <strong>
                    {item.first_name} {item.last_name}
                  </strong>
                  <small>Участник турнира</small>
                </div>
                <em className={styles.leaderboardScore}>{number(item.score)} баллов</em>
              </div>
            );
          })
        ) : (
          <EmptyDetail text="В таблице лидеров пока нет зафиксированных результатов" />
        )}
      </div>
    );
  }

  if (tab === 'pending') {
    return (
      <TaskList
        data={data}
        pending
        competition={competition}
        userMap={userMap}
        statuses={statuses}
        submitting={submitting}
        onConfirm={onConfirm}
        onRemoveTask={onRemoveTask}
      />
    );
  }

  return (
    <>
      <div className={styles.detailActionsBar}>
        <span className={styles.taskCountMeta}>
          {data.length ? `Всего заданий: ${data.length}` : 'Заданий в соревновании пока нет'}
        </span>
        <button type="button" className={styles.btnSecondarySm} onClick={onAddTask}>
          <PlusIcon size={14} />
          <span>Добавить задачу</span>
        </button>
      </div>
      <TaskList
        data={data}
        competition={competition}
        userMap={userMap}
        statuses={statuses}
        submitting={submitting}
        onRemoveTask={onRemoveTask}
      />
    </>
  );
}

function TaskList({
  data,
  pending = false,
  competition,
  userMap,
  statuses,
  submitting,
  onConfirm,
  onRemoveTask,
}) {
  const statusMap = Object.fromEntries(statuses.map((item) => [item.id, item.name]));
  if (!data.length) {
    return (
      <EmptyDetail
        text={pending ? 'Нет заданий, ожидающих подтверждения' : 'В этом соревновании пока нет созданных заданий'}
      />
    );
  }

  return (
    <div className={styles.taskTableWrapper}>
      <div className={styles.taskTableHeader}>
        <span>Исполнитель</span>
        <span>Название задания</span>
        <span>Срок сдачи</span>
        <span>Статус</span>
        <span className={styles.alignRight}>Действия</span>
      </div>
      {data.map((task) => {
        const taskUser = userMap[task.user_id];
        return (
          <div key={task.id} className={styles.taskTableRow}>
            <div>
              <strong className={styles.taskUserTitle}>
                {taskUser ? `${taskUser.first_name} ${taskUser.last_name}` : `Пользователь #${task.user_id}`}
              </strong>
              <small className={styles.taskUserEmail}>{taskUser?.email || ''}</small>
            </div>
            <div>
              <Link className={`${styles.taskTitle} ${styles.taskLink}`} to={taskPath(task.id)}>{task.title}</Link>
              <small className={styles.taskPoints}>{task.estimated_points || 0} баллов</small>
            </div>
            <span className={styles.taskDueDate}>{formatDateTime(task.due_date)}</span>
            <span className={styles.taskStatusBadge}>{statusMap[task.status_id] || 'Не указан'}</span>
            <div className={styles.taskActionsCol}>
              {pending && (
                <button
                  type="button"
                  className={styles.btnConfirmTask}
                  disabled={submitting}
                  onClick={() => onConfirm(competition.id, task.id)}
                  title="Подтвердить выполнение задания и начислить баллы"
                >
                  <CheckIcon size={14} />
                  <span>Подтвердить</span>
                </button>
              )}
              <button
                type="button"
                className={styles.btnDeleteTask}
                disabled={submitting}
                onClick={() => onRemoveTask(competition.id, task)}
                aria-label="Удалить задачу"
                title="Удалить задачу"
              >
                <TrashIcon size={14} />
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function EmptyDetail({ text }) {
  return (
    <div className={styles.emptyDetail}>
      <TrophyIcon size={24} />
      <span>{text}</span>
    </div>
  );
}

function TaskAssessmentFields({ task, update, submitting }) {
  const api = useApi();
  const [error, setError] = useState('');
  const analysis = task.assessment?.analysis;
  const changedPoints = analysis && Number(task.points) !== analysis.estimated_points;
  const busy = submitting || task.assessing;

  const changeText = (field, value) => {
    setError('');
    update({ [field]: value, assessment: null, points: '', adjustmentReason: '' });
  };

  const assess = async () => {
    setError('');
    update({ assessing: true });
    try {
      const assessment = await api.post('/manager/tasks/assessment', {
        title: task.title.trim(), description: task.description.trim(),
      });
      update({ assessment, points: String(assessment.analysis.estimated_points), adjustmentReason: '' });
    } catch (requestError) {
      setError(requestError.message || 'Не удалось оценить задачу');
    } finally {
      update({ assessing: false });
    }
  };

  return (
    <div className={styles.taskAssessment}>
      <label className={styles.fieldFull}>
        <span>Название задачи *</span>
        <input
          value={task.title}
          onChange={(event) => changeText('title', event.target.value)}
          disabled={busy}
          maxLength={255}
          className={styles.formTextInput}
        />
      </label>
      <label className={styles.fieldFull}>
        <span>Описание задачи *</span>
        <textarea
          value={task.description}
          onChange={(event) => changeText('description', event.target.value)}
          disabled={busy}
          maxLength={10000}
          className={`${styles.formTextInput} ${styles.taskDescription}`}
          rows={3}
        />
      </label>
      <button
        type="button"
        className={styles.btnSecondary}
        disabled={busy || !task.title.trim() || !task.description.trim()}
        onClick={assess}
      >
        {task.assessing ? 'Оцениваем…' : analysis ? 'Оценить заново' : 'Оценить задачу'}
      </button>
      {error && <p role="alert" className={styles.taskAssessmentError}>{error}</p>}
      {analysis && (
        <>
          {analysis.breakdown ? <TaskComplexity analysis={analysis} /> : <p>{analysis.explanation}</p>}
          <label className={`${styles.fieldFull} ${styles.taskPointsField}`}>
            <span>Баллы за задачу</span>
            <input
              type="number"
              min="1"
              max="100"
              step="1"
              required
              value={task.points}
              onChange={(event) => update({ points: event.target.value })}
              disabled={busy}
              className={styles.formTextInput}
            />
          </label>
          {changedPoints && (
            <label className={styles.fieldFull}>
              <span>Причина корректировки баллов *</span>
              <textarea
                required
                maxLength={1000}
                value={task.adjustmentReason}
                onChange={(event) => update({ adjustmentReason: event.target.value })}
                disabled={busy}
                className={`${styles.formTextInput} ${styles.taskDescription}`}
                rows={2}
              />
            </label>
          )}
        </>
      )}
    </div>
  );
}

function TaskTags({ tags, selected, onChange }) {
  if (!tags.length) return null;

  return (
    <fieldset className={styles.taskOptions}>
      <legend>Теги ({selected.length} выбрано)</legend>
      <div className={styles.miniTagsWrap}>
        {tags.map((tag) => (
          <label key={tag.id} className={styles.miniCheckTag}>
            <input
              type="checkbox"
              checked={selected.includes(tag.id)}
              onChange={() => onChange(selected.includes(tag.id)
                ? selected.filter((id) => id !== tag.id)
                : [...selected, tag.id])}
            />
            <span>{tag.name}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function CompetitionForm({
  draft,
  setDraft,
  isCreate,
  users,
  tags,
  selectedUsers,
  setSelectedUsers,
  tasks,
  setTasks,
  submitting,
  onSubmit,
  onCancel,
}) {
  const toggle = (list, value) =>
    list.includes(value) ? list.filter((item) => item !== value) : [...list, value];

  const updateTask = (draftId, patchValue) =>
    setTasks((current) =>
      current.map((task) => (task.draftId === draftId ? { ...task, ...patchValue } : task))
    );

  return (
    <form className={styles.dialogForm} onSubmit={onSubmit}>
      <div className={styles.formGridRow}>
        <label className={styles.fieldFull}>
          <span>Название соревнования *</span>
          <input
            value={draft.title}
            onChange={(event) => setDraft({ ...draft, title: event.target.value })}
            placeholder="Например: Квартальный хакатон разработки"
            required
            className={styles.formTextInput}
          />
        </label>
        <label>
          <span>Дата начала *</span>
          <input
            type="datetime-local"
            value={draft.start_date}
            onChange={(event) => setDraft({ ...draft, start_date: event.target.value })}
            required
            className={styles.formTextInput}
          />
        </label>
        <label>
          <span>Дата окончания *</span>
          <input
            type="datetime-local"
            min={draft.start_date}
            value={draft.end_date}
            onChange={(event) => setDraft({ ...draft, end_date: event.target.value })}
            required
            className={styles.formTextInput}
          />
        </label>
      </div>

      {isCreate && (
        <>
          <fieldset className={styles.dialogFieldset}>
            <legend className={styles.dialogLegend}>
              <span>Участники</span>
              <small className={styles.legendCountPill}>{selectedUsers.length} выбрано</small>
            </legend>
            <div className={styles.membersChoiceGrid}>
              {users.map((item) => (
                <label key={item.id} className={styles.memberCheckLabel}>
                  <input
                    type="checkbox"
                    checked={selectedUsers.includes(item.id)}
                    onChange={() => {
                      const nextUsers = toggle(selectedUsers, item.id);
                      setSelectedUsers(nextUsers);
                      if (!nextUsers.includes(item.id)) {
                        setTasks((prevTasks) =>
                          prevTasks.map((t) => ({
                            ...t,
                            user_ids: t.user_ids.filter((uid) => uid !== item.id),
                          }))
                        );
                      }
                    }}
                  />
                  <span>
                    <strong>
                      {item.first_name} {item.last_name}
                    </strong>
                    <small>{item.email}</small>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset className={styles.dialogFieldset}>
            <legend className={styles.dialogLegend}>
              <span>Стартовые задания</span>
              <button
                type="button"
                className={styles.btnAddTaskDraft}
                onClick={() => setTasks((current) => [...current, createTaskDraft()])}
              >
                <PlusIcon size={12} />
                <span>Добавить задание</span>
              </button>
            </legend>
            <div className={styles.tasksDraftList}>
              {tasks.map((task, index) => (
                <div className={styles.taskDraftItem} key={task.draftId}>
                  <div className={styles.taskDraftItemHeader}>
                    <strong>Задание #{index + 1}</strong>
                    {tasks.length > 1 && (
                      <button
                        type="button"
                        onClick={() => setTasks((current) => current.filter((item) => item.draftId !== task.draftId))}
                        aria-label="Удалить черновик"
                        className={styles.btnDeleteDraft}
                      >
                        <CloseIcon size={14} />
                      </button>
                    )}
                  </div>
                  <TaskAssessmentFields
                    task={task}
                    update={(patchValue) => updateTask(task.draftId, patchValue)}
                    submitting={submitting}
                  />
                  <TaskTags
                    tags={tags}
                    selected={task.tag_ids}
                    onChange={(tag_ids) => updateTask(task.draftId, { tag_ids })}
                  />
                  <label className={styles.fieldFull}>
                    <span>Дата выполнения *</span>
                    <input
                      type="datetime-local"
                      min={draft.start_date}
                      max={draft.end_date}
                      value={task.due_date}
                      onChange={(event) => updateTask(task.draftId, { due_date: event.target.value })}
                      className={styles.formTextInput}
                    />
                  </label>

                  <fieldset className={styles.taskOptions}>
                    <legend>Исполнители * ({task.user_ids.length} выбрано)</legend>
                    <div className={styles.miniTagsWrap}>
                      {users
                        .filter((item) => selectedUsers.includes(item.id))
                        .map((item) => (
                          <label key={item.id} className={styles.miniCheckTag}>
                            <input
                              type="checkbox"
                              checked={task.user_ids.includes(item.id)}
                              onChange={() =>
                                updateTask(task.draftId, { user_ids: toggle(task.user_ids, item.id) })
                              }
                            />
                            <span>
                              {item.first_name} {item.last_name}
                            </span>
                          </label>
                        ))}
                    </div>
                  </fieldset>
                </div>
              ))}
            </div>
          </fieldset>
        </>
      )}

      <footer className={styles.dialogFooter}>
        <button type="button" onClick={onCancel} className={styles.btnSecondary}>
          Отмена
        </button>
        <button type="submit" className={styles.btnPrimary} disabled={submitting}>
          {submitting ? 'Сохранение…' : 'Сохранить'}
        </button>
      </footer>
    </form>
  );
}

function TaskComposer({ value, setValue, users, tags, competition, submitting, onSubmit }) {
  const toggle = (list, id) => (list.includes(id) ? list.filter((item) => item !== id) : [...list, id]);
  const update = (patchValue) => setValue((current) => (
    current?.draftId === value.draftId ? { ...current, ...patchValue } : current
  ));

  return (
    <form className={styles.dialogForm} onSubmit={onSubmit}>
      <TaskAssessmentFields task={value} update={update} submitting={submitting} />
      <TaskTags tags={tags} selected={value.tag_ids} onChange={(tag_ids) => update({ tag_ids })} />

      <label className={styles.fieldFull}>
        <span>Дата выполнения *</span>
        <input
          type="datetime-local"
          min={toInputDate(competition?.start_date)}
          max={toInputDate(competition?.end_date)}
          value={value.due_date}
          onChange={(event) => update({ due_date: event.target.value })}
          required
          className={styles.formTextInput}
        />
      </label>

      <fieldset className={styles.taskOptions}>
        <legend>Исполнители * ({value.user_ids.length} выбрано)</legend>
        <div className={styles.membersChoiceGrid}>
          {users.map((item) => (
            <label key={item.id} className={styles.memberCheckLabel}>
              <input
                type="checkbox"
                checked={value.user_ids.includes(item.id)}
                onChange={() => update({ user_ids: toggle(value.user_ids, item.id) })}
              />
              <span>
                <strong>
                  {item.first_name} {item.last_name}
                </strong>
                <small>{item.email}</small>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <footer className={styles.dialogFooter}>
        <button type="submit" className={styles.btnPrimary} disabled={submitting}>
          {submitting ? 'Создание задачи…' : 'Создать задачу'}
        </button>
      </footer>
    </form>
  );
}
