import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  BookIcon,
  ChecklistIcon,
  ChevronIcon,
  ClockIcon,
  DocumentIcon,
  PlusIcon,
} from '../DashboardIcons.jsx';
import { getInitials } from '../../utils/hrCompetencies.js';
import {
  ROADMAP_ITEM_STATUS_LABELS,
  buildGanttTimeline,
  computeGanttBarGeometry,
  computePhaseSpan,
  formatDateRangeRu,
  formatGanttDueDate,
  groupItemsByPhase,
} from '../../utils/hrRoadmaps.js';
import styles from '../../styles/HrWorkspace.module.css';

const PHASE_ICONS = {
  documents: DocumentIcon,
  theory: BookIcon,
  practice: ChecklistIcon,
  mentorship: ClockIcon,
};

function getMarkerClass(item) {
  if (item.status === 'completed') return styles.ganttMarkerDone;
  if (item.status === 'skipped') return styles.ganttMarkerSkipped;
  if (item.is_overdue) return styles.ganttMarkerOverdue;
  if (item.status === 'in_progress') return styles.ganttMarkerProgress;
  return styles.ganttMarkerPending;
}

function getBarClass(item) {
  if (item.status === 'completed') return styles.ganttBarDone;
  if (item.status === 'skipped') return styles.ganttBarSkipped;
  if (item.is_overdue) return styles.ganttBarOverdue;
  if (item.status === 'in_progress') return styles.ganttBarProgress;
  return styles.ganttBarPending;
}

function mentorInitials(name) {
  if (!name) return '';
  const parts = String(name).trim().split(/\s+/);
  return getInitials(parts[0], parts[1], name);
}

export default function RoadmapGantt({
  plan,
  mode = 'employee',
  scale = 'day',
  scrollSignal = 0,
  busy = false,
  onEditItem = null,
  onAddItem = null,
}) {
  const navigate = useNavigate();
  const scrollRef = useRef(null);
  const [collapsedPhases, setCollapsedPhases] = useState({});
  const [hoveredRowKey, setHoveredRowKey] = useState(null);

  const groups = useMemo(() => groupItemsByPhase(plan?.items || []), [plan?.items]);
  const timeline = useMemo(() => buildGanttTimeline(plan, scale), [plan, scale]);

  // Плоский список строк (фазы + видимые шаги) для 100% синхронизации высот левой и правой панелей
  const rows = useMemo(() => {
    const list = [];
    for (const group of groups) {
      const span = computePhaseSpan(group.items);
      list.push({
        type: 'phase',
        key: `phase-${group.phase}`,
        phase: group.phase,
        label: group.label,
        completedCount: group.completedCount,
        totalCount: group.totalCount,
        allDone: group.totalCount > 0 && group.completedCount === group.totalCount,
        span,
      });
      if (!collapsedPhases[group.phase]) {
        for (const item of group.items) {
          list.push({
            type: 'item',
            key: `item-${item.id ?? `${item.order_index}-${item.title}`}`,
            item,
          });
        }
      }
    }
    return list;
  }, [groups, collapsedPhases]);

  // Автопрокрутка к «Сегодня» или к началу плана при открытии/переключении масштаба
  useEffect(() => {
    const container = scrollRef.current;
    if (!container || !timeline) return;
    let targetX = 0;
    if (scrollSignal > 0 && timeline.todayOffsetPx !== null) {
      targetX = Math.max(0, timeline.todayOffsetPx - container.clientWidth * 0.38);
    } else if (plan?.start_date) {
      const startGeom = computeGanttBarGeometry(timeline, plan.start_date, plan.start_date);
      if (startGeom) {
        targetX = Math.max(0, startGeom.leftPx - 56);
      }
    } else if (timeline.todayOffsetPx !== null) {
      targetX = Math.max(0, timeline.todayOffsetPx - container.clientWidth * 0.35);
    }
    container.scrollTo({ left: targetX, behavior: scrollSignal > 0 ? 'smooth' : 'auto' });
  }, [timeline, plan?.start_date, scrollSignal]);

  const togglePhase = (phase) => {
    setCollapsedPhases((prev) => ({ ...prev, [phase]: !prev[phase] }));
  };

  const canClickToEdit = Boolean(
    onEditItem &&
      ((mode === 'hr' && plan?.status !== 'archived') ||
        (mode === 'manager' && plan?.status === 'active')),
  );

  const handleRowActivate = (item) => {
    if (busy) return;
    if (canClickToEdit) {
      onEditItem(item);
      return;
    }
    if (mode === 'employee' && item.linked_task_id) {
      navigate(`/tasks/${item.linked_task_id}`);
    }
  };

  if (groups.length === 0) {
    return (
      <div className={styles.emptyState}>
        <p className={styles.emptyText}>
          В этой карте развития пока нет шагов для отображения на диаграмме Ганта.
        </p>
      </div>
    );
  }

  return (
    <div className={styles.ganttFrame} aria-busy={busy}>
      {/* Левая закреплённая колонка: фазы и шаги */}
      <div className={styles.ganttLeftPane}>
        <div className={styles.ganttLeftHeader}>
          <span className={styles.ganttLeftHeaderTitle}>Шаг / Фаза</span>
          <div className={styles.ganttLeftHeaderRight}>
            <span>Срок</span>
            {mode === 'hr' && plan?.status !== 'archived' && onAddItem && (
              <button
                type="button"
                className={styles.ganttAddBtn}
                onClick={onAddItem}
                title="Добавить шаг"
                aria-label="Добавить шаг в карту развития"
              >
                <PlusIcon size={14} />
              </button>
            )}
          </div>
        </div>

        <div className={styles.ganttLeftBody}>
          {rows.map((row) => {
            const isHovered = hoveredRowKey === row.key;
            if (row.type === 'phase') {
              const PhaseIcon = PHASE_ICONS[row.phase] || ChecklistIcon;
              const isCollapsed = Boolean(collapsedPhases[row.phase]);
              return (
                <button
                  key={row.key}
                  type="button"
                  className={`${styles.ganttLeftRow} ${styles.ganttLeftPhaseRow} ${
                    isHovered ? styles.ganttRowHover : ''
                  }`}
                  aria-expanded={!isCollapsed}
                  onMouseEnter={() => setHoveredRowKey(row.key)}
                  onMouseLeave={() => setHoveredRowKey(null)}
                  onClick={() => togglePhase(row.phase)}
                >
                  <span className={styles.ganttPhaseChevron} aria-hidden="true">
                    <ChevronIcon direction={isCollapsed ? 'right' : 'down'} size={14} />
                  </span>
                  <span className={styles.ganttPhaseMiniIcon} aria-hidden="true">
                    <PhaseIcon size={15} />
                  </span>
                  <span className={styles.ganttLeftPhaseLabel}>{row.label}</span>
                  <span className={`${styles.ganttLeftPhaseCount} ${styles.tabular}`}>
                    {row.completedCount}/{row.totalCount}
                  </span>
                </button>
              );
            }

            const { item } = row;
            const clickable = canClickToEdit || (mode === 'employee' && Boolean(item.linked_task_id));
            return (
              <div
                key={row.key}
                role={clickable ? 'button' : undefined}
                tabIndex={clickable ? 0 : undefined}
                className={`${styles.ganttLeftRow} ${styles.ganttLeftItemRow} ${
                  clickable ? styles.ganttRowClickable : ''
                } ${item.status === 'skipped' ? styles.roadmapRowSkipped : ''} ${
                  isHovered ? styles.ganttRowHover : ''
                }`}
                onMouseEnter={() => setHoveredRowKey(row.key)}
                onMouseLeave={() => setHoveredRowKey(null)}
                onClick={() => clickable && handleRowActivate(item)}
                onKeyDown={(e) => {
                  if (clickable && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    handleRowActivate(item);
                  }
                }}
                title={`${item.title}${item.competency_name ? ` · ${item.competency_name}` : ''}`}
              >
                <span className={`${styles.ganttStatusMarker} ${getMarkerClass(item)}`} aria-hidden="true" />
                <span className={styles.ganttLeftItemTitle}>{item.title}</span>
                <span
                  className={`${styles.ganttLeftDueDate} ${styles.tabular} ${
                    item.is_overdue ? styles.roadmapDateOverdue : ''
                  }`}
                >
                  {formatGanttDueDate(item.due_date)}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Правая прокручиваемая временная шкала */}
      <div ref={scrollRef} className={styles.ganttRightScroll}>
        <div className={styles.ganttCanvas} style={{ width: `${timeline.totalWidthPx}px` }}>
          {/* 2-уровневая шапка календаря */}
          <div className={styles.ganttCalendarHeader}>
            <div className={styles.ganttHeaderTopRow}>
              {timeline.groups.map((grp) => (
                <div
                  key={grp.key}
                  className={styles.ganttHeaderGroupCell}
                  style={{ width: `${grp.span * timeline.colWidthPx}px` }}
                >
                  {grp.label}
                </div>
              ))}
            </div>
            <div className={styles.ganttHeaderBottomRow}>
              {timeline.columns.map((col) => (
                <div
                  key={col.key}
                  className={`${styles.ganttHeaderColCell} ${col.isWeekend ? styles.ganttHeaderWeekend : ''} ${
                    col.isToday ? styles.ganttHeaderToday : ''
                  }`}
                  style={{ width: `${timeline.colWidthPx}px` }}
                  title={col.isToday ? 'Сегодня' : undefined}
                >
                  {col.isToday ? (
                    <span className={styles.ganttHeaderTodayBadge}>{col.label}</span>
                  ) : (
                    <span>{col.label}</span>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Тело сетки: фоновые колонки, линия «Сегодня» и полосы задач */}
          <div className={styles.ganttGridBody}>
            <div className={styles.ganttGridBackdrop} aria-hidden="true">
              {timeline.columns.map((col) => (
                <div
                  key={col.key}
                  className={`${styles.ganttGridCol} ${col.isWeekend ? styles.ganttWeekendCol : ''}`}
                  style={{ width: `${timeline.colWidthPx}px` }}
                />
              ))}
            </div>

            {timeline.todayOffsetPx !== null && (
              <div
                className={styles.ganttTodayLine}
                style={{ left: `${timeline.todayOffsetPx}px` }}
                aria-hidden="true"
              />
            )}

            {rows.map((row) => {
              const isHovered = hoveredRowKey === row.key;
              if (row.type === 'phase') {
                const phaseGeom = row.span
                  ? computeGanttBarGeometry(timeline, row.span.startIso, row.span.endIso)
                  : null;
                return (
                  <div
                    key={row.key}
                    className={`${styles.ganttTrackRow} ${styles.ganttTrackPhaseRow} ${
                      isHovered ? styles.ganttRowHover : ''
                    }`}
                    onMouseEnter={() => setHoveredRowKey(row.key)}
                    onMouseLeave={() => setHoveredRowKey(null)}
                  >
                    {phaseGeom && (
                      <div
                        className={`${styles.ganttPhaseBar} ${
                          row.allDone ? styles.ganttPhaseBarDone : ''
                        }`}
                        style={{
                          left: `${phaseGeom.leftPx}px`,
                          width: `${phaseGeom.widthPx}px`,
                        }}
                        title={`${row.label}: ${formatDateRangeRu(row.span.startIso, row.span.endIso)}`}
                      />
                    )}
                  </div>
                );
              }

              const { item } = row;
              const geom = computeGanttBarGeometry(timeline, item.planned_start_at, item.due_date);
              const clickable = canClickToEdit || (mode === 'employee' && Boolean(item.linked_task_id));
              const moodlePct =
                item.item_type === 'moodle_course' &&
                item.status !== 'completed' &&
                item.moodle_progress > 0 &&
                item.moodle_progress < 100
                  ? Math.round(item.moodle_progress)
                  : null;

              const tooltipParts = [
                item.title,
                formatDateRangeRu(item.planned_start_at, item.due_date),
                ROADMAP_ITEM_STATUS_LABELS[item.status] || item.status,
                item.mentor_name ? `Наставник: ${item.mentor_name}` : null,
                canClickToEdit ? 'Нажмите для изменения сроков' : null,
              ].filter(Boolean);

              return (
                <div
                  key={row.key}
                  className={`${styles.ganttTrackRow} ${isHovered ? styles.ganttRowHover : ''}`}
                  onMouseEnter={() => setHoveredRowKey(row.key)}
                  onMouseLeave={() => setHoveredRowKey(null)}
                >
                  {geom && (
                    <div
                      className={styles.ganttBarAnchor}
                      style={{ left: `${geom.leftPx}px` }}
                    >
                      <button
                        type="button"
                        className={`${styles.ganttTaskBar} ${getBarClass(item)} ${
                          clickable ? styles.ganttTaskBarInteractive : ''
                        }`}
                        style={{ width: `${geom.widthPx}px` }}
                        disabled={!clickable || busy}
                        onClick={() => handleRowActivate(item)}
                        title={tooltipParts.join(' · ')}
                        aria-label={tooltipParts.join(', ')}
                      >
                        {moodlePct !== null && (
                          <span
                            className={styles.ganttBarInnerProgress}
                            style={{ width: `${moodlePct}%` }}
                          />
                        )}
                      </button>

                      <div className={styles.ganttBarTrailing}>
                        {item.mentor_name && (
                          <span
                            className={styles.ganttMentorAvatar}
                            title={`Наставник: ${item.mentor_name}`}
                            aria-hidden="true"
                          >
                            {mentorInitials(item.mentor_name)}
                          </span>
                        )}
                        <span className={styles.ganttBarCaption}>{item.title}</span>
                        {moodlePct !== null && (
                          <span className={`${styles.ganttBarMeta} ${styles.tabular}`}>{moodlePct}%</span>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
