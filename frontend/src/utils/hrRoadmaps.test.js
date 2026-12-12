import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ROADMAP_ITEM_STATUS_LABELS,
  ROADMAP_PHASE_LABELS,
  ROADMAP_STATUS_LABELS,
  buildGanttTimeline,
  computeBarPosition,
  computeGanttBarGeometry,
  computePhaseSpan,
  formatDateRangeRu,
  formatGanttDueDate,
  formatRoadmapBadgeText,
  groupItemsByPhase,
} from './hrRoadmaps.js';

test('labels cover all roadmap phases and statuses', () => {
  assert.equal(ROADMAP_PHASE_LABELS.documents, 'Документы и допуски');
  assert.equal(ROADMAP_PHASE_LABELS.theory, 'Теория и ТБ (Moodle)');
  assert.equal(ROADMAP_PHASE_LABELS.practice, 'Практические задания');
  assert.equal(ROADMAP_PHASE_LABELS.mentorship, 'Опыт и наставничество');
  assert.equal(ROADMAP_STATUS_LABELS.draft, 'Черновик');
  assert.equal(ROADMAP_STATUS_LABELS.active, 'Активен');
  assert.equal(ROADMAP_ITEM_STATUS_LABELS.completed, 'Выполнено');
});

test('computeBarPosition handles normal spans, out-of-bounds dates, and zero-day duration', () => {
  const normal = computeBarPosition('2026-03-01', '2026-03-21', '2026-03-06', '2026-03-16');
  assert.equal(normal.leftPercent, 25);
  assert.equal(normal.widthPercent, 50);

  const zeroDuration = computeBarPosition('2026-03-01', '2026-03-01', '2026-03-01', '2026-03-01');
  assert.ok(zeroDuration.leftPercent >= 0 && zeroDuration.widthPercent >= 6);

  const outside = computeBarPosition('2026-03-10', '2026-03-20', '2026-03-01', '2026-03-30');
  assert.equal(outside.leftPercent, 0);
  assert.equal(outside.widthPercent, 100);

  const lateSingle = computeBarPosition('2026-03-01', '2026-03-31', '2026-03-31', '2026-03-31');
  assert.ok(lateSingle.leftPercent + lateSingle.widthPercent <= 100.01);
});

test('groupItemsByPhase keeps fixed order and omits empty phases', () => {
  const groups = groupItemsByPhase([
    { id: 1, phase: 'mentorship', status: 'pending' },
    { id: 2, phase: 'documents', status: 'completed' },
    { id: 3, phase: 'documents', status: 'skipped' },
    { id: 4, phase: 'practice', status: 'in_progress' },
  ]);

  assert.deepEqual(groups.map((g) => g.phase), ['documents', 'practice', 'mentorship']);
  assert.equal(groups[0].completedCount, 1);
  assert.equal(groups[0].totalCount, 1);
});

test('formatDateRangeRu and formatRoadmapBadgeText produce concise strings', () => {
  assert.equal(formatDateRangeRu('2026-03-01', '2026-03-14'), '01.03 – 14.03');
  assert.equal(formatDateRangeRu('2026-03-05', '2026-03-05'), '05.03');
  assert.equal(formatDateRangeRu(null, null), '—');
  assert.equal(formatRoadmapBadgeText({ status: 'draft' }), 'Маршрут · Черновик');
  assert.equal(
    formatRoadmapBadgeText({ status: 'active', completed_items: 2, total_items: 5 }),
    'Маршрут · 2/5',
  );
  assert.equal(formatGanttDueDate('2026-06-25'), '25 июн');
});

test('buildGanttTimeline builds aligned day and week grids with weekend shading and today marker', () => {
  const plan = {
    start_date: '2026-06-22',
    target_date: '2026-07-05',
    items: [
      { id: 1, phase: 'documents', status: 'completed', planned_start_at: '2026-06-22', due_date: '2026-06-25' },
      { id: 2, phase: 'theory', status: 'in_progress', planned_start_at: '2026-06-26', due_date: '2026-07-05' },
    ],
  };

  const dayGrid = buildGanttTimeline(plan, 'day', '2026-06-27');
  assert.equal(dayGrid.scale, 'day');
  assert.equal(dayGrid.columns.length % 7, 0);
  assert.equal(dayGrid.groups.reduce((acc, g) => acc + g.span, 0), dayGrid.columns.length);
  assert.ok(dayGrid.groups.every((g) => !g.label.includes('Нед.')));
  assert.ok(dayGrid.columns.some((c) => c.isWeekend));
  assert.ok(dayGrid.columns.some((c) => c.isToday && c.key === '2026-06-27'));
  assert.ok(dayGrid.todayOffsetPx > 0 && dayGrid.todayOffsetPx < dayGrid.totalWidthPx);

  const bar1 = computeGanttBarGeometry(dayGrid, '2026-06-22', '2026-06-25');
  const bar2 = computeGanttBarGeometry(dayGrid, '2026-06-26', '2026-07-05');
  assert.equal(bar1.widthPx, 4 * dayGrid.colWidthPx);
  assert.equal(bar2.leftPx, bar1.leftPx + bar1.widthPx);

  const weekGrid = buildGanttTimeline(plan, 'week', '2026-06-27');
  assert.equal(weekGrid.scale, 'week');
  assert.equal(weekGrid.groups.reduce((acc, g) => acc + g.span, 0), weekGrid.columns.length);
  assert.ok(weekGrid.todayOffsetPx !== null);

  const span = computePhaseSpan(plan.items);
  assert.deepEqual(span, { startIso: '2026-06-22', endIso: '2026-07-05' });
});
