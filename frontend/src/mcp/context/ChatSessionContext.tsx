import { createContext, useContext, useEffect, useState, useSyncExternalStore, type ReactNode } from 'react'
import api from '../api/client'
import { isFailedResult, summarizeResult } from '../utils/resultDashboard'
import { createChatSession, type ChatSession } from '../state/chatSession'

const SERVICE_STORAGE_KEY = 'chat-moodle-service-id'
const ChatSessionContext = createContext<ChatSession | null>(null)

export function ChatSessionProvider({ children }: { children: ReactNode }) {
  const [session] = useState(() => {
    let serviceId = ''
    try { serviceId = localStorage.getItem(SERVICE_STORAGE_KEY) || '' } catch { /* storage is optional */ }
    return createChatSession(async (id, text, signal) => {
      const { data } = await api.post<{ result: unknown; tools_used: string[] }>('/mcp/chat', { message: text, service_id: Number(id) }, { signal })
      const toolsUsed = data.tools_used ?? []
      if (isFailedResult(data.result, toolsUsed)) throw new Error('Invalid MCP result')
      return { result: data.result, toolsUsed, summary: summarizeResult(data.result) }
    }, serviceId)
  })
  // Unmount on logout/account change, never on navigation between application sections.
  useEffect(() => () => session.abortRequests(), [session])
  return <ChatSessionContext.Provider value={session}>{children}</ChatSessionContext.Provider>
}

export function useChatSession() {
  const session = useContext(ChatSessionContext)
  if (!session) throw new Error('ChatSessionProvider is required')
  const snapshot = useSyncExternalStore(session.subscribe, session.getSnapshot)
  const selectedServiceId = snapshot.selectedServiceId
  const conversation = session.getConversation(selectedServiceId)
  return {
    ...conversation,
    selectedServiceId,
    setSelectedServiceId(value: string | ((previous: string) => string)) {
      const id = typeof value === 'function' ? value(session.getSnapshot().selectedServiceId) : value
      session.selectService(id)
      try { id ? localStorage.setItem(SERVICE_STORAGE_KEY, id) : localStorage.removeItem(SERVICE_STORAGE_KEY) } catch { /* storage is optional */ }
    },
    setInput: (input: string) => session.patch(selectedServiceId, { input }),
    setDashboard: (dashboard: typeof conversation.dashboard) => session.patch(selectedServiceId, { dashboard }),
    setActiveMobilePane: (activeMobilePane: typeof conversation.activeMobilePane) => session.patch(selectedServiceId, { activeMobilePane }),
    runPrompt: (text: string) => session.runPrompt(selectedServiceId, text),
    stopPrompt: () => session.stopPrompt(selectedServiceId),
  }
}
