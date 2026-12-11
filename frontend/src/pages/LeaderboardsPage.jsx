import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import {
  CheckIcon,
  ChevronIcon,
  CloseIcon,
  SearchIcon,
  StarIcon,
  TrophyIcon,
  UsersIcon,
} from '../components/DashboardIcons.jsx';
import {
  competitionProgress,
  competitionState,
  countdownParts,
  filterCompetitionTasks,
  padNumber,
  pluralize,
  pluralizeWord,
} from '../utils/dashboard.js';
import styles from '../styles/LeaderboardsPage.module.css';

const PAGE_SIZE = 8;

const roleLabels = {
  user: 'Сотрудник',
  manager: 'Руководитель',
  hr: 'HR',
  admin: 'Администратор',
  guest: 'Гость',
};

const shortDateFormatter = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
});

const numberFormatter = new Intl.NumberFormat('ru-RU');

const statusLabels = {
  active: 'Активно',
  upcoming: 'Предстоящее',
  finished: 'Завершено',
  unknown: 'Даты не указаны',
};

const formatDate = (value) => (value ? shortDateFormatter.format(new Date(value)) : '—');

const formatParticipantsCount = (count) =>
  pluralize(count, ['участник', 'участника', 'участников']);

function CountdownDisplay({ endDate, state }) {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    setNow(new Date());
    if (!endDate || state === 'finished') return undefined;
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, [endDate, state]);

  const parts = countdownParts(endDate, now);
  if (!parts || state === 'finished' || parts.expired) {
    return (
      <div className={styles.countdownBox}>
        <div className={styles.countdownUnit}>
          <strong>00</strong>
          <span>Соревнование завершено</span>
        </div>
      </div>
    );
  }

  return (
    <div className={styles.countdownBox} aria-label="Обратный отсчет">
      <div className={styles.countdownUnit}>
        <strong>{padNumber(parts.days)}</strong>
        <span>{pluralizeWord(parts.days, ['день', 'дня', 'дней'])}</span>
      </div>
      <span className={styles.countdownColon}>:</span>
      <div className={styles.countdownUnit}>
        <strong>{padNumber(parts.hours)}</strong>
        <span>{pluralizeWord(parts.hours, ['час', 'часа', 'часов'])}</span>
      </div>
      <span className={styles.countdownColon}>:</span>
      <div className={styles.countdownUnit}>
        <strong>{padNumber(parts.minutes)}</strong>
        <span>{pluralizeWord(parts.minutes, ['минута', 'минуты', 'минут'])}</span>
      </div>
      <span className={styles.countdownColon}>:</span>
      <div className={styles.countdownUnit}>
        <strong>{padNumber(parts.seconds)}</strong>
        <span>{pluralizeWord(parts.seconds, ['секунда', 'секунды', 'секунд'])}</span>
      </div>
    </div>
  );
}

const getInitials = (firstName, lastName, username) => {
  const parts = [firstName, lastName].filter(Boolean);
  if (parts.length > 0) {
    return parts.map((part) => part[0]).join('').slice(0, 2).toUpperCase();
  }
  return (username || 'У').slice(0, 2).toUpperCase() || 'У';
};

const getRoleAvatarClass = (role) => {
  if (role === 'admin') return styles.avatarAdmin;
  if (role === 'manager') return styles.avatarManager;
  return styles.avatarUser;
};

export default function LeaderboardsPage() {
  const api = useApi();
  const { user, isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [competitions, setCompetitions] = useState([]);
  const [competitionId, setCompetitionId] = useState(null);
  const [leaderboard, setLeaderboard] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [taskStatuses, setTaskStatuses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [leaderboardLoading, setLeaderboardLoading] = useState(false);
  const [error, setError] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [page, setPage] = useState(1);
  const pageRef = useRef(null);
  const searchInputRef = useRef(null);

  const isManagement = user?.role === 'manager' || user?.role === 'hr' || user?.role === 'admin';

  // Горячая клавиша '/' для быстрого фокуса поиска (Emil craft)
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (
        e.key === '/' &&
        document.activeElement !== searchInputRef.current &&
        !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)
      ) {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Проверка авторизации
  useEffect(() => {
    if (!isAuthenticated) {
      navigate('/login', { replace: true });
      return;
    }
    document.title = 'Список лидеров | Геймификация предприятий';
  }, [isAuthenticated, navigate]);

  // Загрузка соревнований и задач
  useEffect(() => {
    let active = true;

    const init = async () => {
      try {
        setLoading(true);
        setError('');

        const compPromise = isManagement
          ? api.get('/competitions').catch(() => api.get('/users/me/competitions'))
          : api.get('/users/me/competitions');

        const [me, competitionsList, taskData, statusesData] = await Promise.all([
          api.get('/users/me').catch(() => null),
          compPromise,
          api.get('/tasks').catch(() => []),
          api.get('/task-statuses').catch(() => []),
        ]);

        if (!active) return;

        const normalizedCompetitions = Array.isArray(competitionsList) ? competitionsList : [];
        setCompetitions(normalizedCompetitions);
        setTasks(Array.isArray(taskData) ? taskData : []);
        setTaskStatuses(Array.isArray(statusesData) ? statusesData : []);

        const requestedCompetitionId = Number(searchParams.get('competitionId'));
        const meCompValid =
          me?.current_competition_id &&
          normalizedCompetitions.some((item) => item.id === me.current_competition_id);
        const resolvedCompId =
          (normalizedCompetitions.some((item) => item.id === requestedCompetitionId) && requestedCompetitionId) ||
          (meCompValid ? me.current_competition_id : null) ||
          (normalizedCompetitions.length > 0 ? normalizedCompetitions[0].id : null);

        setCompetitionId(resolvedCompId);
      } catch (err) {
        if (active) setError(err.message || 'Не удалось загрузить данные');
      } finally {
        if (active) setLoading(false);
      }
    };

    if (isAuthenticated) {
      init();
    }

    return () => {
      active = false;
    };
  }, [isAuthenticated, isManagement]);

  // Загрузка лидерборда выбранного соревнования
  useEffect(() => {
    if (!competitionId) {
      setLeaderboard([]);
      return;
    }

    let active = true;

    const loadLeaderboard = async () => {
      try {
        setLeaderboardLoading(true);
        setError('');
        const data = await api.get(`/leaderboard/${competitionId}`);
        if (!active) return;

        const usersArray = Array.isArray(data) ? data : [];
        const sortedUsers = usersArray
          .map((u, idx) => ({
            id: u.user_id || u.id || `user-${idx}`,
            user_id: u.user_id || u.id || null,
            first_name: u.first_name || '',
            last_name: u.last_name || '',
            score: Number(u.score) || 0,
            role: u.role || 'user',
            department: u.department || null,
          }))
          .sort((a, b) => b.score - a.score)
          .map((u, index) => ({
            ...u,
            rank: index + 1,
          }));

        setLeaderboard(sortedUsers);
        setPage(1);
      } catch (err) {
        if (active) setError(err.message || 'Не удалось загрузить рейтинг лидеров');
      } finally {
        if (active) setLeaderboardLoading(false);
      }
    };

    loadLeaderboard();
    return () => {
      active = false;
    };
  }, [competitionId]);

  const handleCompetitionChange = (value) => {
    const nextId = value ? Number(value) : null;
    setCompetitionId(nextId);
    if (nextId) {
      setSearchParams({ competitionId: String(nextId) });
    } else {
      setSearchParams({});
    }
  };

  const currentCompetition = useMemo(
    () => competitions.find((c) => c.id === competitionId) || competitions[0] || null,
    [competitions, competitionId]
  );

  const state = competitionState(currentCompetition);
  const progress = competitionProgress(currentCompetition);

  // Фильтрация лидеров по поиску
  const filteredUsers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return leaderboard;
    return leaderboard.filter((u) =>
      `${u.first_name} ${u.last_name}`.toLowerCase().includes(q)
    );
  }, [leaderboard, searchQuery]);

  // Пагинация списка
  const totalPages = Math.max(1, Math.ceil(filteredUsers.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const visibleUsers = useMemo(() => {
    const start = (safePage - 1) * PAGE_SIZE;
    return filteredUsers.slice(start, start + PAGE_SIZE);
  }, [filteredUsers, safePage]);

  const isCurrentUserEntry = (entry) => {
    if (!user || !entry) return false;
    if (entry.user_id != null && user.id != null) {
      return Number(entry.user_id) === Number(user.id);
    }
    return entry.first_name === user.first_name && entry.last_name === user.last_name;
  };

  // Метрики текущего пользователя
  const myIndex = useMemo(() => {
    if (!user || leaderboard.length === 0) return -1;
    return leaderboard.findIndex((u) => isCurrentUserEntry(u));
  }, [user, leaderboard]);

  const myRank = myIndex >= 0 ? myIndex + 1 : null;
  const myPoints = myIndex >= 0 ? leaderboard[myIndex].score : 0;
  const leaderScore = leaderboard[0]?.score || 0;
  const pointsToLeader = myRank === 1 ? 0 : Math.max(0, leaderScore - myPoints);

  const doneStatusId = useMemo(
    () => taskStatuses.find((s) => String(s.code || '').toLowerCase() === 'done')?.id ?? null,
    [taskStatuses]
  );

  const competitionTasks = useMemo(
    () => filterCompetitionTasks(tasks, competitionId),
    [tasks, competitionId]
  );
  const completedTasksCount = useMemo(
    () =>
      competitionTasks.filter((t) =>
        doneStatusId != null ? Number(t.status_id) === Number(doneStatusId) : Boolean(t.completed_at)
      ).length,
    [competitionTasks, doneStatusId]
  );

  const myDisplayName = [user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username || 'Пользователь';
  const myInitials = getInitials(user?.first_name, user?.last_name, user?.username);

  const handleActionClick = () => {
    if (isManagement) {
      navigate(competitionId ? `/manager?competition=${competitionId}` : '/manager');
    } else {
      navigate('/');
    }
  };

  useGSAP(
    () => {
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

      gsap.from(`.${styles.pageHeader} > *`, {
        y: 14,
        opacity: 0,
        duration: 0.55,
        stagger: 0.08,
        ease: 'power3.out',
      });

      gsap.from(`.${styles.heroCard}, .${styles.leaderboardSection}, .${styles.profileCard}`, {
        y: 22,
        scale: 0.985,
        opacity: 0,
        duration: 0.7,
        stagger: 0.1,
        ease: 'power3.out',
        clearProps: 'transform,opacity',
      });
    },
    { scope: pageRef }
  );

  useGSAP(
    () => {
      if (loading || leaderboardLoading || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      gsap.from(`.${styles.listRow}`, {
        x: -12,
        opacity: 0,
        duration: 0.42,
        stagger: 0.06,
        ease: 'power2.out',
        clearProps: 'transform,opacity',
      });
    },
    { scope: pageRef, dependencies: [competitionId, loading, leaderboardLoading] }
  );

  if (!isAuthenticated) return null;

  return (
    <main ref={pageRef} className={styles.page}>
      {/* Верхний заголовок страницы */}
      <header className={styles.pageHeader}>
        <h1 className="platform-page-title">Список лидеров</h1>
      </header>

      {/* Hero-баннер соревнования: селектор соревнования на месте текста описания */}
      <section className={`${styles.card} ${styles.heroCard}`}>
        <div className={styles.heroGrid}>
          {/* Левая часть: эмблема, статус и выбор соревнования при необходимости */}
          <div className={styles.heroLeft}>
            <div className={styles.heroEmblem} aria-hidden="true">
              <TrophyIcon size={34} />
            </div>
            <div className={styles.heroInfo}>
              <div className={styles.statusRow}>
                <span
                  className={`${styles.statusBadge} ${
                    state === 'active'
                      ? styles.statusActive
                      : state === 'upcoming'
                      ? styles.statusUpcoming
                      : styles.statusFinished
                  }`}
                >
                  <span className={styles.statusBadgeDot} aria-hidden="true" />
                  {statusLabels[state]}
                </span>
                <span className={styles.dateRange}>
                  {formatDate(currentCompetition?.start_date)} — {formatDate(currentCompetition?.end_date)}
                </span>
              </div>
              <h2 className={styles.heroTitle} title={currentCompetition?.title || 'Соревнование не выбрано'}>
                {currentCompetition?.title || 'Соревнование не выбрано'}
              </h2>

              {competitions.length > 1 && (
                <div className={styles.competitionSelectWrapper}>
                  <select
                    className={styles.competitionSelect}
                    aria-label="Выбрать соревнование"
                    value={competitionId || ''}
                    onChange={(e) => handleCompetitionChange(e.target.value)}
                    disabled={loading}
                  >
                    {competitions.map((comp) => (
                      <option key={comp.id} value={comp.id}>
                        {comp.title}
                      </option>
                    ))}
                  </select>
                  <span className={styles.selectArrow} aria-hidden="true">
                    <ChevronIcon direction="down" size={18} />
                  </span>
                </div>
              )}
            </div>
          </div>

          {/* Правая часть: прогресс времени и цифровой таймер окончания */}
          <div className={styles.heroRight}>
            <div className={styles.progressSection}>
              <div className={styles.progressHeader}>
                <span>Прогресс соревнования</span>
                <span>{progress != null ? `${progress}%` : '–'}</span>
              </div>
              <div
                className={styles.progressBar}
                role="progressbar"
                aria-label="Прогресс соревнования"
                aria-valuemin="0"
                aria-valuemax="100"
                aria-valuenow={progress ?? 0}
              >
                <div
                  className={styles.progressFill}
                  style={{ transform: `scaleX(${(progress ?? 0) / 100})` }}
                />
              </div>
              <div className={styles.progressFooter}>
                {state === 'finished' ? 'Соревнование окончено' : 'Период проведения'}
              </div>
            </div>

            <CountdownDisplay
              endDate={state === 'upcoming' ? currentCompetition?.start_date : currentCompetition?.end_date}
              state={state}
            />
          </div>
        </div>
      </section>

      {/* Основной двухколоночный контент */}
      <div className={styles.mainLayout}>
        {/* Левая колонка: Таблица лидеров */}
        <section className={`${styles.card} ${styles.leaderboardSection}`}>
          <div className={styles.tableToolbar}>
            <div className={styles.tableTitleGroup}>
              <h3>Турнирная таблица</h3>
              <span className={styles.countChip}>
                <UsersIcon size={14} />
                {formatParticipantsCount(filteredUsers.length)}
              </span>
            </div>

            <div className={styles.tableControls}>
              <div className={styles.searchInput}>
                <SearchIcon size={16} />
                <input
                  ref={searchInputRef}
                  type="text"
                  placeholder="Поиск участника..."
                  aria-label="Поиск участника по имени"
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    setPage(1);
                  }}
                />
                {searchQuery ? (
                  <button
                    type="button"
                    className={styles.searchClearButton}
                    onClick={() => {
                      setSearchQuery('');
                      setPage(1);
                      searchInputRef.current?.focus();
                    }}
                    aria-label="Очистить поиск"
                  >
                    <CloseIcon size={13} />
                  </button>
                ) : (
                  <kbd className={styles.searchKbd} aria-hidden="true">/</kbd>
                )}
              </div>
            </div>
          </div>

          {/* Список лидеров */}
          {loading || leaderboardLoading ? (
            <div className={styles.skeletonContainer} role="status" aria-label="Загрузка списка участников">
              {[1, 2, 3, 4, 5].map((item) => (
                <div key={item} className={styles.skeletonRow}>
                  <div className={styles.skeletonInfo}>
                    <div className={styles.skeletonBadge} />
                    <div className={styles.skeletonAvatar} />
                    <div className={styles.skeletonDetails}>
                      <div className={styles.skeletonLineShort} />
                      <div className={styles.skeletonLineTiny} />
                    </div>
                  </div>
                  <div className={styles.skeletonPill} />
                </div>
              ))}
            </div>
          ) : error ? (
            <div className={styles.emptyState}>
              <p className={styles.errorText}>{error}</p>
            </div>
          ) : filteredUsers.length === 0 ? (
            <div className={styles.emptyStateContainer}>
              <div className={styles.emptyIconCircle}>
                <SearchIcon size={24} />
              </div>
              <h3 className={styles.emptyTitle}>
                {searchQuery ? 'Участники не найдены' : 'Список участников пока пуст'}
              </h3>
              <p className={styles.emptyText}>
                {searchQuery
                  ? `По запросу «${searchQuery}» никого не найдено. Проверьте правильность написания или сбросьте фильтр.`
                  : 'В выбранном соревновании пока нет зарегистрированных участников.'}
              </p>
              {searchQuery && (
                <button
                  type="button"
                  className={styles.emptyResetButton}
                  onClick={() => {
                    setSearchQuery('');
                    setPage(1);
                  }}
                >
                  Сбросить поиск
                </button>
              )}
            </div>
          ) : (
            <div className={styles.listContainer} role="table" aria-label="Турнирная таблица участников">
              {visibleUsers.map((u) => {
                const rank = u.rank || 1;
                const isMe = isCurrentUserEntry(u);

                const isGold = rank === 1;
                const isSilver = rank === 2;
                const isBronze = rank === 3;

                const rowClass = [
                  styles.listRow,
                  isGold ? styles.podiumGold : '',
                  isSilver ? styles.podiumSilver : '',
                  isBronze ? styles.podiumBronze : '',
                  isMe ? styles.myRowHighlight : '',
                ]
                  .filter(Boolean)
                  .join(' ');

                const rankClass = [
                  styles.rankBadge,
                  isGold ? styles.rankGold : '',
                  isSilver ? styles.rankSilver : '',
                  isBronze ? styles.rankBronze : '',
                  !isGold && !isSilver && !isBronze ? styles.rankDefault : '',
                ]
                  .filter(Boolean)
                  .join(' ');

                const pillClass = [
                  styles.pointsPill,
                  isMe ? styles.pointsPillMy : '',
                  isGold && !isMe ? styles.pointsPillGold : '',
                ]
                  .filter(Boolean)
                  .join(' ');

                const initials = getInitials(u.first_name, u.last_name);
                const roleAvatarClass = getRoleAvatarClass(u.role);

                return (
                  <div
                    key={u.id || `${u.first_name}-${u.last_name}-${rank}`}
                    className={rowClass}
                    role="row"
                  >
                    <div className={styles.participantInfo}>
                      {/* Номер ранга 1, 2, 3 в цветном кружке или нейтральное число */}
                      <div className={rankClass} aria-label={`Место: ${rank}`}>
                        {rank}
                      </div>

                      {/* Аватар с инициалами в стиле /admin */}
                      <div className={`${styles.avatar} ${roleAvatarClass} ${isMe ? styles.myAvatarRing : ''}`}>
                        {initials}
                      </div>

                      {/* Данные участника */}
                      <div className={styles.participantDetails}>
                        <div className={styles.nameRow}>
                          <strong>
                            {u.first_name} {u.last_name}
                          </strong>
                          {isMe && <span className={styles.youBadge}>Вы</span>}
                        </div>
                        {u.department && (
                          <div className={styles.participantMeta}>
                            {u.department}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Очки участника без префикса «+» и с корректным русским склонением */}
                    <div className={pillClass}>
                      {numberFormatter.format(u.score)} {pluralizeWord(u.score, ['балл', 'балла', 'баллов'])}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Пагинация через классы CSS-модуля */}
          {filteredUsers.length > PAGE_SIZE && (
            <div className={styles.tableFooter}>
              <span>
                Показано {visibleUsers.length} из {filteredUsers.length} участников
              </span>
              <div className={styles.paginationControls}>
                <button
                  type="button"
                  disabled={safePage <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className={styles.pageButton}
                  aria-label="Предыдущая страница"
                >
                  <ChevronIcon direction="left" size={15} />
                </button>
                <span className={styles.pageInfo}>
                  {safePage} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={safePage >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  className={styles.pageButton}
                  aria-label="Следующая страница"
                >
                  <ChevronIcon direction="right" size={15} />
                </button>
              </div>
            </div>
          )}
        </section>

        {/* Правая колонка: Профиль пользователя и 2x2 статистика */}
        <aside className={`${styles.card} ${styles.profileCard}`}>
          <div className={styles.profileAvatarBox}>
            <div className={`${styles.largeAvatar} ${getRoleAvatarClass(user?.role)}`}>{myInitials}</div>
          </div>

          <h3 className={styles.profileName}>
            {myDisplayName}{' '}
            {myIndex >= 0 && (
              <span className={styles.youBadge} style={{ verticalAlign: 'middle' }}>
                Вы
              </span>
            )}
          </h3>
          <p className={styles.profileEmail}>{user?.email || user?.username || '–'}</p>
          <p className={styles.profileRole}>
            {roleLabels[user?.role] || 'Сотрудник платформы'}
          </p>

          {/* 2x2 Сетка метрик */}
          <div className={styles.metricsGrid}>
            {/* 1: Место */}
            <div className={styles.metricTile}>
              <div className={styles.tileHeader}>
                <span>Место</span>
                <div className={`${styles.tileIcon} ${styles.tileTrophy}`}>
                  <TrophyIcon size={16} />
                </div>
              </div>
              <div className={styles.tileValue}>
                {myRank != null ? `${myRank}-е` : '–'}{' '}
                <small>из {leaderboard.length || '–'}</small>
              </div>
            </div>

            {/* 2: Баллы */}
            <div className={styles.metricTile}>
              <div className={styles.tileHeader}>
                <span>Баллы</span>
                <div className={`${styles.tileIcon} ${styles.tileStar}`}>
                  <StarIcon size={16} />
                </div>
              </div>
              <div className={styles.tileValue}>
                {myIndex >= 0 ? numberFormatter.format(myPoints) : '0'}
              </div>
            </div>

            {/* 3: Заданий */}
            <div className={styles.metricTile}>
              <div className={styles.tileHeader}>
                <span>Заданий</span>
                <div className={`${styles.tileIcon} ${styles.tileCheck}`}>
                  <CheckIcon size={16} />
                </div>
              </div>
              <div className={styles.tileValue}>
                {completedTasksCount}{' '}
                <small>из {competitionTasks.length || '–'}</small>
              </div>
            </div>

            {/* 4: До 1-го места */}
            <div className={styles.metricTile}>
              <div className={styles.tileHeader}>
                <span>До 1-го места</span>
                <div className={`${styles.tileIcon} ${styles.tileZap}`}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />
                  </svg>
                </div>
              </div>
              <div className={styles.tileValue}>
                {myRank === 1
                  ? 'Лидер'
                  : myRank != null
                  ? numberFormatter.format(pointsToLeader)
                  : '–'}{' '}
                {myRank != null && myRank !== 1 && <small>бал.</small>}
              </div>
            </div>
          </div>

          {/* Кнопка действия */}
          <button
            type="button"
            className={styles.actionButton}
            onClick={handleActionClick}
          >
            <span>{isManagement ? 'Управление соревнованием' : 'Открыть календарь заданий'}</span>
            <ChevronIcon direction="right" size={16} />
          </button>
        </aside>
      </div>
    </main>
  );
}
