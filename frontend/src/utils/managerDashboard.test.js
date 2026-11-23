import test from 'node:test';
import assert from 'node:assert/strict';
import { filterCompetitions, getCompetitionStatus } from './managerDashboard.js';

const now = new Date('2026-09-15T12:00:00Z');
const items = [
  { id: 1, title: 'Прошлый марафон', start_date: '2026-08-01T00:00:00Z', end_date: '2026-08-31T23:59:00Z' },
  { id: 2, title: 'Осенний марафон', start_date: '2026-09-01T00:00:00Z', end_date: '2026-09-30T23:59:00Z' },
  { id: 3, title: 'Зимний марафон', start_date: '2026-12-01T00:00:00Z', end_date: '2026-12-31T23:59:00Z' },
];

test('определяет статус соревнования по датам', () => {
  assert.equal(getCompetitionStatus(items[0], now).key, 'completed');
  assert.equal(getCompetitionStatus(items[1], now).key, 'active');
  assert.equal(getCompetitionStatus(items[2], now).key, 'upcoming');
});

test('совместно применяет поиск и фильтр статуса', () => {
  assert.deepEqual(filterCompetitions(items, { query: 'марафон', status: 'active', now }).map((item) => item.id), [2]);
  assert.deepEqual(filterCompetitions(items, { query: 'зимний', period: 'upcoming', now }).map((item) => item.id), [3]);
});

test('возвращает пустой список для несовместимых фильтров', () => {
  assert.deepEqual(filterCompetitions(items, { query: 'прошлый', status: 'active', now }), []);
});
