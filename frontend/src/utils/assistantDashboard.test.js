import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildDashboardView,
  isFailedResult,
  filterDashboardRows,
  paginateDashboardRows,
  sortDashboardRows,
  summarizeResult,
} from '../mcp/utils/resultDashboard.ts'

test('строит таблицу из реальной коллекции объектов', () => {
  const view = buildDashboardView([{ fullname: 'Анна', progress: 72 }, { fullname: 'Иван', progress: 91 }])
  assert.equal(view.sections.length, 1)
  assert.deepEqual(view.sections[0].columns, ['fullname', 'progress'])
  assert.equal(view.sections[0].rows.length, 2)
  assert.equal(summarizeResult(view.sections[0].rows), 'Получено 2 записей. Данные отображены в панели справа.')
})

test('строит метрики только из возвращённых скалярных значений', () => {
  const view = buildDashboardView({ total: 248, average_time: '5.6 ч' })
  assert.deepEqual(view.stats.map((item) => item.value), ['248', '5.6 ч'])
  assert.equal(view.sections.length, 0)
})

test('фильтрует, сортирует и пагинирует строки текущего результата', () => {
  const rows = [{ name: 'Павел', score: 12 }, { name: 'Анна', score: 30 }, { name: 'Иван', score: 20 }]
  assert.deepEqual(filterDashboardRows(rows, 'анна'), [rows[1]])
  assert.deepEqual(sortDashboardRows(rows, 'score', 'desc').map((row) => row.score), [30, 20, 12])
  assert.deepEqual(paginateDashboardRows(rows, 2, 2), [rows[2]])
})

test('не теряет неизвестный формат и показывает безопасный fallback', () => {
  const result = { nested: { arbitrary: ['value'] } }
  const view = buildDashboardView(result)
  assert.equal(view.sections.length, 0)
  assert.match(view.fallbackText ?? '', /arbitrary/)
})

test('отклоняет ответы без инструмента и ошибки в результатах инструментов', () => {
  const tool = 'core_course_get_courses'
  assert.equal(isFailedResult('Произвольный ответ', []), true)
  assert.equal(isFailedResult({ error: 'ошибка' }, [tool]), true)
  assert.equal(isFailedResult({ [tool]: [{ id: 1 }], [tool + '_2']: { errorcode: 'invalidtoken' } }, [tool]), true)
  assert.equal(isFailedResult([], [tool]), false)
  assert.equal(isFailedResult([{ id: 1 }], [tool]), false)
})
