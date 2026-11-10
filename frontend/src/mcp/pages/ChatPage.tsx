import { useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { isAxiosError } from 'axios'
import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import toast from 'react-hot-toast'
import api from '../api/client'
import ResultDashboard from '../components/ResultDashboard'
import { useHorizontalResize } from '../hooks/useHorizontalResize'
import { useAuth } from '../context/AuthContext'
import { summarizeResult } from '../utils/resultDashboard'
import styles from './ChatPage.module.css'

interface ChatMessage { id: number; role: 'user' | 'assistant' | 'error'; content: string; createdAt: number; toolsUsed?: string[]; result?: unknown; retryText?: string }
interface ChatApiResponse { result: unknown; tools_used: string[] }
interface DashboardState { result: unknown; toolsUsed: string[]; updatedAt: number; prompt: string }
interface ExternalService { id: number; name: string; url: string; has_token: boolean; login: string }

const DASHBOARD_MIN_WIDTH = 460
const DASHBOARD_MAX_WIDTH = 1040
const DASHBOARD_DEFAULT_WIDTH = Math.min(800, Math.max(560, Math.round(window.innerWidth * 0.48)))
const SERVICE_STORAGE_KEY = 'chat-moodle-service-id'
const MAX_MESSAGE_LENGTH = 4000
const timeLabel = (value: number) => new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' }).format(value)
const safeExternalUrl = (value?: string) => { if (!value) return null; try { const parsed = new URL(value); return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.toString() : null } catch { return null } }
const Icon = ({ children, size = 20 }: { children: ReactNode; size?: number }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
const BotIcon = ({ size }: { size?: number }) => <Icon size={size}><rect x="4" y="6" width="16" height="13" rx="3"/><path d="M12 3v3M8.5 11h.01M15.5 11h.01M9 15h6"/></Icon>
const SendIcon = () => <Icon><path d="m3 11 18-8-8 18-2-8-8-2Z"/><path d="m11 13 4-4"/></Icon>
const ToolIcon = () => <Icon><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l-2.8 2.8a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6h-4a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-2.8-2.8A1.7 1.7 0 0 0 4.6 15 1.7 1.7 0 0 0 3 14v-4a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L7.1 4.3a1.7 1.7 0 0 0 1.9.3A1.7 1.7 0 0 0 10 3h4a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l2.8 2.8a1.7 1.7 0 0 0-.3 1.9A1.7 1.7 0 0 0 21 10v4a1.7 1.7 0 0 0-1.6 1Z"/></Icon>
const CheckCircleIcon = () => <Icon size={16}><circle cx="12" cy="12" r="9"/><path d="m8 12 2.6 2.6L16.5 9"/></Icon>
const ExternalIcon = () => <Icon><path d="M14 3h7v7M10 14 21 3M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/></Icon>
const SettingsIcon = () => <Icon><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l-2.8 2.8a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6h-4a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-2.8-2.8A1.7 1.7 0 0 0 4.6 15 1.7 1.7 0 0 0 3 14v-4a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L7.1 4.3a1.7 1.7 0 0 0 1.9.3A1.7 1.7 0 0 0 10 3h4a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l2.8 2.8a1.7 1.7 0 0 0-.3 1.9A1.7 1.7 0 0 0 21 10v4a1.7 1.7 0 0 0-1.6 1Z"/></Icon>

export default function ChatPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const messageId = useRef(0)
  const requestRevision = useRef(0)
  const mountedRef = useRef(true)
  const requestControllerRef = useRef<AbortController | null>(null)
  const pageRef = useRef<HTMLElement>(null)
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [dashboard, setDashboard] = useState<DashboardState | null>(null)
  const [isSending, setIsSending] = useState(false)
  const [services, setServices] = useState<ExternalService[]>([])
  const [serviceError, setServiceError] = useState('')
  const [activeMobilePane, setActiveMobilePane] = useState<'chat' | 'results'>('chat')
  const [selectedServiceId, setSelectedServiceId] = useState(() => { try { return localStorage.getItem(SERVICE_STORAGE_KEY) || '' } catch { return '' } })
  const [loadingServices, setLoadingServices] = useState(true)
  const { containerRef, width: dashboardWidth, isResizing, startResize, adjustWidth } = useHorizontalResize({ defaultWidth: DASHBOARD_DEFAULT_WIDTH, minWidth: DASHBOARD_MIN_WIDTH, maxWidth: DASHBOARD_MAX_WIDTH, storageKey: 'assistant-results-width-v2' })
  const selectedService = useMemo(() => services.find((item) => String(item.id) === selectedServiceId) ?? null, [services, selectedServiceId])
  const platformUrl = safeExternalUrl(selectedService?.url)
  const canManageServices = user?.role === 'admin' || user?.role === 'manager'

  useGSAP(() => {
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (reduceMotion) return
    gsap.from(`.${styles.header}`, { y: -12, opacity: 0, duration: 0.45, ease: 'power3.out' })
    gsap.from([`.${styles.chatPanel}`, `.${styles.resultsPanel}`], { y: 14, opacity: 0, duration: 0.55, stagger: 0.08, ease: 'power3.out', delay: 0.08 })
  }, { scope: pageRef })

  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, isSending])
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; requestControllerRef.current?.abort() } }, [])

  const loadServices = async () => {
    setLoadingServices(true); setServiceError('')
    try {
      const { data } = await api.get<ExternalService[]>('/mcp/chat/services')
      if (!mountedRef.current) return
      const available = data.filter((service) => service.has_token || Boolean(service.login.trim()))
      setServices(available)
      setSelectedServiceId((previous) => {
        if (previous && available.some((item) => String(item.id) === previous)) return previous
        const first = available[0] ? String(available[0].id) : ''
        try { first ? localStorage.setItem(SERVICE_STORAGE_KEY, first) : localStorage.removeItem(SERVICE_STORAGE_KEY) } catch { /* storage is optional */ }
        return first
      })
    } catch (error) {
      if (!mountedRef.current) return
      const detail = isAxiosError(error) ? error.response?.data?.detail : null
      setServiceError(typeof detail === 'string' ? detail : 'Не удалось загрузить доступные MCP-сервисы')
      setServices([])
    } finally { if (mountedRef.current) setLoadingServices(false) }
  }
  useEffect(() => { void loadServices() }, [])

  const handleServiceChange = (value: string) => {
    if (value === selectedServiceId) return
    requestRevision.current += 1; setSelectedServiceId(value); setMessages([]); setDashboard(null); setInput('')
    try { value ? localStorage.setItem(SERVICE_STORAGE_KEY, value) : localStorage.removeItem(SERVICE_STORAGE_KEY) } catch { /* storage is optional */ }
    if (value) toast.success('Контекст диалога переключён на выбранный сервис')
  }

  const runPrompt = async (text: string) => {
    if (!selectedServiceId || isSending) return
    const revision = ++requestRevision.current
    const controller = new AbortController()
    requestControllerRef.current = controller
    setMessages((current) => [...current, { id: ++messageId.current, role: 'user', content: text, createdAt: Date.now() }])
    setInput(''); setIsSending(true)
    try {
      const { data } = await api.post<ChatApiResponse>('/mcp/chat', { message: text, service_id: Number(selectedServiceId) }, { signal: controller.signal })
      if (!mountedRef.current || revision !== requestRevision.current) return
      const updatedAt = Date.now()
      setDashboard({ result: data.result, toolsUsed: data.tools_used, updatedAt, prompt: text })
      setMessages((current) => [...current, { id: ++messageId.current, role: 'assistant', content: summarizeResult(data.result), createdAt: updatedAt, toolsUsed: data.tools_used, result: data.result }])
      if (window.matchMedia('(max-width: 1050px)').matches) setActiveMobilePane('results')
    } catch (error) {
      if (!mountedRef.current || revision !== requestRevision.current || (isAxiosError(error) && error.code === 'ERR_CANCELED')) return
      const detail = isAxiosError(error) ? error.response?.data?.detail : null
      const errorText = typeof detail === 'string' ? detail : 'Не удалось выполнить запрос к MCP-сервису'
      setMessages((current) => [...current, { id: ++messageId.current, role: 'error', content: errorText, createdAt: Date.now(), retryText: text }])
      setInput((current) => current || text); toast.error(errorText)
    } finally { if (mountedRef.current && revision === requestRevision.current) { requestControllerRef.current = null; setIsSending(false) } }
  }

  const sendMessage = (event?: FormEvent) => { event?.preventDefault(); const text = input.trim(); if (text && !isSending && selectedServiceId) void runPrompt(text) }
  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); sendMessage() } }
  const restoreResult = (message: ChatMessage) => { if (message.result === undefined) return; setDashboard({ result: message.result, toolsUsed: message.toolsUsed ?? [], updatedAt: message.createdAt, prompt: '' }); setActiveMobilePane('results') }
  if (!user) return null

  return <main ref={pageRef} className={styles.page}>
    <header className={styles.header}><div className={styles.headerTitle}><h1 className="platform-page-title">Рабочее пространство</h1></div><div className={styles.headerActions}>
      <label className={styles.serviceSelect}><span>Сервис</span><select value={selectedServiceId} onChange={(event) => handleServiceChange(event.target.value)} disabled={loadingServices || isSending} aria-label="MCP-сервис"><option value="">{loadingServices ? 'Загрузка сервисов…' : services.length ? 'Выберите сервис' : 'Нет доступных сервисов'}</option>{services.map((service) => <option key={service.id} value={service.id}>{service.name}</option>)}</select></label>
      {canManageServices && <button type="button" className={styles.iconButton} onClick={() => navigate('/assistant/manager')} aria-label="Управление MCP-сервисами"><SettingsIcon/></button>}
      {platformUrl && <a className={styles.platformLink} href={platformUrl} target="_blank" rel="noopener noreferrer"><ExternalIcon/>Открыть платформу</a>}
    </div></header>
    <div className={styles.mobileTabs} role="tablist" aria-label="Области рабочего пространства"><button type="button" role="tab" aria-selected={activeMobilePane === 'chat'} className={activeMobilePane === 'chat' ? styles.mobileTabActive : ''} onClick={() => setActiveMobilePane('chat')}>Диалог</button><button type="button" role="tab" aria-selected={activeMobilePane === 'results'} className={activeMobilePane === 'results' ? styles.mobileTabActive : ''} onClick={() => setActiveMobilePane('results')}>Результаты</button></div>
    <div ref={containerRef} className={`${styles.workspace} ${isResizing ? styles.resizing : ''}`} style={{ '--dashboard-width': `${dashboardWidth}px` } as CSSProperties}>
      <section className={`${styles.chatPanel} ${activeMobilePane !== 'chat' ? styles.mobileHidden : ''}`} aria-label="Диалог с помощником">
        <div className={styles.panelHeading}><h2>Диалог</h2><p>{selectedService ? `Задавайте вопросы и получайте данные из ${selectedService.name}.` : 'Выберите доступный сервис, чтобы начать диалог.'}</p></div>
        <div className={styles.messages} aria-live="polite">
          {loadingServices && <div className={styles.emptyState}><span className={styles.spinner}/><strong>Загружаем доступные сервисы</strong></div>}
          {!loadingServices && serviceError && <div className={styles.errorState}><strong>MCP-сервисы недоступны</strong><p>{serviceError}</p><button onClick={() => void loadServices()}>Повторить</button></div>}
          {!loadingServices && !serviceError && services.length === 0 && <div className={styles.emptyState}><BotIcon size={30}/><strong>Нет доступных MCP-сервисов</strong><p>{canManageServices ? 'Добавьте и проверьте подключение на отдельной странице управления сервисами.' : 'Обратитесь к администратору, чтобы получить доступ к сервису.'}</p>{canManageServices && <button onClick={() => navigate('/assistant/manager')}>Управление сервисами</button>}</div>}
          {!loadingServices && selectedService && messages.length === 0 && <div className={styles.emptyState}><BotIcon size={30}/><strong>Начните диалог</strong><p>Ответ и структурированные данные последнего успешного запроса появятся в панели результатов.</p></div>}
          {messages.map((message) => <article key={message.id} className={`${styles.messageRow} ${styles[message.role]}`}>{message.role !== 'user' && <span className={styles.botAvatar}><BotIcon size={20}/></span>}<div className={styles.messageBody}><button className={styles.messageBubble} onClick={() => restoreResult(message)} disabled={message.result === undefined} title={message.result === undefined ? undefined : 'Показать связанный результат'}><span>{message.content}</span><time>{timeLabel(message.createdAt)}</time></button>{message.toolsUsed?.map((tool) => <div className={styles.toolCall} key={`${message.id}-${tool}`}><ToolIcon/><span><strong>Выполнен инструмент</strong><small>{tool.replaceAll('_', ' ')}</small></span><em><CheckCircleIcon/>Успешно</em></div>)}{message.retryText && <button className={styles.retryButton} disabled={isSending} onClick={() => void runPrompt(message.retryText!)}>Повторить запрос</button>}</div></article>)}
          {isSending && <article className={`${styles.messageRow} ${styles.assistant}`}><span className={styles.botAvatar}><BotIcon size={20}/></span><div className={styles.messageBody}><div className={`${styles.messageBubble} ${styles.processing}`}><span className={styles.typingDots}><i/><i/><i/></span><span>Помощник обрабатывает запрос…</span></div></div></article>}<div ref={messagesEndRef}/>
        </div>
        <form className={styles.composer} onSubmit={sendMessage}><textarea value={input} onChange={(event) => setInput(event.target.value.slice(0, MAX_MESSAGE_LENGTH))} onKeyDown={handleKeyDown} placeholder={selectedServiceId ? 'Введите сообщение…' : 'Сначала выберите доступный сервис'} disabled={isSending || !selectedServiceId} rows={4} aria-label="Сообщение"/><div><span>{input.length} / {MAX_MESSAGE_LENGTH}</span><button type="submit" disabled={isSending || !input.trim() || !selectedServiceId}><SendIcon/>{isSending ? 'Отправка…' : 'Отправить'}</button></div></form>
      </section>
      <div role="separator" aria-orientation="vertical" aria-label="Изменить ширину панели результатов" tabIndex={0} onMouseDown={startResize} onKeyDown={(event) => { if (event.key === 'ArrowLeft') adjustWidth(24); if (event.key === 'ArrowRight') adjustWidth(-24) }} className={styles.separator}><span/><span/></div>
      <aside className={`${styles.resultsPanel} ${activeMobilePane !== 'results' ? styles.mobileHidden : ''}`} aria-label="Результаты запроса"><ResultDashboard result={dashboard?.result ?? null} toolsUsed={dashboard?.toolsUsed} isLoading={isSending} updatedAt={dashboard?.updatedAt} onRefresh={dashboard?.prompt && !isSending ? () => void runPrompt(dashboard.prompt) : undefined}/></aside>
    </div>
  </main>
}
