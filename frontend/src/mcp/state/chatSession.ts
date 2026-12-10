export interface ChatMessage { id: number; role: 'user' | 'assistant' | 'error'; content: string; createdAt: number; toolsUsed?: string[]; result?: unknown; prompt?: string }
export interface DashboardState { result: unknown; toolsUsed: string[]; updatedAt: number; prompt: string }
export interface Conversation { input: string; messages: ChatMessage[]; dashboard: DashboardState | null; isSending: boolean; activeMobilePane: 'chat' | 'results' }
interface ChatResponse { result: unknown; toolsUsed: string[]; summary: string }
type ExecutePrompt = (serviceId: string, text: string, signal: AbortSignal) => Promise<ChatResponse>
const emptyConversation = (): Conversation => ({ input: '', messages: [], dashboard: null, isSending: false, activeMobilePane: 'chat' })

// The authenticated application owns this store; route changes only replace its subscribers.
export function createChatSession(execute: ExecutePrompt, initialServiceId = '') {
  let snapshot = { selectedServiceId: initialServiceId, conversations: {} as Record<string, Conversation> }
  let messageId = 0
  const listeners = new Set<() => void>()
  const requests = new Map<string, AbortController>()
  const emit = () => listeners.forEach((listener) => listener())
  const getConversation = (serviceId: string) => snapshot.conversations[serviceId] ?? emptyConversation()
  const patch = (serviceId: string, changes: Partial<Conversation>) => {
    snapshot = { ...snapshot, conversations: { ...snapshot.conversations, [serviceId]: { ...getConversation(serviceId), ...changes } } }
    emit()
  }
  const append = (serviceId: string, message: Omit<ChatMessage, 'id' | 'createdAt'>, changes: Partial<Conversation> = {}) => {
    patch(serviceId, { ...changes, messages: [...getConversation(serviceId).messages, { ...message, id: ++messageId, createdAt: Date.now() }] })
  }
  return {
    getSnapshot: () => snapshot,
    subscribe: (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener) } },
    getConversation,
    patch,
    selectService(serviceId: string) { snapshot = { ...snapshot, selectedServiceId: serviceId }; emit() },
    async runPrompt(serviceId: string, text: string) {
      if (!serviceId || requests.has(serviceId)) return
      const controller = new AbortController()
      requests.set(serviceId, controller)
      patch(serviceId, { input: '', isSending: true })
      append(serviceId, { role: 'user', content: text })
      try {
        const data = await execute(serviceId, text, controller.signal)
        if (controller.signal.aborted) return
        patch(serviceId, { dashboard: { result: data.result, toolsUsed: data.toolsUsed, updatedAt: Date.now(), prompt: text }, activeMobilePane: 'results' })
        append(serviceId, { role: 'assistant', content: data.summary, toolsUsed: data.toolsUsed, result: data.result, prompt: text })
      } catch {
        if (controller.signal.aborted) return
        append(serviceId, { role: 'error', content: 'Ошибка выполнения запроса. Повторите попытку.' }, {
          input: getConversation(serviceId).input || text,
          activeMobilePane: 'chat',
        })
      } finally {
        if (requests.get(serviceId) === controller) {
          requests.delete(serviceId)
          patch(serviceId, { isSending: false })
        }
      }
    },
    stopPrompt(serviceId: string) {
      const controller = requests.get(serviceId)
      if (!controller) return
      requests.delete(serviceId)
      controller.abort()
      append(serviceId, { role: 'assistant', content: 'Выполнение прервано пользователем.' }, {
        isSending: false,
        activeMobilePane: 'chat',
      })
    },
    abortRequests() { requests.forEach((controller) => controller.abort()); requests.clear() },
  }
}

export type ChatSession = ReturnType<typeof createChatSession>
