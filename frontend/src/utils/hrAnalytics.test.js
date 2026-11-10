import test from 'node:test';
import assert from 'node:assert/strict';
import { buildAnalyticsQuery, displayMetricValue } from './hrAnalytics.js';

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
