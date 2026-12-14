import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  BookIcon,
  CheckIcon,
  ChecklistIcon,
  ClockIcon,
  DocumentIcon,
  EditIcon,
  GanttIcon,
  ListIcon,
  TrashIcon,
} from '../DashboardIcons.jsx';
import {
  computeBarPosition,
  formatDateRangeRu,
  groupItemsByPhase,
} from '../../utils/hrRoadmaps.js';
import RoadmapGantt from './RoadmapGantt.jsx';
import styles from '../../styles/HrWorkspace.module.css';

const ITEM_TYPE_ICONS = {
  document: DocumentIcon,
  moodle_course: BookIcon,
  project_task: ChecklistIcon,
  experience: ClockIcon,
};

const PHASE_ICONS = {
  documents: DocumentIcon,
  theory: BookIcon,
  practice: ChecklistIcon,
  mentorship: ClockIcon,
};

function getBarToneClass(item) {
  if (item.status === 'completed') return styles.roadmapBarDone;
  if (item.status === 'skipped') return styles.roadmapBarSkipped;
  if (item.is_overdue) return styles.roadmapBarOverdue;
  if (item.status === 'in_progress') return styles.roadmapBarProgress;
  return styles.roadmapBarPending;
}

const VIEW_STORAGE_KEY = 'roadmap_view_mode';

function readSavedViewMode(fallback) {
  try {
    const saved = window.localStorage.getItem(VIEW_STORAGE_KEY);
    if (saved === 'list' || saved === 'gantt') return saved;
  } catch {
    // ignore storage errors
  }
  return fallback;
}

export default function RoadmapTimeline({
  plan,
  mode = 'employee',
  defaultView = 'gantt',
  busy = false,
  onEditItem = null,
  onConfirmItem = null,
  onDeleteItem = null,
  onAddItem = null,
}) {
  const [viewMode, setViewMode] = useState(() => readSavedViewMode(defaultView));
  const [ganttScale, setGanttScale] = useState('day');
  const [todayScrollSignal, setTodayScrollSignal] = useState(0);

  const handleChangeView = (nextView) => {
    setViewMode(nextView);
    try {
      window.localStorage.setItem(VIEW_STORAGE_KEY, nextView);
    } catch {
      // ignore storage errors
    }
  };

  const groups = useMemo(() => groupItemsByPhase(plan?.items || []), [plan?.items]);

  if (!plan) return null;

  if (groups.length === 0) {
    return (
      <div className={styles.emptyState}>
        <p className={styles.emptyText}>
          В этой карте развития пока нет шагов.
          {mode === 'hr' ? ' Добавьте шаг вручную или проверьте привязанные компетенции должности.' : ''}
        </p>
      </div>
    );
  }

  const canModifyPlan = plan.status !== 'archived';
  const planStart = plan.start_date;
  const planEnd = plan.target_date || plan.start_date;

  return (
    <div className={styles.roadmapTimeline} aria-busy={busy}>
      <div className={styles.roadmapViewBar}>
        <div className={styles.roadmapViewSwitcher} role="tablist" aria-label="Режим отображения карты развития">
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === 'list'}
            className={`${styles.roadmapViewBtn} ${viewMode === 'list' ? styles.roadmapViewBtnActive : ''}`}
            onClick={() => handleChangeView('list')}
          >
            <ListIcon size={15} />
            <span>Список</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={viewMode === 'gantt'}
            className={`${styles.roadmapViewBtn} ${viewMode === 'gantt' ? styles.roadmapViewBtnActive : ''}`}
            onClick={() => handleChangeView('gantt')}
          >
            <GanttIcon size={15} />
            <span>Диаграмма Ганта</span>
          </button>
        </div>

        {viewMode === 'gantt' && (
          <div className={styles.roadmapGanttControls}>
            <div className={styles.roadmapViewSwitcher} role="group" aria-label="Масштаб времени">
              <button
                type="button"
                aria-pressed={ganttScale === 'day'}
                className={`${styles.roadmapViewBtn} ${ganttScale === 'day' ? styles.roadmapViewBtnActive : ''}`}
                onClick={() => setGanttScale('day')}
              >
                Дни
              </button>
              <button
                type="button"
                aria-pressed={ganttScale === 'week'}
                className={`${styles.roadmapViewBtn} ${ganttScale === 'week' ? styles.roadmapViewBtnActive : ''}`}
                onClick={() => setGanttScale('week')}
              >
                Недели
              </button>
            </div>
            <button
              type="button"
              className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
              onClick={() => setTodayScrollSignal((n) => n + 1)}
            >
              Сегодня
            </button>
          </div>
        )}
      </div>

      {viewMode === 'gantt' ? (
        <RoadmapGantt
          plan={plan}
          mode={mode}
          scale={ganttScale}
          scrollSignal={todayScrollSignal}
          busy={busy}
          onEditItem={onEditItem}
          onAddItem={onAddItem}
        />
      ) : (
        groups.map((group) => {
        const PhaseIcon = PHASE_ICONS[group.phase] || ChecklistIcon;
        return (
          <section key={group.phase} className={styles.roadmapPhaseSection} aria-label={group.label}>
            <div className={styles.roadmapPhaseBar}>
              <div className={styles.roadmapPhaseTitleWrap}>
                <span className={styles.roadmapPhaseIcon} aria-hidden="true">
                  <PhaseIcon size={16} />
                </span>
                <h2 className={styles.roadmapPhaseTitle}>{group.label}</h2>
              </div>
              <span className={`${styles.roadmapPhaseCount} ${styles.tabular}`}>
                Выполнено {group.completedCount} из {group.totalCount}
              </span>
            </div>

            <div className={styles.roadmapPhaseList}>
              {group.items.map((item) => {
                const TypeIcon = ITEM_TYPE_ICONS[item.item_type] || ChecklistIcon;
                const { leftPercent, widthPercent } = computeBarPosition(
                  planStart,
                  planEnd,
                  item.planned_start_at,
                  item.due_date,
                );
                const isSkipped = item.status === 'skipped';
                const isDone = item.status === 'completed';

                const canHrEdit = mode === 'hr' && canModifyPlan;
                const canManagerEditDates = mode === 'manager' && plan.status === 'active';
                const canManagerConfirm =
                  mode === 'manager' &&
                  plan.status === 'active' &&
                  !isDone &&
                  !isSkipped &&
                  (item.item_type === 'project_task' || item.item_type === 'experience');
                const canHrQuickConfirm =
                  mode === 'hr' &&
                  plan.status === 'active' &&
                  !isDone &&
                  !isSkipped;

                return (
                  <div
                    key={item.id ?? `${item.order_index}-${item.title}`}
                    className={`${styles.roadmapRow} ${isSkipped ? styles.roadmapRowSkipped : ''}`}
                  >
                    {/* 1. Шаг */}
                    <div className={styles.roadmapStepCol}>
                      <span
                        className={`${styles.roadmapStatusDot} ${
                          isDone
                            ? styles.roadmapDotDone
                            : item.is_overdue
                              ? styles.roadmapDotOverdue
                              : item.status === 'in_progress'
                                ? styles.roadmapDotProgress
                                : styles.roadmapDotPending
                        }`}
                        aria-hidden="true"
                      />
                      <span className={styles.roadmapTypeIcon} aria-hidden="true">
                        <TypeIcon size={16} />
                      </span>
                      <div className={styles.roadmapStepCopy}>
                        <div className={styles.roadmapStepTitleRow}>
                          {item.linked_task_id ? (
                            <Link
                              to={`/tasks/${item.linked_task_id}`}
                              className={`${styles.roadmapStepTitle} ${styles.roadmapStepTitleLink}`}
                              title="Открыть детализацию задания"
                            >
                              {item.title}
                            </Link>
                          ) : (
                            <span className={styles.roadmapStepTitle}>{item.title}</span>
                          )}
                          {item.is_mandatory ? (
                            <span className={styles.roadmapInlineTag}>Обяз.</span>
                          ) : item.points > 0 ? (
                            <span className={`${styles.roadmapInlineTag} ${styles.tabular}`}>
                              +{item.points} б.
                            </span>
                          ) : null}
                          {item.linked_task_id && Number.isFinite(item.linked_task_estimated_points) && (
                            <span
                              className={`${styles.roadmapInlineTag} ${styles.tabular}`}
                              title="Баллы задачи в календаре (оценка ИИ)"
                            >
                              Задача: {item.linked_task_estimated_points} б.
                            </span>
                          )}
                          {item.is_optional_competency && (
                            <span className={styles.roadmapInlineTag}>Желательная</span>
                          )}
                        </div>
                        {item.notes && (
                          <span className={styles.roadmapStepNote}>{item.notes}</span>
                        )}
                      </div>
                    </div>

                    {/* 2. Компетенция (отдельный столбец таблицы) */}
                    <div className={styles.roadmapCompCol}>
                      {item.competency_name ? (
                        <span className={styles.roadmapStepComp}>{item.competency_name}</span>
                      ) : (
                        <span className={styles.roadmapSourceMuted}>—</span>
                      )}
                    </div>

                    {/* 3. Сроки и горизонтальная полоса */}
                    <div className={styles.roadmapDatesCol}>
                      <div className={styles.roadmapDatesHeader}>
                        <span
                          className={`${styles.roadmapDateText} ${styles.tabular} ${
                            item.is_overdue ? styles.roadmapDateOverdue : ''
                          }`}
                        >
                          {formatDateRangeRu(item.planned_start_at, item.due_date)}
                        </span>
                        {item.is_overdue && (
                          <span className={styles.roadmapOverdueLabel}>Просрочен</span>
                        )}
                      </div>
                      <div className={styles.roadmapBarTrack} aria-hidden="true">
                        <span
                          className={`${styles.roadmapBarFill} ${getBarToneClass(item)}`}
                          style={{ left: `${leftPercent}%`, width: `${widthPercent}%` }}
                        />
                      </div>
                    </div>

                    {/* 4. Действия по роли */}
                    <div className={styles.roadmapActionsCol}>
                      {(canManagerConfirm || canHrQuickConfirm) && onConfirmItem && (
                        <button
                          type="button"
                          className={`${styles.iconBtn} ${styles.iconBtnAccent}`}
                          disabled={busy}
                          onClick={() => onConfirmItem(item)}
                          title="Подтвердить выполнение шага"
                          aria-label={`Подтвердить шаг «${item.title}»`}
                        >
                          <CheckIcon size={15} />
                        </button>
                      )}

                      {(canHrEdit || canManagerEditDates) && onEditItem && (
                        <button
                          type="button"
                          className={`${styles.iconBtn} ${styles.iconBtnAccent}`}
                          disabled={busy}
                          onClick={() => onEditItem(item)}
                          title={mode === 'manager' ? 'Изменить сроки и наставника' : 'Изменить шаг'}
                          aria-label={`Изменить шаг «${item.title}»`}
                        >
                          <EditIcon size={15} />
                        </button>
                      )}

                      {canHrEdit && onDeleteItem && (
                        <button
                          type="button"
                          className={`${styles.iconBtn} ${styles.iconBtnAccent}`}
                          disabled={busy}
                          onClick={() => onDeleteItem(item)}
                          title="Удалить шаг"
                          aria-label={`Удалить шаг «${item.title}»`}
                        >
                          <TrashIcon size={15} />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        );
      })
      )}
    </div>
  );
}
