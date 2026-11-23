import test from 'node:test';
import assert from 'node:assert/strict';
import { getCalendarStatusStyle, getStatusStyle } from './taskStatusSemantics.js';

test('calendar uses the same semantic status colors as the admin pipeline', () => {
  assert.equal(getCalendarStatusStyle('todo').dot, '#3b82f6');
  assert.equal(getCalendarStatusStyle('in_progress').dot, '#f59e0b');
  assert.equal(getCalendarStatusStyle('hold done').dot, '#a855f7');
  assert.equal(getCalendarStatusStyle('done').dot, '#10b981');
  assert.equal(getCalendarStatusStyle('wasted').dot, '#f43f5e');
  assert.equal(getCalendarStatusStyle('done').text, '#047857');
  assert.equal(getCalendarStatusStyle('hold done').darkText, '#d8b4fe');
});

test('status codes are normalized and unknown statuses use the neutral fallback', () => {
  assert.equal(getStatusStyle(' HOLD_DONE ').step, 3);
  assert.equal(getCalendarStatusStyle('custom').dot, '#94a3b8');
});
