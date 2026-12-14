import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import {
  buildCalendarGrid,
  competitionProgress,
  competitionState,
  countdownParts,
  filterDashboardTasks,
  leaderboardPath,
  localDateKey,
  padNumber,
  pluralizeWord,
  taskPath,
  taskDate,
} from '../utils/dashboard.js';
import { getCalendarStatusStyle, normalizeTaskStatusCode } from '../utils/taskStatusSemantics.js';
import { CheckIcon, ChevronIcon, CloseIcon, StarIcon, TrophyIcon, UsersIcon } from './DashboardIcons.jsx';
import styles from '../styles/UserDashboard.module.css';

const fullDateFormatter = new Intl.DateTimeFormat('ru-RU', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
const shortDateFormatter = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' });
const numberFormatter = new Intl.NumberFormat('ru-RU');
const weekdays = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];

const statusLabels = { active: 'Активно', upcoming: 'Предстоящее', finished: 'Завершено', unknown: 'Даты не указаны' };

const formatDate = (value) => value ? shortDateFormatter.format(new Date(value)) : 'Дата не указана';
const formatTime = (value) => value ? new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' }).format(new Date(value)) : '—';

function MetricCard({ icon, label, value, loading, error }) {
  return (
    <section className={styles.metricCard} aria-label={label}>
      <span className={`${styles.metricIcon} ${styles[`metricIcon${icon}`]}`}>
        {icon === 'Star' ? <StarIcon size={29} /> : icon === 'Trophy' ? <TrophyIcon size={29} /> : <UsersIcon size={29} />}
      </span>
      <div className={styles.metricCopy}>
        <span>{label}</span>
        {loading ? <span className={styles.skeletonValue} aria-label="Загрузка" /> : error ? <strong title={error}>—</strong> : <strong>{value == null ? '—' : numberFormatter.format(value)}</strong>}
      </div>
    </section>
  );
}

function CompetitionArtwork() {
  return (
    <div className={styles.competitionArtwork} aria-hidden="true">
      <svg viewBox="0 0 96 96">
        <defs><linearGradient id="sky" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#ffd2c1"/><stop offset="1" stopColor="#fff1df"/></linearGradient></defs>
        <circle cx="48" cy="48" r="44" fill="url(#sky)"/>
        <path d="M10 76 35 45l13 17 10-28 29 42Z" fill="#403b72"/><path d="m31 76 17-14 11 14Z" fill="#585381"/><path d="M58 34V17" stroke="#3a315e" strokeWidth="3"/><path d="M59 18h17l-5 5 5 5H59Z" fill="#ee4a2d"/>
      </svg>
    </div>
  );
}

function Countdown({ endDate, state }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    setNow(new Date());
    if (!endDate || state === 'finished') return undefined;
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, [endDate, state]);

  const parts = countdownParts(endDate, now);
  if (!parts) return <p className={styles.countdownEmpty}>Дата окончания не указана</p>;
  if (state === 'finished' || parts.expired) return <p className={styles.countdownEmpty}>Соревнование завершено</p>;
  return (
    <div className={styles.countdown} aria-live="polite">
      <span className={styles.countdownTitle}>{state === 'upcoming' ? 'До начала' : 'До окончания'}</span>
      <div className={styles.countdownValues}>
        {[
          [parts.days, pluralizeWord(parts.days, ['день', 'дня', 'дней']), 'd'],
          [parts.hours, pluralizeWord(parts.hours, ['час', 'часа', 'часов']), 'h'],
          [parts.minutes, pluralizeWord(parts.minutes, ['минута', 'минуты', 'минут']), 'm'],
          [parts.seconds, pluralizeWord(parts.seconds, ['секунда', 'секунды', 'секунд']), 's'],
        ].map(([value, label, key]) => <div key={key}><strong>{padNumber(value)}</strong><span>{label}</span></div>)}
      </div>
    </div>
  );
}

function TaskPanel({
  date,
  task,
  dayTasks,
  statuses,
  competitions,
  hasActiveFilters,
  onResetFilters,
  onSelect,
  onClose,
  onOpen,
  onComplete,
  isCompleting,
  panelError,
}) {
  const status = statuses.get(String(task?.status_id));
  const taskCompetition = task?.competition_id != null ? competitions.get(String(task.competition_id)) : null;
  const points = task?.estimated_points;
  const hasPoints = Number.isFinite(points);
  const statusCode = normalizeTaskStatusCode(status?.code);
  const isPending = statusCode === 'hold done';
  const isCompleted = statusCode === 'done';
  const isWasted = statusCode === 'wasted';
  const statusStyle = getCalendarStatusStyle(statusCode);
  const statusCssVariables = {
    '--status-bg': statusStyle.background,
    '--status-dark-bg': statusStyle.darkBackground,
    '--status-text': statusStyle.text,
    '--status-dark-text': statusStyle.darkText,
    '--status-dot': statusStyle.dot,
  };

  return (
    <aside className={styles.taskPanel} aria-label="Задачи выбранного дня">
      <div className={styles.panelHeader}>
        <div>
          <h2>{date ? `Задания на ${new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long' }).format(date)}` : 'Задания'}</h2>
          {date && <p>{fullDateFormatter.format(date)}</p>}
        </div>
        <button className={styles.iconButtonBare} onClick={onClose} aria-label="Закрыть панель"><CloseIcon size={21}/></button>
      </div>

      {!dayTasks.length ? (
        <div className={styles.emptyPanel}>
          <span>{hasActiveFilters ? 'По выбранным фильтрам заданий нет' : 'На этот день заданий нет'}</span>
          <p>{hasActiveFilters ? 'Измените параметры фильтра или выберите другую дату в календаре.' : 'Выберите другую дату в календаре.'}</p>
          {hasActiveFilters && (
            <button type="button" className={styles.resetFiltersButton} onClick={onResetFilters}>
              Сбросить фильтры
            </button>
          )}
        </div>
      ) : (
        <>
          <article className={styles.taskDetails}>
            <button className={styles.taskTitleButton} onClick={() => onOpen(task.id)} title="Открыть подробности задания">
              <span className={styles.taskDot} style={statusCssVariables} />
              <strong>{task.title}</strong>
              <ChevronIcon size={18}/>
            </button>
            {task.description && <p className={styles.taskDescription}>{task.description}</p>}
            <div className={hasPoints ? styles.taskMetadataWithPoints : styles.taskMetadata}>
              <dl>
                <div><dt>Статус</dt><dd><span className={styles.statusChip} style={statusCssVariables}>{status?.name || 'Не указан'}</span></dd></div>
                <div><dt>Соревнование</dt><dd>{taskCompetition?.title || 'Вне соревнования'}</dd></div>
                <div><dt>Срок выполнения</dt><dd>{task.due_date ? `${formatDate(task.due_date)}, ${formatTime(task.due_date)}` : 'Не указан'}</dd></div>
                <div><dt>Тип</dt><dd>{task.tags?.length ? task.tags.map((t) => t.name).join(', ') : 'Индивидуальное задание'}</dd></div>
              </dl>
              {hasPoints && (
                <span className={styles.taskPoints} title="Оценка задачи">
                  {numberFormatter.format(points)} {pluralizeWord(points, ['балл', 'балла', 'баллов'])}
                </span>
              )}
            </div>

            {isPending ? (
              <button type="button" className={`${styles.primaryButton} ${styles.pendingStateButton}`} disabled>
                <CheckIcon size={17} />
                <span>Задача ожидает подтверждения</span>
              </button>
            ) : isCompleted ? (
              <button type="button" className={`${styles.primaryButton} ${styles.doneStateButton}`} disabled>
                <CheckIcon size={17} />
                <span>Задача выполнена</span>
              </button>
            ) : isWasted ? (
              <button type="button" className={`${styles.primaryButton} ${styles.pendingStateButton}`} disabled>
                <span>Срок выполнения истёк</span>
              </button>
            ) : (
              <button
                type="button"
                className={styles.primaryButton}
                disabled={isCompleting}
                onClick={() => onComplete?.(task)}
              >
                <CheckIcon size={17} />
                <span>{isCompleting ? 'Отправка...' : 'Отметить как выполненное'}</span>
              </button>
            )}

            {panelError && (
              <div className={styles.panelAlertError} role="alert">
                <span>{panelError}</span>
              </div>
            )}
          </article>
          {dayTasks.length > 1 && (
            <div className={styles.otherTasks}>
              <h3>Другие задания на этот день</h3>
              {dayTasks.filter((item) => item.id !== task.id).map((item) => {
                const itemStatus = statuses.get(String(item.status_id));
                const itemStatusStyle = getCalendarStatusStyle(itemStatus?.code);
                const itemComp = item.competition_id != null ? competitions.get(String(item.competition_id)) : null;
                return (
                  <button key={item.id} onClick={() => onSelect(item.id)}>
                    <span className={styles.otherDot} style={{ '--status-dot': itemStatusStyle.dot }}/>
                    <span>
                      <strong>{item.title}</strong>
                      <small>{formatTime(item.due_date)} · {itemComp?.title || 'Вне соревнования'}</small>
                    </span>
                    <ChevronIcon size={18}/>
                  </button>
                );
              })}
            </div>
          )}
        </>
      )}
    </aside>
  );
}

export default function UserDashboard() {
  const api = useApi();
  const { user, isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const requestRef = useRef(0);
  const today = useMemo(() => new Date(), []);
  const [month, setMonth] = useState(() => new Date(today.getFullYear(), today.getMonth(), 1));
  const [competitions, setCompetitions] = useState([]);
  const [selectedCompetitionId, setSelectedCompetitionId] = useState('');
  const [tasks, setTasks] = useState([]);
  const [statuses, setStatuses] = useState([]);
  const [leaderboard, setLeaderboard] = useState([]);
  const [competitionFilter, setCompetitionFilter] = useState('all');
  const [filter, setFilter] = useState('all');
  const [tagFilter, setTagFilter] = useState('all');
  const [selectedDateKey, setSelectedDateKey] = useState(() => localDateKey(today));
  const [selectedTaskId, setSelectedTaskId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [statsLoading, setStatsLoading] = useState(false);
  const [error, setError] = useState('');
  const [completingTaskId, setCompletingTaskId] = useState(null);
  const [panelError, setPanelError] = useState('');

  useEffect(() => {
    if (!isAuthenticated) navigate('/login', { replace: true });
  }, [isAuthenticated, navigate]);

  useEffect(() => {
    document.title = 'Главная | Геймификация';
    let active = true;
    const load = async () => {
      try {
        setLoading(true); setError('');
        const [me, competitionData, taskData, statusData] = await Promise.all([
          api.get('/users/me'), api.get('/users/me/competitions'), api.get('/tasks'), api.get('/task-statuses'),
        ]);
        if (!active) return;
        const normalizedCompetitions = Array.isArray(competitionData) ? competitionData : [];
        setCompetitions(normalizedCompetitions);
        setTasks(Array.isArray(taskData) ? taskData : []);
        setStatuses(Array.isArray(statusData) ? statusData : []);
        const initial = me?.current_competition_id || normalizedCompetitions[0]?.id || '';
        setSelectedCompetitionId(initial);
      } catch (loadError) {
        if (active) setError(loadError.message || 'Не удалось загрузить данные страницы');
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selectedCompetitionId) { setLeaderboard([]); return; }
    const requestId = ++requestRef.current;
    setStatsLoading(true);
    api.get(`/leaderboard/${selectedCompetitionId}`)
      .then((data) => { if (requestId === requestRef.current) setLeaderboard(Array.isArray(data) ? [...data].sort((a, b) => Number(b.score) - Number(a.score)) : []); })
      .catch((loadError) => { if (requestId === requestRef.current) { setLeaderboard([]); setError(loadError.message || 'Не удалось загрузить рейтинг'); } })
      .finally(() => { if (requestId === requestRef.current) setStatsLoading(false); });
  }, [selectedCompetitionId]);

  const competition = competitions.find((item) => Number(item.id) === Number(selectedCompetitionId)) || null;
  const competitionMap = useMemo(
    () => new Map(competitions.map((item) => [String(item.id), item])),
    [competitions],
  );
  const statusMap = useMemo(() => new Map(statuses.map((status) => [String(status.id), status])), [statuses]);
  const availableTags = useMemo(() => {
    const byId = new Map();
    for (const task of tasks || []) {
      for (const tag of task.tags || []) {
        if (tag?.id != null && !byId.has(String(tag.id))) {
          byId.set(String(tag.id), tag);
        }
      }
    }
    return [...byId.values()].sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'ru'));
  }, [tasks]);
  const hasPersonalTasks = useMemo(() => (tasks || []).some((task) => task.competition_id == null), [tasks]);
  const hasActiveFilters = competitionFilter !== 'all' || filter !== 'all' || tagFilter !== 'all';
  const resetCalendarFilters = () => {
    setCompetitionFilter('all');
    setFilter('all');
    setTagFilter('all');
  };
  const filteredTasks = useMemo(
    () => filterDashboardTasks(tasks, { competitionFilter, statusFilter: filter, tagFilter }),
    [tasks, competitionFilter, filter, tagFilter],
  );
  const tasksByDate = useMemo(() => filteredTasks.reduce((result, task) => {
    const key = taskDate(task); if (!key) return result;
    if (!result[key]) result[key] = [];
    result[key].push(task);
    result[key].sort((a, b) => new Date(a.due_date || 0) - new Date(b.due_date || 0));
    return result;
  }, {}), [filteredTasks]);
  const grid = useMemo(() => buildCalendarGrid(month), [month]);
  const selectedDate = selectedDateKey ? grid.find((cell) => cell.key === selectedDateKey)?.date || new Date(`${selectedDateKey}T00:00:00`) : null;
  const dayTasks = selectedDateKey ? (tasksByDate[selectedDateKey] || []) : [];
  const selectedTask = dayTasks.find((task) => task.id === selectedTaskId) || dayTasks[0] || null;

  useEffect(() => { setSelectedTaskId(dayTasks[0]?.id || null); }, [selectedDateKey, competitionFilter, filter, tagFilter]);

  useEffect(() => {
    setPanelError('');
  }, [selectedTaskId, selectedDateKey]);

  const handleCompleteTask = async (taskToComplete) => {
    if (!taskToComplete?.id) return;
    setCompletingTaskId(taskToComplete.id);
    setPanelError('');
    try {
      const taskCompetition =
        taskToComplete.competition_id != null ? competitionMap.get(String(taskToComplete.competition_id)) : null;
      if (taskToComplete.competition_id != null && taskCompetition?.start_date) {
        const startDate = new Date(taskCompetition.start_date);
        if (new Date() < startDate) {
          const formattedDate = new Intl.DateTimeFormat('ru-RU', {
            day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit'
          }).format(startDate);
          throw new Error(`Нельзя пометить задачу выполненной до начала соревнования. Соревнование начинается ${formattedDate}`);
        }
      }

      const holdStatus = statuses.find((s) => normalizeTaskStatusCode(s.code) === 'hold done');
      const doneStatus = statuses.find((s) => normalizeTaskStatusCode(s.code) === 'done');
      const targetStatus = holdStatus || doneStatus;
      if (!targetStatus) {
        throw new Error('Статус "Ожидает подтверждения" не найден в системе');
      }

      await api.put(`/tasks/${taskToComplete.id}`, {
        status_id: targetStatus.id,
        completed_at: new Date().toISOString(),
      });

      const updatedTasks = await api.get('/tasks');
      setTasks(Array.isArray(updatedTasks) ? updatedTasks : []);
    } catch (err) {
      setPanelError(err.message || 'Не удалось отправить задачу на подтверждение');
    } finally {
      setCompletingTaskId(null);
    }
  };

  const myIndex = leaderboard.findIndex((entry) =>
    entry.user_id != null && user?.id != null
      ? Number(entry.user_id) === Number(user.id)
      : entry.first_name === user?.first_name && entry.last_name === user?.last_name
  );
  const myScore = myIndex >= 0 ? Number(leaderboard[myIndex].score) : null;
  const state = competitionState(competition);
  const progress = competitionProgress(competition);
  const monthLabel = `${new Intl.DateTimeFormat('ru-RU', { month: 'long' }).format(month)} ${month.getFullYear()}`.replace(/^./, (letter) => letter.toUpperCase());

  if (!isAuthenticated) return null;

  return (
    <main className={styles.page}>
      <header className={styles.hero}>
        <div><h1 className="platform-page-title">Добро пожаловать, {user?.first_name || user?.username || 'пользователь'}!</h1></div>
      </header>

      {error && <div className={styles.errorBanner} role="alert"><span>{error}</span><button onClick={() => window.location.reload()}>Повторить</button></div>}

      <section className={styles.competitionCard}>
        <div className={styles.competitionHeading}>
          <h2>Мои соревнования</h2>
          <select aria-label="Выбрать соревнование" value={selectedCompetitionId} onChange={(event) => setSelectedCompetitionId(event.target.value)} disabled={loading || competitions.length < 2}>
            {!competitions.length && <option value="">Нет доступных соревнований</option>}
            {competitions.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </div>
        {loading ? <div className={styles.competitionLoading}><span className={styles.skeletonLine}/><span className={styles.skeletonLine}/></div> : competition ? (
          <div className={styles.competitionBody}>
            <CompetitionArtwork/>
            <div className={styles.competitionInfo}>
              <h3>{competition.title}</h3>
              <p>{formatDate(competition.start_date)} — {formatDate(competition.end_date)}</p>
              <div className={styles.progressRow}><span><i style={{ width: `${progress ?? 0}%` }}/></span><small>{progress == null ? 'Нет данных' : `${progress}% завершено`}</small></div>
            </div>
            <span className={`${styles.competitionStatus} ${styles[state]}`}><i/>{statusLabels[state]}</span>
            <Countdown endDate={state === 'upcoming' ? competition.start_date : competition.end_date} state={state}/>
          </div>
        ) : <div className={styles.competitionEmpty}>Вы пока не участвуете в соревнованиях.</div>}
      </section>

      <div className={styles.metricsRow}>
        <MetricCard icon="Star" label="Мои баллы" value={myScore} loading={statsLoading} error={error}/>
        <MetricCard icon="Trophy" label="Моё место" value={myIndex >= 0 ? myIndex + 1 : null} loading={statsLoading} error={error}/>
        <MetricCard icon="Users" label="Участников" value={selectedCompetitionId ? leaderboard.length : null} loading={statsLoading} error={error}/>
        <button className={styles.ratingButton} disabled={!selectedCompetitionId || statsLoading} onClick={() => navigate(leaderboardPath(selectedCompetitionId))}>Открыть полный рейтинг <ChevronIcon size={21}/></button>
      </div>

      <div className={`${styles.workspace} ${selectedDateKey ? styles.workspaceWithPanel : ''}`}>
        <section className={styles.calendarCard} aria-label="Календарь заданий">
          <div className={styles.calendarToolbar}>
            <div className={styles.monthNavigation}>
              <h2>{monthLabel}</h2>
              <button aria-label="Предыдущий месяц" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}><ChevronIcon direction="left" size={20}/></button>
              <button onClick={() => { const now = new Date(); setMonth(new Date(now.getFullYear(), now.getMonth(), 1)); setSelectedDateKey(localDateKey(now)); }}>Сегодня</button>
              <button aria-label="Следующий месяц" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}><ChevronIcon size={20}/></button>
            </div>
            <div className={styles.calendarFilters}>
              <select
                aria-label="Фильтр по соревнованию"
                value={competitionFilter}
                onChange={(event) => setCompetitionFilter(event.target.value)}
              >
                <option value="all">Все соревнования</option>
                {competitions.map((item) => (
                  <option key={item.id} value={String(item.id)}>{item.title}</option>
                ))}
                {hasPersonalTasks && <option value="personal">Вне соревнований / адаптация</option>}
              </select>
              <select
                aria-label="Фильтр по статусу"
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
              >
                <option value="all">Все статусы</option>
                {statuses.map((status) => (
                  <option key={status.id} value={String(status.id)}>{status.name}</option>
                ))}
              </select>
              {availableTags.length > 0 && (
                <select
                  aria-label="Фильтр по тегу"
                  value={tagFilter}
                  onChange={(event) => setTagFilter(event.target.value)}
                >
                  <option value="all">Все теги</option>
                  {availableTags.map((tag) => (
                    <option key={tag.id} value={String(tag.id)}>{tag.name}</option>
                  ))}
                </select>
              )}
              {hasActiveFilters && (
                <button type="button" className={styles.resetFiltersButton} onClick={resetCalendarFilters}>
                  Сбросить
                </button>
              )}
            </div>
          </div>
          <div className={styles.calendarGrid}>
            {weekdays.map((day) => <div className={styles.weekday} key={day}>{day}</div>)}
            {grid.map((cell) => {
              const cellTasks = tasksByDate[cell.key] || [];
              const isToday = cell.key === localDateKey(today);
              const isSelected = cell.key === selectedDateKey;
              return (
                <div
                  key={cell.key}
                  role="button"
                  tabIndex={0}
                  className={`${styles.dayCell} ${!cell.isCurrentMonth ? styles.outsideMonth : ''} ${isSelected ? styles.selectedDay : ''}`}
                  onClick={() => setSelectedDateKey(cell.key)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      setSelectedDateKey(cell.key);
                    }
                  }}
                  aria-label={`${fullDateFormatter.format(cell.date)}, заданий: ${cellTasks.length}`}
                >
                  <span className={isToday ? styles.todayNumber : ''}>{cell.date.getDate()}</span>
                  <span className={styles.events}>
                    {cellTasks.slice(0, 2).map((task) => {
                      const status = statusMap.get(String(task.status_id));
                      const statusStyle = getCalendarStatusStyle(status?.code);
                      const taskComp = task.competition_id != null ? competitionMap.get(String(task.competition_id)) : null;
                      return (
                        <span
                          key={task.id}
                          role="button"
                          tabIndex={0}
                          className={styles.event}
                          title={`${task.title} — ${taskComp?.title || 'Вне соревнования'}`}
                          style={{ '--event-bg': statusStyle.background, '--event-dark-bg': statusStyle.darkBackground, '--event-dot': statusStyle.dot }}
                          onClick={(event) => { event.stopPropagation(); setSelectedDateKey(cell.key); setSelectedTaskId(task.id); }}
                          onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); event.stopPropagation(); setSelectedDateKey(cell.key); setSelectedTaskId(task.id); } }}
                        >
                          <i/>{task.title}
                        </span>
                      );
                    })}
                    {cellTasks.length > 2 && <small>+{cellTasks.length - 2} ещё</small>}
                  </span>
                </div>
              );
            })}
          </div>
        </section>
        {selectedDateKey && (
          <TaskPanel
            date={selectedDate}
            task={selectedTask}
            dayTasks={dayTasks}
            statuses={statusMap}
            competitions={competitionMap}
            hasActiveFilters={hasActiveFilters}
            onResetFilters={resetCalendarFilters}
            onSelect={setSelectedTaskId}
            onClose={() => { setSelectedDateKey(null); setSelectedTaskId(null); }}
            onOpen={(id) => navigate(taskPath(id))}
            onComplete={handleCompleteTask}
            isCompleting={completingTaskId === selectedTask?.id}
            panelError={panelError}
          />
        )} 
      </div>
    </main>
  );
}
