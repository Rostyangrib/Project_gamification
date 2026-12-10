import { useEffect, useState } from 'react';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import styles from '../styles/EmployeeStatisticsPage.module.css';

const statisticsEndpoint = '/users/me/statistics';
const numberFormat = new Intl.NumberFormat('ru-RU');
const formatCount = (value) => (value == null || !Number.isFinite(Number(value)) ? '—' : numberFormat.format(Number(value)));
const summaryItems = [
  { key: 'total_competitions', label: 'Соревнования' },
  { key: 'total_score', label: 'Общий счёт по соревнованиям' },
  { key: 'completed_tasks_count', label: 'Выполненные задачи' },
];
const difficultyItems = [
  { key: 'easy_tasks_count', label: 'Лёгкие', range: 'Меньше 25 баллов', tone: 'easy' },
  { key: 'medium_tasks_count', label: 'Средние', range: '25–75 баллов', tone: 'medium' },
  { key: 'hard_tasks_count', label: 'Сложные', range: 'Больше 75 баллов', tone: 'hard' },
];

export default function EmployeeStatisticsPage() {
  const { token } = useAuth();
  const api = useApi();
  const [overview, setOverview] = useState(null);
  const [overviewError, setOverviewError] = useState('');
  const [overviewRetry, setOverviewRetry] = useState(0);
  const [selectedTags, setSelectedTags] = useState([]);
  const [tagResult, setTagResult] = useState(null);
  const [tagRetry, setTagRetry] = useState(0);

  const tagQuery = new URLSearchParams(selectedTags.map(id => ['tag_ids', String(id)])).toString();
  const visibleTagResult = tagResult?.query === tagQuery ? tagResult : null;
  const tagCount = tagQuery ? visibleTagResult?.count : 0;

  useEffect(() => {
    const previousTitle = document.title;
    document.title = 'Моя статистика | Геймификация предприятий';
    return () => { document.title = previousTitle; };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    Promise.all([api.get(statisticsEndpoint, options), api.get('/tags', options)])
      .then(([statistics, tags]) => {
        if (!controller.signal.aborted) setOverview({ statistics, tags });
      })
      .catch(error => {
        if (!controller.signal.aborted) setOverviewError(error.message);
      });
    return () => controller.abort();
  }, [token, overviewRetry]);

  useEffect(() => {
    if (!tagQuery) return undefined;
    const controller = new AbortController();
    api.get(statisticsEndpoint + '?' + tagQuery, { signal: controller.signal })
      .then(statistics => {
        if (!controller.signal.aborted) {
          setTagResult({ query: tagQuery, count: statistics.completed_with_tags_count });
        }
      })
      .catch(error => {
        if (!controller.signal.aborted) setTagResult({ query: tagQuery, error: error.message });
      });
    return () => controller.abort();
  }, [token, tagQuery, tagRetry]);

  const toggleTag = id => {
    setTagResult(null);
    setSelectedTags(current => current.includes(id)
      ? current.filter(selected => selected !== id)
      : [...current, id]);
  };

  return (
    <main className={styles.page}>
      <div className={styles.content}>
        <header className={styles.pageHeader}>
          <h1 className="platform-page-title">Моя статистика</h1>
        </header>
        {!overview && (
          <section className={styles.notice} aria-live="polite">
            {overviewError ? (
              <>
                <p>{overviewError}</p>
                <button type="button" onClick={() => {
                  setOverviewError('');
                  setOverviewRetry(value => value + 1);
                }}>Повторить</button>
              </>
            ) : <p>Загружаем статистику…</p>}
          </section>
        )}
        {overview && (
          <>
            <dl className={styles.summary} aria-label="Сводка по соревнованиям и задачам">
              {summaryItems.map(({ key, label }) => (
                <div key={key} className={styles.metric}>
                  <dt>{label}</dt>
                  <dd className={key === 'total_score' ? styles.score : undefined}>
                    {formatCount(overview.statistics?.[key])}
                  </dd>
                </div>
              ))}
            </dl>
            <div className={styles.panels}>
              <section className={styles.panel} aria-labelledby="employee-difficulty">
                <h2 id="employee-difficulty">Сложность выполненных задач</h2>
                <dl className={styles.difficulty}>
                  {difficultyItems.map(({ key, label, range, tone }) => (
                    <div key={key} className={styles.difficultyRow} data-tone={tone}>
                      <dt><strong>{label}</strong><span>{range}</span></dt>
                      <dd>{formatCount(overview.statistics?.[key])}</dd>
                    </div>
                  ))}
                </dl>
                <dl className={styles.overdue}>
                  <dt>Просроченные задачи</dt>
                  <dd>{formatCount(overview.statistics?.wasted_tasks_count)}</dd>
                </dl>
              </section>
              <section className={styles.panel} aria-labelledby="employee-tags">
                <h2 id="employee-tags">Теги задач</h2>
                {overview.tags.length ? (
                  <div className={styles.tags} role="group" aria-labelledby="employee-tags">
                    {overview.tags.map(tag => (
                      <button
                        key={tag.id}
                        type="button"
                        aria-pressed={selectedTags.includes(tag.id)}
                        className={styles.tag}
                        onClick={() => toggleTag(tag.id)}
                      >
                        {tag.name}
                      </button>
                    ))}
                  </div>
                ) : <p className={styles.hint}>Теги задач пока не добавлены.</p>}
                <div className={styles.tagResult}>
                  <div className={styles.resultValue}>
                    <strong>Выполнено с выбранными тегами</strong>
                    <output aria-live="polite" aria-label="Выполнено с выбранными тегами">
                      {tagCount == null ? '—' : numberFormat.format(tagCount)}
                    </output>
                  </div>
                  <p className={styles.hint}>Учитывается хотя бы один выбранный тег.</p>
                  {visibleTagResult?.error && (
                    <p className={styles.tagError} role="alert">
                      {visibleTagResult.error}{' '}
                      <button type="button" onClick={() => {
                        setTagResult(null);
                        setTagRetry(value => value + 1);
                      }}>Повторить</button>
                    </p>
                  )}
                </div>
              </section>
            </div>
          </>
        )}
      </div>
    </main>
  );
}
