import test from 'node:test';
import assert from 'node:assert/strict';
import { filterComparisonRows, sortComparisonRows, computeComparisonSummary, formatCellFact } from './hrGapAnalysis.js';

const rows = [
  { user_id: 1, name: 'Павел', email: 'p@mail.ru', department_id: 4, department: 'Цех',
    is_assigned_to_role: true, readiness_status: 'partial', readiness_percent: 36, gaps_summary: { total_blocking_gaps: 2 } },
  { user_id: 2, name: 'Анна', department_id: 5, readiness_status: 'gap', readiness_percent: null, gaps_summary: { total_blocking_gaps: 1 } },
  { user_id: 3, name: 'Яков', department_id: 4, readiness_status: 'ready', readiness_percent: 100, gaps_summary: { total_blocking_gaps: 0 } },
];

test('scopes, search, department and status combine', () => {
  const ids = (filters) => filterComparisonRows(rows, filters).map((r) => r.user_id);
  assert.deepEqual(ids({ scope: 'assigned', search: ' ЦЕХ ' }), [1]);
  assert.deepEqual(ids({ scope: 'candidates', departmentId: '4' }), [3]);
  assert.deepEqual(ids({ search: '@MAIL' }), [1]);
  assert.deepEqual(ids({ scope: 'selected', selectedIds: new Set([1, 2]), status: 'gap' }), [2]);
  assert.deepEqual(ids({ search: 'анна', status: 'partial' }), []);
});

test('sorting preserves input and puts null readiness last', () => {
  const ids = (sort) => sortComparisonRows(rows, sort).map((r) => r.user_id);
  assert.deepEqual(ids(), [3, 1, 2]);
  assert.deepEqual(ids('gaps'), [3, 2, 1]);
  assert.deepEqual(ids('name'), [2, 1, 3]);
  assert.equal(rows[0].user_id, 1);
});

test('summary excludes missing percentages', () => {
  assert.deepEqual(computeComparisonSummary(rows), { ready: 1, partial: 1, gap: 1, average: 68 });
  assert.equal(computeComparisonSummary([]).average, null);
});

test('cell shows remaining target or bonus', () => {
  assert.equal(formatCellFact({ status: 'reached', strength_bonus_points: 2 }), '+2 б.');
  assert.equal(formatCellFact({ status: 'missing' }), 'Пробел');
  const comp = { status: 'in_progress', mandatory_total: 2, mandatory_done: 1 };
  assert.equal(formatCellFact(comp), '1/2 обяз.');
  assert.equal(formatCellFact({ ...comp, mandatory_done: 2, min_optional_points: 8, optional_points_earned: 4 }), '4/8 б.');
  assert.equal(formatCellFact({ ...comp, mandatory_done: 2, min_optional_count: 2, optional_done_count: 1 }), '1/2 доп.');
});
