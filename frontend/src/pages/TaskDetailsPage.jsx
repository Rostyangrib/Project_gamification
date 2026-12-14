import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { ChevronIcon } from '../components/DashboardIcons.jsx';
import TaskComplexity from '../components/TaskComplexity.jsx';
import styles from '../styles/TaskDetailsPage.module.css';

const dateFormatter = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'long', timeStyle: 'short' });
const numberFormatter = new Intl.NumberFormat('ru-RU');

export default function TaskDetailsPage() {
  const { taskId } = useParams();
  const navigate = useNavigate();
  const api = useApi();
  const { isAuthenticated } = useAuth();
  const [task, setTask] = useState(null);
  const [statuses, setStatuses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => { if (!isAuthenticated) navigate('/login', { replace: true }); }, [isAuthenticated, navigate]);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    setTask(null);
    Promise.all([api.get(`/tasks/${taskId}`), api.get('/task-statuses')])
      .then(([found, taskStatuses]) => {
        if (!active) return;
        if (!found) throw new Error('Задание не найдено или недоступно');
        setTask(found);
        setStatuses(taskStatuses || []);
      })
      .catch((loadError) => { if (active) setError(loadError.message || 'Не удалось загрузить задание'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [api, taskId]);

  const status = useMemo(() => statuses.find((item) => item.id === task?.status_id), [statuses, task]);
  if (!isAuthenticated) return null;

  const hasPoints = task?.estimated_points != null && task.estimated_points !== '' && Number.isFinite(Number(task.estimated_points));

  return (
    <main className={styles.page}>
      <button className={styles.back} onClick={() => navigate(-1)}><ChevronIcon direction="left" size={19}/>Назад</button>
      <article className={styles.card}>
        {loading ? <div className={styles.state}>Загрузка задания…</div> : error ? <div className={`${styles.state} ${styles.error}`} role="alert">{error}</div> : <>
          <div className={styles.header}><div><h1 className="platform-page-title">{task.title}</h1></div><span className={styles.status}>{status?.name || 'Статус не указан'}</span></div>
          <dl>
            <div><dt>Срок выполнения</dt><dd>{task.due_date ? dateFormatter.format(new Date(task.due_date)) : 'Не указан'}</dd></div>
            <div><dt>Баллы</dt><dd>{hasPoints ? numberFormatter.format(Number(task.estimated_points)) : 'Не указаны'}</dd></div>
            <div><dt>Тип</dt><dd>{task.tags?.map((tag) => tag.name).join(', ') || 'Индивидуальное задание'}</dd></div>
          </dl>
          <section><h2>Описание</h2><p>{task.description || 'Описание задания не добавлено.'}</p></section>
          {task.ai_analysis_metadata?.breakdown && (
            <div className={styles.complexity}><TaskComplexity analysis={task.ai_analysis_metadata} /></div>
          )}
          {task.points_adjustment_reason && (
            <section>
              <h2>Причина корректировки баллов</h2>
              <p>{task.points_adjustment_reason}</p>
            </section>
          )}
        </>}
      </article>
    </main>
  );
}
