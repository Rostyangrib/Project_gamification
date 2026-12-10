import test from 'node:test'
import assert from 'node:assert/strict'
import { createChatSession } from '../mcp/state/chatSession.ts'

const response = { result: [{ id: 7 }], toolsUsed: ['core_course_get_courses'], summary: 'Найден курс' }
const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no }); return { promise, resolve, reject } }

test('history, dashboard and draft survive page subscribers leaving and returning', async () => {
  const session = createChatSession(async () => response, '1')
  const unsubscribe = session.subscribe(() => {})
  await session.runPrompt('1', 'Покажи курсы')
  session.patch('1', { input: 'Следующий вопрос' })
  const before = session.getSnapshot()
  unsubscribe()
  const returnToPage = session.subscribe(() => {})
  assert.equal(session.getSnapshot(), before)
  assert.deepEqual(session.getConversation('1').messages.map((item) => item.role), ['user', 'assistant'])
  assert.equal(session.getConversation('1').messages[1].prompt, 'Покажи курсы')
  assert.equal(session.getConversation('1').input, 'Следующий вопрос')
  assert.deepEqual(session.getConversation('1').dashboard.result, response.result)
  returnToPage()
})

test('pending request completes while away and cannot be sent twice', async () => {
  const pending = deferred()
  let calls = 0
  const session = createChatSession(() => { calls++; return pending.promise }, '1')
  const unsubscribe = session.subscribe(() => {})
  const running = session.runPrompt('1', 'Покажи курсы')
  unsubscribe()
  await session.runPrompt('1', 'Дубликат')
  assert.equal(calls, 1)
  assert.equal(session.getConversation('1').isSending, true)
  pending.resolve(response)
  await running
  assert.equal(session.getConversation('1').isSending, false)
  assert.equal(session.getConversation('1').messages[1].content, response.summary)
})

test('switching services isolates drafts, history and late results', async () => {
  const pending = deferred()
  const session = createChatSession(() => pending.promise, '1')
  const running = session.runPrompt('1', 'Первый сервис')
  session.selectService('2')
  session.patch('2', { input: 'Другой сервис' })
  pending.resolve(response)
  await running
  assert.equal(session.getSnapshot().selectedServiceId, '2')
  assert.equal(session.getConversation('2').messages.length, 0)
  assert.equal(session.getConversation('2').input, 'Другой сервис')
  session.selectService('1')
  assert.equal(session.getConversation('1').messages.length, 2)
})

test('logout aborts the request and a new account starts with empty history', async () => {
  const pending = deferred()
  let signal
  const oldSession = createChatSession((_id, _text, requestSignal) => { signal = requestSignal; return pending.promise }, '1')
  const running = oldSession.runPrompt('1', 'Личный вопрос')
  oldSession.abortRequests()
  assert.equal(signal.aborted, true)
  const newSession = createChatSession(async () => response, '1')
  pending.resolve(response)
  await running
  assert.equal(newSession.getConversation('1').messages.length, 0)
  assert.equal(newSession.getConversation('1').dashboard, null)
  assert.equal(oldSession.getConversation('1').messages.length, 1)
})

test('a failed request away from the page retains the error and retry draft', async () => {
  const pending = deferred()
  const session = createChatSession(() => pending.promise, '1')
  const running = session.runPrompt('1', 'Повтори запрос')
  pending.reject(new Error('Сервис временно недоступен'))
  await running
  const conversation = session.getConversation('1')
  assert.equal(conversation.isSending, false)
  assert.equal(conversation.messages[1].role, 'error')
  assert.equal(conversation.messages[1].content, 'Ошибка выполнения запроса. Повторите попытку.')
  assert.equal(conversation.input, 'Повтори запрос')
})

test('stopping aborts only the active request and lets the next response win', async () => {
  const first = deferred()
  const second = deferred()
  const signals = []
  const session = createChatSession((_id, _text, signal) => {
    signals.push(signal)
    return signals.length === 1 ? first.promise : second.promise
  }, '1')

  const cancelled = session.runPrompt('1', 'Первый вопрос')
  session.stopPrompt('1')
  session.stopPrompt('1')
  assert.equal(signals[0].aborted, true)
  assert.equal(session.getConversation('1').isSending, false)
  assert.equal(session.getConversation('1').messages[1].content, 'Выполнение прервано пользователем.')
  assert.equal(session.getConversation('1').dashboard, null)

  const next = session.runPrompt('1', 'Следующий вопрос')
  first.resolve({ ...response, summary: 'Запоздалый ответ' })
  await cancelled
  assert.equal(session.getConversation('1').isSending, true)
  assert.equal(signals[1].aborted, false)
  second.resolve(response)
  await next
  assert.deepEqual(session.getConversation('1').messages.map(message => message.content), [
    'Первый вопрос', 'Выполнение прервано пользователем.', 'Следующий вопрос', response.summary,
  ])
  assert.deepEqual(session.getConversation('1').dashboard.result, response.result)
})
