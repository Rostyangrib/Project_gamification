export const getCompetitionStatus = (competition, now = new Date()) => {
  const start = new Date(competition.start_date);
  const end = new Date(competition.end_date);
  if (now < start) return { key: 'upcoming', label: 'Предстоящее' };
  if (now <= end) return { key: 'active', label: 'Активное' };
  return { key: 'completed', label: 'Завершённое' };
};

export const filterCompetitions = (items, { query = '', status = 'all', period = 'all', now = new Date() } = {}) => {
  const normalized = query.trim().toLocaleLowerCase('ru-RU');
  return items.filter((item) => {
    const itemStatus = getCompetitionStatus(item, now).key;
    return (status === 'all' || itemStatus === status)
      && (period === 'all' || itemStatus === period)
      && (!normalized || item.title.toLocaleLowerCase('ru-RU').includes(normalized));
  });
};
