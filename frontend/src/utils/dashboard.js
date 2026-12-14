export const padNumber = (value) => String(Math.max(0, value)).padStart(2, '0');

export const pluralizeWord = (count, forms) => {
  const abs = Math.abs(Number(count) || 0);
  const mod10 = abs % 10;
  const mod100 = abs % 100;
  if (mod10 === 1 && mod100 !== 11) return forms[0];
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return forms[1];
  return forms[2];
};

export const pluralize = (count, forms) => `${count} ${pluralizeWord(count, forms)}`;

export const localDateKey = (value) => {
  if (!value) return '';
  if (value instanceof Date) {
    return `${value.getFullYear()}-${padNumber(value.getMonth() + 1)}-${padNumber(value.getDate())}`;
  }

  const source = String(value);
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(source);
  if (!hasZone) {
    const match = source.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (match) return `${match[1]}-${match[2]}-${match[3]}`;
  }

  const date = new Date(source);
  return Number.isNaN(date.getTime()) ? '' : localDateKey(date);
};

export const buildCalendarGrid = (anchorDate) => {
  const year = anchorDate.getFullYear();
  const month = anchorDate.getMonth();
  const first = new Date(year, month, 1);
  const mondayOffset = (first.getDay() + 6) % 7;
  const gridStart = new Date(year, month, 1 - mondayOffset);

  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + index);
    return { date, key: localDateKey(date), isCurrentMonth: date.getMonth() === month };
  });
};

export const competitionState = (competition, now = new Date()) => {
  if (!competition?.start_date || !competition?.end_date) return 'unknown';
  const start = new Date(competition.start_date);
  const end = new Date(competition.end_date);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return 'unknown';
  if (now < start) return 'upcoming';
  if (now > end) return 'finished';
  return 'active';
};

export const competitionProgress = (competition, now = new Date()) => {
  if (!competition?.start_date || !competition?.end_date) return null;
  const start = new Date(competition.start_date).getTime();
  const end = new Date(competition.end_date).getTime();
  const current = now.getTime();
  if (![start, end, current].every(Number.isFinite) || end <= start) return null;
  return Math.min(100, Math.max(0, Math.round(((current - start) / (end - start)) * 100)));
};

export const countdownParts = (endDate, now = new Date()) => {
  if (!endDate) return null;
  const end = new Date(endDate).getTime();
  if (!Number.isFinite(end)) return null;
  const total = Math.max(0, end - now.getTime());
  const seconds = Math.floor(total / 1000);
  return {
    expired: total === 0,
    days: Math.floor(seconds / 86400),
    hours: Math.floor((seconds % 86400) / 3600),
    minutes: Math.floor((seconds % 3600) / 60),
    seconds: seconds % 60,
  };
};

export const taskDate = (task) => localDateKey(task?.due_date || task?.created_at);

export const filterCompetitionTasks = (tasks, competitionId) => {
  if (competitionId === '' || competitionId == null) return [];
  const targetId = Number(competitionId);
  if (!Number.isFinite(targetId)) return [];
  return (tasks || []).filter(
    (task) => task.competition_id != null && Number(task.competition_id) === targetId
  );
};

export const filterDashboardTasks = (
  tasks,
  { competitionFilter = 'all', statusFilter = 'all', tagFilter = 'all' } = {}
) => {
  return (tasks || []).filter((task) => {
    if (competitionFilter === 'personal') {
      if (task.competition_id != null) return false;
    } else if (competitionFilter !== 'all' && competitionFilter !== '' && competitionFilter != null) {
      const targetId = Number(competitionFilter);
      if (!Number.isFinite(targetId) || task.competition_id == null || Number(task.competition_id) !== targetId) {
        return false;
      }
    }

    if (statusFilter !== 'all' && statusFilter !== '' && statusFilter != null) {
      if (String(task.status_id) !== String(statusFilter)) return false;
    }

    if (tagFilter !== 'all' && tagFilter !== '' && tagFilter != null) {
      const hasTag = (task.tags || []).some((tag) => String(tag.id) === String(tagFilter));
      if (!hasTag) return false;
    }

    return true;
  });
};

export const leaderboardPath = (competitionId) => `/leaderboards?competitionId=${encodeURIComponent(competitionId)}`;
export const taskPath = (taskId) => `/tasks/${encodeURIComponent(taskId)}`;
