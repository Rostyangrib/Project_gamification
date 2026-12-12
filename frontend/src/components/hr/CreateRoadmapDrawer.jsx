import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../../api/client.js';
import { CloseIcon, RouteIcon } from '../DashboardIcons.jsx';
import { formatDateRu, pluralizeRu } from '../../utils/hrCompetencies.js';
import { ROADMAP_STATUS_LABELS, getTodayIsoDate } from '../../utils/hrRoadmaps.js';
import styles from '../../styles/HrWorkspace.module.css';

const SELECTABLE_ROLES = new Set(['user', 'manager']);

export default function CreateRoadmapDrawer({
  open,
  onClose,
  employees = [],
  staffingRoles = [],
  defaultUserId = null,
  defaultRoleId = null,
  lockEmployee = false,
  lockRole = false,
  onCreated = null,
}) {
  const api = useApi();
  const navigate = useNavigate();

  const [userId, setUserId] = useState('');
  const [roleId, setRoleId] = useState('');
  const [startDate, setStartDate] = useState(getTodayIsoDate());
  const [includeOptional, setIncludeOptional] = useState(false);
  const [notes, setNotes] = useState('');

  const [preview, setPreview] = useState(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const visibleEmployees = useMemo(
    () => (employees || []).filter((e) => !e.role || SELECTABLE_ROLES.has(e.role)),
    [employees],
  );

  useEffect(() => {
    if (!open) return;
    setUserId(defaultUserId ? String(defaultUserId) : '');
    setRoleId(defaultRoleId ? String(defaultRoleId) : '');
    setStartDate(getTodayIsoDate());
    setIncludeOptional(false);
    setNotes('');
    setPreview(null);
    setPreviewError('');
  }, [open, defaultUserId, defaultRoleId]);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !submitting) onClose?.();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, submitting, onClose]);

  useEffect(() => {
    if (!open || !userId || !roleId) {
      setPreview(null);
      setPreviewError('');
      return undefined;
    }
    const controller = new AbortController();
    setPreviewLoading(true);
    setPreviewError('');
    api.post(
      '/hr/roadmaps/preview',
      {
        user_id: Number(userId),
        target_role_id: Number(roleId),
        start_date: startDate || getTodayIsoDate(),
        include_optional_competencies: includeOptional,
      },
      { signal: controller.signal },
    ).then((data) => {
      if (!controller.signal.aborted) setPreview(data);
    }).catch((err) => {
      if (!controller.signal.aborted) {
        setPreview(null);
        setPreviewError(err?.message || 'Не удалось рассчитать предпросмотр маршрута');
      }
    }).finally(() => {
      if (!controller.signal.aborted) setPreviewLoading(false);
    });
    return () => controller.abort();
  }, [open, api, userId, roleId, startDate, includeOptional]);

  if (!open) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!userId || !roleId) {
      toast.error('Выберите сотрудника и целевую должность');
      return;
    }
    setSubmitting(true);
    try {
      const created = await api.post('/hr/roadmaps', {
        user_id: Number(userId),
        target_role_id: Number(roleId),
        start_date: startDate || getTodayIsoDate(),
        include_optional_competencies: includeOptional,
        notes: notes.trim(),
      });
      toast.success('Черновик карты развития сформирован');
      onCreated?.(created);
      onClose?.();
      navigate(`/hr/roadmaps/${created.id}`);
    } catch (err) {
      toast.error(err?.message || 'Не удалось сформировать карту развития');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className={styles.backdrop}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !submitting) onClose?.();
      }}
    >
      <div
        className={styles.drawer}
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-roadmap-drawer-title"
      >
        <div className={styles.drawerHeader}>
          <div className={styles.drawerTitleWrap}>
            <h2 id="create-roadmap-drawer-title" className={styles.drawerTitle}>
              Сформировать карту развития
            </h2>
            <p className={styles.drawerSubtitle}>
              Черновик строится автоматически по пробелам компетенций (сбалансированный каскад).
            </p>
          </div>
          <button
            type="button"
            className={styles.iconBtn}
            onClick={onClose}
            disabled={submitting}
            aria-label="Закрыть панель"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <form className={styles.drawerBody} onSubmit={handleSubmit}>
          <label className={styles.field}>
            <span className={styles.fieldLabel}>Сотрудник или кандидат</span>
            <select
              className={styles.select}
              value={userId}
              disabled={lockEmployee || submitting}
              onChange={(e) => setUserId(e.target.value)}
              required
            >
              <option value="">Выберите сотрудника…</option>
              {visibleEmployees.map((emp) => (
                <option key={emp.id} value={String(emp.id)}>
                  {[emp.name || emp.email, emp.department].filter(Boolean).join(' · ')}
                </option>
              ))}
            </select>
          </label>

          <label className={styles.field}>
            <span className={styles.fieldLabel}>Целевая штатная должность</span>
            <select
              className={styles.select}
              value={roleId}
              disabled={lockRole || submitting}
              onChange={(e) => setRoleId(e.target.value)}
              required
            >
              <option value="">Выберите должность…</option>
              {staffingRoles.map((role) => (
                <option key={role.id} value={String(role.id)}>
                  {[role.title, role.department_name].filter(Boolean).join(' · ')}
                </option>
              ))}
            </select>
          </label>

          <label className={styles.field}>
            <span className={styles.fieldLabel}>Плановая дата старта</span>
            <input
              type="date"
              className={styles.input}
              value={startDate}
              disabled={submitting}
              onChange={(e) => setStartDate(e.target.value)}
              required
            />
          </label>

          <label className={styles.roadmapCheckboxRow}>
            <input
              type="checkbox"
              checked={includeOptional}
              disabled={submitting}
              onChange={(e) => setIncludeOptional(e.target.checked)}
            />
            <span>Включить желательные компетенции должности</span>
          </label>

          <label className={styles.field}>
            <span className={styles.fieldLabel}>Комментарий (необязательно)</span>
            <textarea
              className={styles.textarea}
              rows={2}
              value={notes}
              disabled={submitting}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Цель адаптации, особые договорённости…"
            />
          </label>

          {previewLoading && (
            <div className={styles.roadmapPreviewBox} aria-busy="true">
              <span className={styles.roadmapPreviewMeta}>Расчёт шагов и сроков…</span>
            </div>
          )}

          {previewError && (
            <div className={styles.roadmapPreviewWarn} role="alert">
              {previewError}
            </div>
          )}

          {!previewLoading && preview && (
            <div className={styles.roadmapPreviewBox}>
              <div className={styles.roadmapPreviewFacts}>
                <span>
                  Готовность сейчас:{' '}
                  <strong className={styles.tabular}>
                    {preview.initial_readiness_percent == null ? '—' : `${preview.initial_readiness_percent}%`}
                  </strong>
                </span>
                <span>
                  Шагов:{' '}
                  <strong className={styles.tabular}>{preview.items.length}</strong>
                </span>
                <span>
                  Плановый срок:{' '}
                  <strong className={styles.tabular}>
                    {formatDateRu(preview.start_date)} – {formatDateRu(preview.target_date)}
                  </strong>
                </span>
              </div>

              {!preview.is_assigned_to_role && (
                <p className={styles.roadmapPreviewMeta}>
                  Сотрудник сейчас не назначен на эту должность — будет создан черновик без изменения штатного расписания.
                </p>
              )}

              {preview.items.length === 0 && (
                <p className={styles.roadmapPreviewMeta}>
                  Все обязательные компетенции уже закрыты — черновик создастся пустым, шаги можно добавить вручную.
                </p>
              )}

              {preview.existing_plan && (
                <div className={styles.roadmapPreviewWarn}>
                  <span>
                    Уже есть маршрут ({ROADMAP_STATUS_LABELS[preview.existing_plan.status] || preview.existing_plan.status},{' '}
                    {preview.existing_plan.total_items}{' '}
                    {pluralizeRu(preview.existing_plan.total_items, 'шаг', 'шага', 'шагов')}).
                  </span>{' '}
                  <Link
                    to={`/hr/roadmaps/${preview.existing_plan.id}`}
                    className={styles.roadmapTaskLink}
                    onClick={onClose}
                  >
                    Открыть существующий
                  </Link>
                </div>
              )}
            </div>
          )}

          <div className={styles.drawerFooter}>
            <button
              type="button"
              className={styles.secondaryBtn}
              disabled={submitting}
              onClick={onClose}
            >
              Отмена
            </button>
            <button
              type="submit"
              className={styles.primaryBtn}
              disabled={submitting || !userId || !roleId}
            >
              <RouteIcon size={16} />
              <span>{submitting ? 'Формирование…' : 'Сформировать черновик'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
