import test from 'node:test';
import assert from 'node:assert/strict';
import { buildAnalyticsQuery, displayMetricValue, trendLabelIndexes } from './hrAnalytics.js';

test('buildAnalyticsQuery sends one shared filter set and omits empty filters', () => {
  const query = new URLSearchParams(buildAnalyticsQuery({ department: 'IT', grade: '', manager_id: 7 }, 'Asia/Irkutsk'));
  assert.equal(query.get('department'), 'IT');
  assert.equal(query.get('manager_id'), '7');
  assert.equal(query.get('timezone'), 'Asia/Irkutsk');
  assert.equal(query.has('grade'), false);
});

test('displayMetricValue preserves a real zero and hides insufficient values', () => {
  assert.equal(displayMetricValue({ value: 0, data_status: 'sufficient' }), 0);
  assert.equal(displayMetricValue({ value: 0, data_status: 'insufficient' }), null);
  assert.equal(displayMetricValue({ value: null, data_status: 'sufficient' }), null);
});

test('keeps endpoints and leaves room between labels on dense series', () => {
  const plotWidth = 850;
  assert.deepEqual(trendLabelIndexes(0, plotWidth), []);
  assert.deepEqual(trendLabelIndexes(1, plotWidth), [0]);
  assert.deepEqual(trendLabelIndexes(4, plotWidth), [0, 1, 2, 3]);
  for (const days of [14, 30, 31, 90, 366]) {
    const labels = trendLabelIndexes(days, plotWidth);
    assert.equal(labels[0], 0);
    assert.equal(labels.at(-1), days - 1);
    assert.ok(labels.length < days);
    assert.ok(labels.slice(1).every((point, index) =>
      (point - labels[index]) / (days - 1) * plotWidth >= 68,
    ));
  }
});
