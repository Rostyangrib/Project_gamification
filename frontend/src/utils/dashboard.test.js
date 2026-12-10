import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCalendarGrid, competitionProgress, competitionState, countdownParts, filterCompetitionTasks, leaderboardPath, localDateKey, pluralize, pluralizeWord, taskPath } from './dashboard.js';

test('calendar grid contains six complete weeks and adjacent-month days', () => {
  const grid = buildCalendarGrid(new Date(2025, 2, 1));
  assert.equal(grid.length, 42);
  assert.equal(grid[0].key, '2025-02-24');
  assert.equal(grid[41].key, '2025-04-06');
});

test('local date parsing preserves naive backend calendar dates', () => {
  assert.equal(localDateKey('2025-03-12T18:00:00'), '2025-03-12');
});

test('competition selection filters related tasks', () => {
  const tasks = [{ id: 1, competition_id: 2 }, { id: 2, competition_id: 3 }, { id: 3, competition_id: null }];
  assert.deepEqual(filterCompetitionTasks(tasks, '2'), [tasks[0]]);
  assert.deepEqual(filterCompetitionTasks(tasks, ''), []);
  assert.deepEqual(filterCompetitionTasks(tasks, null), []);
});

test('competition progress and states handle boundaries', () => {
  const competition = { start_date: '2025-03-01T00:00:00Z', end_date: '2025-03-31T00:00:00Z' };
  assert.equal(competitionState(competition, new Date('2025-03-16T00:00:00Z')), 'active');
  assert.equal(competitionProgress(competition, new Date('2025-03-16T00:00:00Z')), 50);
  assert.equal(competitionState(competition, new Date('2025-04-01T00:00:00Z')), 'finished');
});

test('countdown exposes all display units and expires at zero', () => {
  const parts = countdownParts('2025-03-13T04:27:19Z', new Date('2025-03-12T00:00:00Z'));
  assert.deepEqual(parts, { expired: false, days: 1, hours: 4, minutes: 27, seconds: 19 });
  assert.equal(countdownParts('2025-03-11T00:00:00Z', new Date('2025-03-12T00:00:00Z')).expired, true);
});

test('rating and task actions build real application routes', () => {
  assert.equal(leaderboardPath(17), '/leaderboards?competitionId=17');
  assert.equal(taskPath(42), '/tasks/42');
});

test('pluralize handles Russian noun inflections correctly', () => {
  const dayForms = ['день', 'дня', 'дней'];
  assert.equal(pluralizeWord(1, dayForms), 'день');
  assert.equal(pluralizeWord(2, dayForms), 'дня');
  assert.equal(pluralizeWord(5, dayForms), 'дней');
  assert.equal(pluralizeWord(11, dayForms), 'дней');
  assert.equal(pluralizeWord(21, dayForms), 'день');
  assert.equal(pluralizeWord(24, dayForms), 'дня');

  const pointForms = ['балл', 'балла', 'баллов'];
  assert.equal(pluralize(1, pointForms), '1 балл');
  assert.equal(pluralize(4, pointForms), '4 балла');
  assert.equal(pluralize(10, pointForms), '10 баллов');
});

