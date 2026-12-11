import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { isAxiosError } from 'axios'
import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import toast from 'react-hot-toast'
import api from '../api/client'
import ConfirmDialog from '../components/ConfirmDialog'
import { useAuth } from '../context/AuthContext'
import styles from './ManagerPage.module.css'

interface Employee {
  id: number
  email: string
  name: string
  role: string
  department: string
  is_active: boolean
  moodle_id?: number | null
}

interface MoodleCourse {
  id: number
  fullname: string
  shortname: string
  progress?: number | null
}

interface ExternalService {
  id: number
  name: string
  url: string
  has_token: boolean
  login: string
  service: string
}

const roleLabelMap: Record<string, string> = {
  admin: 'Администратор',
  hr: 'HR',
  manager: 'Руководитель',
  user: 'Сотрудник',
  guest: 'Гость',
}

function pluralizeCourses(count: number): string {
  const mod10 = count % 10
  const mod100 = count % 100
  if (mod10 === 1 && mod100 !== 11) return `${count} курс`
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 10 || mod100 >= 20)) return `${count} курса`
  return `${count} курсов`
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/)
  if (parts.length >= 2 && parts[0] && parts[1]) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
  }
  return (name.slice(0, 2) || '??').toUpperCase()
}

function errorMessage(err: unknown, fallback: string): string {
  if (isAxiosError(err)) {
    const detail = err.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail.map((item) => item.msg || JSON.stringify(item)).join('; ')
    }
  }
  return fallback
}

function showApiError(err: unknown, fallback: string) {
  toast.error(errorMessage(err, fallback), { duration: 8000 })
}

export default function ManagerPage() {
  const { user } = useAuth()
  const pageRef = useRef<HTMLDivElement>(null)

  // Сервисы
  const [services, setServices] = useState<ExternalService[]>([])
  const [selectedServiceId, setSelectedServiceId] = useState('')
  const [showAddForm, setShowAddForm] = useState(false)
  const [showEditForm, setShowEditForm] = useState(false)
  const [authMethod, setAuthMethod] = useState<'token' | 'login'>('token')

  // Поля формы сервиса
  const [newName, setNewName] = useState('')
  const [newUrl, setNewUrl] = useState('')
  const [newToken, setNewToken] = useState('')
  const [newLogin, setNewLogin] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newService, setNewService] = useState('moodle_mobile_app')
  const [savingService, setSavingService] = useState(false)
  const [showPasswordInput, setShowPasswordInput] = useState(false)

  // Сотрудники и курсы
  const [employees, setEmployees] = useState<Employee[]>([])
  const [courses, setCourses] = useState<MoodleCourse[]>([])
  const [userCourses, setUserCourses] = useState<MoodleCourse[]>([])

  // Выбранные сотрудники и курсы
  const [enrolUserId, setEnrolUserId] = useState('')
  const [enrolCourseId, setEnrolCourseId] = useState('')
  const [unenrolUserId, setUnenrolUserId] = useState('')
  const [employeeSearch, setEmployeeSearch] = useState('')

  // Индикаторы загрузки
  const [loadingEmployees, setLoadingEmployees] = useState(true)
  const [loadingServices, setLoadingServices] = useState(true)
  const [loadingCourses, setLoadingCourses] = useState(false)
  const [loadingUserCourses, setLoadingUserCourses] = useState(false)
  const [enrolSubmitting, setEnrolSubmitting] = useState(false)
  const [unenrolSubmitting, setUnenrolSubmitting] = useState(false)

  // Модальные окна подтверждения
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false)
  const [confirmUnenrolData, setConfirmUnenrolData] = useState<{ courseId: number; courseName: string } | null>(null)

  const canManage = user?.role === 'admin' || user?.role === 'hr' || user?.role === 'manager'

  useGSAP(() => {
    if (!canManage || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    gsap.from(`.${styles.header}`, { y: -10, opacity: 0, duration: 0.42, ease: 'power3.out' })
    gsap.from(`.${styles.sectionCard}`, { y: 14, opacity: 0, duration: 0.5, stagger: 0.07, ease: 'power3.out', delay: 0.08 })
  }, { scope: pageRef, dependencies: [canManage] })

  const selectedService = useMemo(
    () => services.find((item) => String(item.id) === selectedServiceId) ?? null,
    [services, selectedServiceId]
  )

  const selectedEnrolEmployee = useMemo(
    () => employees.find((emp) => String(emp.id) === enrolUserId) ?? null,
    [employees, enrolUserId]
  )

  const selectedUnenrolEmployee = useMemo(
    () => employees.find((emp) => String(emp.id) === unenrolUserId) ?? null,
    [employees, unenrolUserId]
  )

  // Фильтрация сотрудников по поисковому запросу
  const filteredEmployees = useMemo(() => {
    if (!employeeSearch.trim()) return employees
    const query = employeeSearch.toLowerCase().trim()
    return employees.filter(
      (emp) =>
        emp.name.toLowerCase().includes(query) ||
        emp.email.toLowerCase().includes(query) ||
        (emp.department && emp.department.toLowerCase().includes(query)) ||
        (emp.moodle_id != null && String(emp.moodle_id).includes(query))
    )
  }, [employees, employeeSearch])

  const userCoursesReqRef = useRef(0)

  // Загрузка курсов сотрудника
  const loadUserCourses = useCallback(async (userId: string, serviceIdOverride?: string) => {
    const reqId = ++userCoursesReqRef.current
    setUserCourses([])
    if (!userId) return
    const activeServiceId = serviceIdOverride || selectedServiceId
    if (!activeServiceId) return

    setLoadingUserCourses(true)
    try {
      const { data } = await api.post<MoodleCourse[]>('/manager/moodle/user-courses', {
        service_id: Number(activeServiceId),
        user_id: Number(userId),
      })
      if (reqId === userCoursesReqRef.current) {
        setUserCourses(data)
      }
    } catch (err) {
      if (reqId === userCoursesReqRef.current) {
        showApiError(err, 'Не удалось загрузить курсы сотрудника')
        setUserCourses([])
      }
    } finally {
      if (reqId === userCoursesReqRef.current) {
        setLoadingUserCourses(false)
      }
    }
  }, [selectedServiceId])

  // Синхронизированный выбор сотрудника
  const handleSelectEmployee = (userId: string) => {
    setEnrolUserId(userId)
    setUnenrolUserId(userId)
    if (userId && selectedServiceId) {
      void loadUserCourses(userId)
    } else {
      setUserCourses([])
    }
  }

  // Загрузка сервисов
  const loadServices = useCallback(async () => {
    setLoadingServices(true)
    try {
      const { data } = await api.get<ExternalService[]>('/manager/services')
      setServices(data)
      setSelectedServiceId((prev) => {
        if (prev && data.some((item) => String(item.id) === prev)) return prev
        return data[0] ? String(data[0].id) : ''
      })
    } catch (err) {
      showApiError(err, 'Не удалось загрузить сервисы')
    } finally {
      setLoadingServices(false)
    }
  }, [])

  useEffect(() => {
    if (!canManage) return
    const load = async () => {
      setLoadingEmployees(true)
      try {
        const { data } = await api.get<Employee[]>('/manager/employees')
        setEmployees(data)
      } catch (err) {
        showApiError(err, 'Не удалось загрузить сотрудников')
      } finally {
        setLoadingEmployees(false)
      }
    }
    void load()
    void loadServices()
  }, [canManage, loadServices])

  const resetServiceForm = () => {
    setNewName('')
    setNewUrl('')
    setNewToken('')
    setNewLogin('')
    setNewPassword('')
    setNewService('moodle_mobile_app')
    setShowAddForm(false)
    setShowEditForm(false)
    setAuthMethod('token')
    setShowPasswordInput(false)
  }

  const openAddForm = () => {
    if (showAddForm) {
      resetServiceForm()
      return
    }
    setShowEditForm(false)
    setNewName('')
    setNewUrl('')
    setNewToken('')
    setNewLogin('')
    setNewPassword('')
    setNewService('moodle_mobile_app')
    setAuthMethod('token')
    setShowPasswordInput(false)
    setShowAddForm(true)
  }

  const openEditForm = () => {
    if (!selectedService) {
      toast.error('Выберите сервис для настройки')
      return
    }
    setShowAddForm(false)
    setNewName(selectedService.name)
    setNewUrl(selectedService.url)
    setNewToken('')
    setNewLogin(selectedService.login || '')
    setNewPassword('')
    setNewService(selectedService.service || 'moodle_mobile_app')
    setAuthMethod(selectedService.has_token ? 'token' : 'login')
    setShowPasswordInput(false)
    setShowEditForm(true)
  }

  const handleAddService = async (e: FormEvent) => {
    e.preventDefault()
    if (!newUrl.trim()) {
      toast.error('Укажите URL адрес Moodle')
      return
    }
    if (authMethod === 'token' && !newToken.trim()) {
      toast.error('Укажите токен webservice')
      return
    }
    if (authMethod === 'login' && (!newLogin.trim() || !newPassword)) {
      toast.error('Укажите логин и пароль')
      return
    }

    setSavingService(true)
    try {
      const { data } = await api.post<ExternalService>('/manager/services', {
        name: newName.trim(),
        url: newUrl.trim(),
        token: authMethod === 'token' ? newToken.trim() : '',
        login: authMethod === 'login' ? newLogin.trim() : '',
        password: authMethod === 'login' ? newPassword : '',
        service: newService.trim(),
      })
      toast.success('Сервис успешно добавлен')
      resetServiceForm()
      await loadServices()
      setSelectedServiceId(String(data.id))
    } catch (err) {
      showApiError(err, 'Не удалось добавить сервис')
    } finally {
      setSavingService(false)
    }
  }

  const handleUpdateService = async (e: FormEvent) => {
    e.preventDefault()
    if (!selectedServiceId) {
      toast.error('Выберите сервис')
      return
    }
    if (!newUrl.trim()) {
      toast.error('Укажите URL адрес')
      return
    }

    setSavingService(true)
    try {
      const { data } = await api.put<ExternalService>(`/manager/services/${selectedServiceId}`, {
        name: newName.trim(),
        url: newUrl.trim(),
        token: authMethod === 'token' ? newToken.trim() : '',
        login: authMethod === 'login' ? newLogin.trim() : '',
        password: authMethod === 'login' ? newPassword : '',
        service: newService.trim(),
      })
      toast.success('Параметры сервиса обновлены')
      resetServiceForm()
      await loadServices()
      setSelectedServiceId(String(data.id))
    } catch (err) {
      showApiError(err, 'Не удалось обновить сервис')
    } finally {
      setSavingService(false)
    }
  }

  const handleDeleteService = async () => {
    if (!selectedServiceId) return
    setConfirmDeleteOpen(false)
    try {
      await api.delete(`/manager/services/${selectedServiceId}`)
      toast.success('Сервис удалён')
      setCourses([])
      setUserCourses([])
      await loadServices()
    } catch (err) {
      showApiError(err, 'Не удалось удалить сервис')
    }
  }

  const requireService = () => {
    if (!selectedServiceId) {
      toast.error('Сначала выберите сервис Moodle')
      return false
    }
    return true
  }

  const loadCourses = async () => {
    if (!requireService()) return
    setLoadingCourses(true)
    try {
      const { data } = await api.post<MoodleCourse[]>('/manager/moodle/courses', {
        service_id: Number(selectedServiceId),
      })
      setCourses(data)
      if (data.length === 0) toast('Курсы в системе не найдены')
      else toast.success(`Загружено курсов: ${data.length}`)
    } catch (err) {
      showApiError(err, 'Не удалось синхронизировать курсы Moodle')
      setCourses([])
    } finally {
      setLoadingCourses(false)
    }
  }

  const handleEnrol = async (e: FormEvent) => {
    e.preventDefault()
    if (!requireService()) return
    if (!enrolUserId || !enrolCourseId) {
      toast.error('Выберите сотрудника и курс для записи')
      return
    }
    setEnrolSubmitting(true)
    try {
      await api.post('/manager/moodle/enrol', {
        service_id: Number(selectedServiceId),
        user_id: Number(enrolUserId),
        course_id: Number(enrolCourseId),
      })
      toast.success('Сотрудник успешно записан на курс')
      if (unenrolUserId === enrolUserId) {
        await loadUserCourses(enrolUserId)
      }
      setEnrolCourseId('')
    } catch (err) {
      showApiError(err, 'Не удалось записать сотрудника на курс')
    } finally {
      setEnrolSubmitting(false)
    }
  }

  const handleUnenrolCourse = async (courseId: number) => {
    if (!requireService()) return
    if (!unenrolUserId) return
    setConfirmUnenrolData(null)
    setUnenrolSubmitting(true)
    try {
      await api.post('/manager/moodle/unenrol', {
        service_id: Number(selectedServiceId),
        user_id: Number(unenrolUserId),
        course_id: courseId,
      })
      toast.success('Сотрудник отчислен с курса')
      await loadUserCourses(unenrolUserId)
    } catch (err) {
      showApiError(err, 'Не удалось отчислить сотрудника с курса')
    } finally {
      setUnenrolSubmitting(false)
    }
  }

  if (!user) return null

  if (!canManage) {
    return (
      <div className={styles.page}>
        <div className={styles.noAccessContainer}>
          <div className={styles.noAccessCard}>
            <div className={styles.noAccessIconWrap}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10" />
                <line x1="12" y1="8" x2="12" y2="12" />
                <line x1="12" y1="16" x2="12.01" y2="16" />
              </svg>
            </div>
            <h1 className={`${styles.noAccessTitle} platform-page-title`}>Доступ ограничен</h1>
            <p className={styles.noAccessDesc}>
              Страница управления Moodle и MCP доступна только пользователям с ролями <strong>Менеджер</strong> или <strong>Администратор</strong>.
            </p>
            <Link to="/assistant/chat" className={`${styles.btn} ${styles.btnPrimary}`}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="m3 11 18-8-8 18-2-8-8-2Z" />
                <path d="m11 13 4-4" />
              </svg>
              <span>Вернуться к ассистенту</span>
            </Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div ref={pageRef} className={styles.page}>
      {/* Шапка страницы */}
      <header className={styles.header}>
        <div className={styles.headerMain}>
          <div className={styles.titleRow}>
            <h1 className={`${styles.pageTitle} platform-page-title`}>Управление Moodle и MCP</h1>
          </div>
        </div>

        <div className={styles.headerActions}>
          <Link to="/assistant/chat" className={`${styles.btn} ${styles.btnPrimary}`} title="Открыть диалог с AI-ассистентом">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="m3 11 18-8-8 18-2-8-8-2Z" />
              <path d="m11 13 4-4" />
            </svg>
            <span>К ассистенту</span>
          </Link>
        </div>
      </header>

      {/* Основная рабочая область */}
      <main className={styles.content}>
        {/* Центр управления сервисом Moodle */}
        <section className={styles.sectionCard} aria-labelledby="service-hub-title">
          <div className={styles.cardHeader}>
            <div className={styles.cardTitleWrap}>
              <div>
                <h2 id="service-hub-title" className={styles.cardTitle}>Подключение к Moodle LMS</h2>
              </div>
            </div>

            <div className={styles.cardHeaderControls}>
              <button
                type="button"
                className={`${styles.btn} ${showAddForm ? styles.btnSecondary : styles.btnOutline} ${styles.btnSm}`}
                onClick={openAddForm}
                aria-expanded={showAddForm}
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                  {showAddForm ? (
                    <>
                      <line x1="18" y1="6" x2="6" y2="18" />
                      <line x1="6" y1="6" x2="18" y2="18" />
                    </>
                  ) : (
                    <>
                      <line x1="12" y1="5" x2="12" y2="19" />
                      <line x1="5" y1="12" x2="19" y2="12" />
                    </>
                  )}
                </svg>
                <span>{showAddForm ? 'Закрыть форму' : 'Новый сервис'}</span>
              </button>
            </div>
          </div>

          <div className={styles.cardContent}>
            {/* Контрольная строка выбора сервиса и действий */}
            <div className={styles.serviceBar}>
              <div className={styles.serviceSelectGroup}>
                <label htmlFor="service-select" className={styles.label}>
                  Активный сервис:
                </label>
                <div className={styles.selectWrapper}>
                  <select
                    id="service-select"
                    value={selectedServiceId}
                    onChange={(e) => {
                      const newId = e.target.value
                      setSelectedServiceId(newId)
                      setCourses([])
                      setEnrolCourseId('')
                      resetServiceForm()
                      if (unenrolUserId && newId) {
                        void loadUserCourses(unenrolUserId, newId)
                      } else {
                        setUserCourses([])
                      }
                    }}
                    disabled={loadingServices}
                    className={styles.nativeSelect}
                  >
                    <option value="">
                      {loadingServices
                        ? 'Загрузка списка сервисов...'
                        : services.length === 0
                          ? 'Нет сохранённых сервисов Moodle'
                          : '— Выберите сервис из списка —'}
                    </option>
                    {services.map((svc) => (
                      <option key={svc.id} value={svc.id}>
                        {svc.name ? `${svc.name} (${svc.url})` : svc.url}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className={styles.serviceButtonsGroup}>
                <button
                  type="button"
                  onClick={loadCourses}
                  disabled={loadingCourses || !selectedServiceId}
                  className={`${styles.btn} ${styles.btnSecondary} ${styles.btnSm}`}
                  title="Синхронизировать каталог доступных курсов из Moodle"
                >
                  {loadingCourses ? (
                    <span className={`${styles.spinner} ${styles.spinnerDark}`} />
                  ) : (
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67" />
                    </svg>
                  )}
                  <span>{loadingCourses ? 'Синхронизация...' : 'Синхронизировать курсы'}</span>
                </button>

                <button
                  type="button"
                  onClick={openEditForm}
                  disabled={!selectedServiceId || showEditForm}
                  className={`${styles.btn} ${styles.btnOutline} ${styles.btnSm}`}
                  title="Изменить реквизиты и параметры внешнего сервиса"
                >
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M12 20h9" />
                    <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z" />
                  </svg>
                  <span>Настроить</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    if (!selectedServiceId) return
                    setConfirmDeleteOpen(true)
                  }}
                  disabled={!selectedServiceId}
                  className={`${styles.btn} ${styles.btnDangerSubtle} ${styles.btnSm}`}
                  title="Удалить профиль подключения к сервису"
                >
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="3 6 5 6 21 6" />
                    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                  </svg>
                  <span>Удалить</span>
                </button>
              </div>
            </div>

            {/* Информационная полоса телеметрии */}
            <div className={styles.telemetryStrip}>
              <div className={styles.telemetryStatus}>
                <span
                  className={`${styles.livePulseDot} ${
                    selectedService ? styles.livePulseDotActive : styles.livePulseDotInactive
                  }`}
                  aria-hidden="true"
                />
                <span className={styles.telemetryText}>
                  {selectedService ? (
                    <>
                      <strong>{selectedService.name || 'Moodle LMS'}</strong>
                      <span className={styles.serviceUrl}>{selectedService.url}</span>
                      <span className={styles.serviceMeta}>
                        {selectedService.has_token
                          ? 'Токен веб-службы'
                          : `Учётная запись ${selectedService.login}`}
                        {selectedService.service ? ` · ${selectedService.service}` : ''}
                      </span>
                    </>
                  ) : (
                    'Сервис не выбран. Выберите сервис из списка выше или создайте новое подключение.'
                  )}
                </span>
              </div>
            </div>

            {/* Выдвижная панель настройки / добавления сервиса */}
            {(showAddForm || showEditForm) && (
              <div className={styles.formContainer}>
                <form
                  onSubmit={showEditForm ? handleUpdateService : handleAddService}
                  className={styles.serviceFormBox}
                >
                  <div className={styles.formHead}>
                    <div className={styles.formTitleWrap}>
                      <h3 className={styles.formTitle}>
                        {showEditForm
                          ? `Параметры сервиса «${selectedService?.name || 'Moodle'}»`
                          : 'Подключение нового сервиса Moodle'}
                      </h3>
                    </div>
                    <button
                      type="button"
                      className={`${styles.btn} ${styles.btnGhost} ${styles.btnSm}`}
                      onClick={resetServiceForm}
                      aria-label="Закрыть форму"
                    >
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                        <line x1="18" y1="6" x2="6" y2="18" />
                        <line x1="6" y1="6" x2="18" y2="18" />
                      </svg>
                      <span>Отмена</span>
                    </button>
                  </div>

                  {/* Сегментированный переключатель аутентификации */}
                  <div className={styles.authSegmentWrapper}>
                    <label className={styles.label}>Способ авторизации в Moodle:</label>
                    <div className={styles.authSegment}>
                      <button
                        type="button"
                        className={`${styles.authSegmentBtn} ${
                          authMethod === 'token' ? styles.authSegmentBtnActive : ''
                        }`}
                        onClick={() => setAuthMethod('token')}
                      >
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                          <circle cx="8" cy="15" r="4" />
                          <line x1="10.85" y1="12.15" x2="19" y2="4" />
                          <line x1="18" y1="5" x2="20" y2="7" />
                          <line x1="15" y1="8" x2="17" y2="10" />
                        </svg>
                        <span>Токен веб-службы (рекомендуется)</span>
                      </button>
                      <button
                        type="button"
                        className={`${styles.authSegmentBtn} ${
                          authMethod === 'login' ? styles.authSegmentBtnActive : ''
                        }`}
                        onClick={() => setAuthMethod('login')}
                      >
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                          <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
                          <path d="M7 11V7a5 5 0 0 1 10 0v4" />
                        </svg>
                        <span>Логин и пароль администратора</span>
                      </button>
                    </div>
                  </div>

                  {/* Поля формы */}
                  <div className={styles.formInputsGrid}>
                    <div className={styles.inputField}>
                      <label htmlFor="form-svc-name" className={styles.label}>
                        Отображаемое название
                      </label>
                      <input
                        id="form-svc-name"
                        value={newName}
                        onChange={(e) => setNewName(e.target.value)}
                        placeholder="Например: Корпоративный Moodle LMS"
                        className={styles.textInput}
                      />
                    </div>

                    <div className={styles.inputField}>
                      <label htmlFor="form-svc-url" className={styles.label}>
                        URL-адрес Moodle <span className={styles.reqStar}>*</span>
                      </label>
                      <input
                        id="form-svc-url"
                        value={newUrl}
                        onChange={(e) => setNewUrl(e.target.value)}
                        placeholder="https://moodle.yourcompany.ru"
                        required
                        className={styles.textInput}
                      />
                    </div>

                    <div className={`${styles.inputField} ${styles.inputFieldFull}`}>
                      <label htmlFor="form-svc-shortname" className={styles.label}>
                        Имя внешней службы в Moodle (shortname) <span className={styles.reqStar}>*</span>
                      </label>
                      <input
                        id="form-svc-shortname"
                        value={newService}
                        onChange={(e) => setNewService(e.target.value)}
                        required={authMethod === 'login'}
                        placeholder="moodle_mobile_app"
                        className={styles.textInput}
                      />
                      <span className={styles.fieldHint}>
                        Обычно <code>moodle_mobile_app</code> или имя созданной внешней веб-службы в разделе «Администрирование Moodle».
                      </span>
                    </div>

                    {authMethod === 'token' ? (
                      <div className={`${styles.inputField} ${styles.inputFieldFull}`}>
                        <label htmlFor="form-svc-token" className={styles.label}>
                          Токен веб-службы Moodle {!showEditForm && <span className={styles.reqStar}>*</span>}
                        </label>
                        <div className={styles.passwordWrapper}>
                          <input
                            id="form-svc-token"
                            type={showPasswordInput ? 'text' : 'password'}
                            value={newToken}
                            onChange={(e) => setNewToken(e.target.value)}
                            placeholder={showEditForm ? '••••••••  (оставьте пустым, чтобы не менять)' : 'Вставьте сгенерированный токен'}
                            required={!showEditForm}
                            className={styles.textInput}
                          />
                          <button
                            type="button"
                            className={styles.passwordToggleBtn}
                            onClick={() => setShowPasswordInput((prev) => !prev)}
                            title={showPasswordInput ? 'Скрыть токен' : 'Показать токен'}
                          >
                            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                              {showPasswordInput ? (
                                <>
                                  <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24" />
                                  <line x1="1" y1="1" x2="23" y2="23" />
                                </>
                              ) : (
                                <>
                                  <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                                  <circle cx="12" cy="12" r="3" />
                                </>
                              )}
                            </svg>
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className={styles.inputField}>
                          <label htmlFor="form-svc-login" className={styles.label}>
                            Логин администратора Moodle <span className={styles.reqStar}>*</span>
                          </label>
                          <input
                            id="form-svc-login"
                            value={newLogin}
                            onChange={(e) => setNewLogin(e.target.value)}
                            placeholder="admin"
                            required
                            className={styles.textInput}
                          />
                        </div>

                        <div className={styles.inputField}>
                          <label htmlFor="form-svc-password" className={styles.label}>
                            Пароль администратора {!showEditForm && <span className={styles.reqStar}>*</span>}
                          </label>
                          <div className={styles.passwordWrapper}>
                            <input
                              id="form-svc-password"
                              type={showPasswordInput ? 'text' : 'password'}
                              value={newPassword}
                              onChange={(e) => setNewPassword(e.target.value)}
                              placeholder={showEditForm ? '••••••••  (оставьте пустым, чтобы не менять)' : 'Пароль'}
                              required={!showEditForm}
                              className={styles.textInput}
                            />
                            <button
                              type="button"
                              className={styles.passwordToggleBtn}
                              onClick={() => setShowPasswordInput((prev) => !prev)}
                              title={showPasswordInput ? 'Скрыть пароль' : 'Показать пароль'}
                            >
                              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                                {showPasswordInput ? (
                                  <>
                                    <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24" />
                                    <line x1="1" y1="1" x2="23" y2="23" />
                                  </>
                                ) : (
                                  <>
                                    <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                                    <circle cx="12" cy="12" r="3" />
                                  </>
                                )}
                              </svg>
                            </button>
                          </div>
                        </div>
                      </>
                    )}
                  </div>

                  <div className={styles.formFooterActions}>
                    <button
                      type="submit"
                      disabled={savingService}
                      className={`${styles.btn} ${styles.btnPrimary}`}
                    >
                      {savingService ? (
                        <>
                          <span className={styles.spinner} />
                          <span>Сохранение параметров...</span>
                        </>
                      ) : showEditForm ? (
                        <>
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                            <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" />
                            <polyline points="17 21 17 13 7 13 7 21" />
                            <polyline points="7 3 7 8 15 8" />
                          </svg>
                          <span>Сохранить изменения</span>
                        </>
                      ) : (
                        <>
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                            <path d="M12 5v14" />
                            <path d="M5 12h14" />
                          </svg>
                          <span>Добавить подключение</span>
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      onClick={resetServiceForm}
                      className={`${styles.btn} ${styles.btnSecondary}`}
                    >
                      Отмена
                    </button>
                  </div>
                </form>
              </div>
            )}
          </div>
        </section>

        {/* Двухколоночный блок управления распределением курсов */}
        <div className={styles.workspaceGrid}>
          {/* Левая колонка: Записать на курс */}
          <section className={styles.sectionCard} aria-labelledby="enrol-card-title">
            <div className={styles.cardHeader}>
              <div className={styles.cardTitleWrap}>
                <div>
                  <h2 id="enrol-card-title" className={styles.cardTitle}>Записать на курс</h2>
                </div>
              </div>
            </div>

            <div className={styles.cardContent}>
              <form onSubmit={handleEnrol} className={styles.workflowForm}>
                {/* Выбор сотрудника со строкой быстрого поиска */}
                <div className={styles.formGroup}>
                  <div className={styles.groupHeadRow}>
                    <label htmlFor="enrol-employee-select" className={styles.label}>
                      Сотрудник
                    </label>
                    <span className={styles.subtextMeta}>
                      Всего: {employees.length}
                    </span>
                  </div>

                  {/* Поле быстрого поиска сотрудника */}
                  <div className={styles.searchBoxWrapper}>
                    <svg className={styles.searchIcon} width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <circle cx="11" cy="11" r="8" />
                      <line x1="21" y1="21" x2="16.65" y2="16.65" />
                    </svg>
                    <input
                      type="text"
                      value={employeeSearch}
                      onChange={(e) => setEmployeeSearch(e.target.value)}
                      placeholder="Быстрый поиск по имени, отделу, email..."
                      className={styles.searchInput}
                    />
                    {employeeSearch && (
                      <button
                        type="button"
                        onClick={() => setEmployeeSearch('')}
                        className={styles.searchClearBtn}
                        aria-label="Очистить поиск"
                      >
                        ×
                      </button>
                    )}
                  </div>

                  <div className={styles.selectWrapper}>
                    <select
                      id="enrol-employee-select"
                      value={enrolUserId}
                      onChange={(e) => handleSelectEmployee(e.target.value)}
                      disabled={loadingEmployees}
                      className={styles.nativeSelect}
                    >
                      <option value="">
                        {loadingEmployees
                          ? 'Загрузка списка сотрудников...'
                          : filteredEmployees.length === 0
                            ? 'Сотрудники не найдены'
                            : '— Выберите сотрудника —'}
                      </option>
                      {filteredEmployees.map((emp) => (
                        <option key={emp.id} value={emp.id}>
                          {emp.name} ({emp.email})
                          {emp.department ? ` • ${emp.department}` : ''}
                          {emp.moodle_id != null ? ` • Moodle #${emp.moodle_id}` : ''}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Карточка профиля выбранного сотрудника */}
                {selectedEnrolEmployee ? (
                  <div className={styles.profileCard}>
                    <div className={styles.profileHeader}>
                      <div className={styles.profileAvatar}>
                        {getInitials(selectedEnrolEmployee.name)}
                      </div>
                      <div className={styles.profileInfo}>
                        <div className={styles.profileNameRow}>
                          <span className={styles.profileName}>{selectedEnrolEmployee.name}</span>
                        </div>
                        <span className={styles.profileEmail}>{selectedEnrolEmployee.email}</span>
                      </div>
                    </div>

                    <div className={styles.profileTagsRow}>
                      <span className={styles.tagChip}>
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                          <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
                          <circle cx="12" cy="7" r="4" />
                        </svg>
                        <span>{roleLabelMap[selectedEnrolEmployee.role.toLowerCase()] || selectedEnrolEmployee.role}</span>
                      </span>

                      {selectedEnrolEmployee.department && (
                        <span className={styles.tagChip}>
                          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                            <rect x="2" y="7" width="20" height="14" rx="2" ry="2" />
                            <path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16" />
                          </svg>
                          <span>{selectedEnrolEmployee.department}</span>
                        </span>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className={styles.profileEmptyPlaceholder}>
                    <div className={styles.placeholderIconWrap}>
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
                        <circle cx="12" cy="7" r="4" />
                      </svg>
                    </div>
                    <span className={styles.placeholderText}>
                      Выберите сотрудника в списке выше для отображения карточки профиля
                    </span>
                  </div>
                )}

                {/* Выбор курса Moodle */}
                <div className={styles.formGroup}>
                  <div className={styles.groupHeadRow}>
                    <label htmlFor="enrol-course-select" className={styles.label}>
                      Курс Moodle для назначения
                    </label>
                    {courses.length > 0 && (
                      <span className={styles.subtextMeta}>
                        Доступно для записи: {courses.length}
                      </span>
                    )}
                  </div>

                  <div className={styles.selectWrapper}>
                    <select
                      id="enrol-course-select"
                      value={enrolCourseId}
                      onChange={(e) => setEnrolCourseId(e.target.value)}
                      disabled={courses.length === 0}
                      className={styles.nativeSelect}
                    >
                      <option value="">
                        {courses.length === 0
                          ? 'Сначала синхронизируйте каталог курсов выше'
                          : '— Выберите учебный курс —'}
                      </option>
                      {courses.map((course) => (
                        <option key={course.id} value={course.id}>
                          {course.fullname}
                          {course.shortname ? ` [${course.shortname}]` : ''}
                        </option>
                      ))}
                    </select>
                  </div>
                  {courses.length === 0 && selectedServiceId && (
                    <button
                      type="button"
                      onClick={loadCourses}
                      disabled={loadingCourses}
                      className={styles.inlineLoadPromptBtn}
                    >
                      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                        <path d="M21.5 2v6h-6M21.34 15.57a10 10 0 1 1-.57-8.38l5.67-5.67" />
                      </svg>
                      <span>Нажмите здесь, чтобы загрузить курсы из выбранного сервиса</span>
                    </button>
                  )}
                </div>

                {/* Кнопка записи */}
                <button
                  type="submit"
                  disabled={enrolSubmitting || !enrolUserId || !enrolCourseId}
                  className={`${styles.btn} ${styles.btnPrimary} ${styles.btnFull}`}
                >
                  {enrolSubmitting ? (
                    <>
                      <span className={styles.spinner} />
                      <span>Запись сотрудника на курс...</span>
                    </>
                  ) : (
                    <>
                      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
                        <circle cx="9" cy="7" r="4" />
                        <line x1="19" y1="8" x2="19" y2="14" />
                        <line x1="22" y1="11" x2="16" y2="11" />
                      </svg>
                      <span>Записать на курс</span>
                    </>
                  )}
                </button>
              </form>
            </div>
          </section>

          {/* Правая колонка: Просмотр и отчисление с курсов */}
          <section className={styles.sectionCard} aria-labelledby="user-courses-card-title">
            <div className={styles.cardHeader}>
              <div className={styles.cardTitleWrap}>
                <div>
                  <h2 id="user-courses-card-title" className={styles.cardTitle}>Курсы сотрудника</h2>
                </div>
              </div>

              {selectedUnenrolEmployee && (
                <span className={styles.coursesCountBadge}>
                  {userCourses.length > 0
                    ? pluralizeCourses(userCourses.length)
                    : 'Нет активных курсов'}
                </span>
              )}
            </div>

            <div className={styles.cardContent}>
              <div className={styles.workflowForm}>
                {/* Быстрое переключение сотрудника */}
                <div className={styles.formGroup}>
                  <div className={styles.groupHeadRow}>
                    <label htmlFor="unenrol-employee-select" className={styles.label}>
                      Выбранный сотрудник:
                    </label>
                    {unenrolUserId !== enrolUserId && (
                      <button
                        type="button"
                        onClick={() => handleSelectEmployee(enrolUserId)}
                        className={styles.syncContextLink}
                        title="Синхронизировать с сотрудником, выбранным слева"
                      >
                        Синхронизировать выбор
                      </button>
                    )}
                  </div>

                  <div className={styles.selectWrapper}>
                    <select
                      id="unenrol-employee-select"
                      value={unenrolUserId}
                      onChange={(e) => {
                        const val = e.target.value
                        setUnenrolUserId(val)
                        void loadUserCourses(val)
                      }}
                      disabled={loadingEmployees}
                      className={styles.nativeSelect}
                    >
                      <option value="">
                        {loadingEmployees
                          ? 'Загрузка списка сотрудников...'
                          : '— Выберите сотрудника для просмотра курсов —'}
                      </option>
                      {employees.map((emp) => (
                        <option key={emp.id} value={emp.id}>
                          {emp.name} ({emp.email})
                          {emp.moodle_id != null ? ` • Moodle #${emp.moodle_id}` : ''}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Список записанных курсов */}
                <div className={styles.coursesListBlock}>
                  <div className={styles.groupHeadRow}>
                    <span className={styles.label}>Активные курсы в Moodle</span>
                    {userCourses.length > 0 && (
                      <span className={styles.subtextMeta}>
                        Записано: {userCourses.length}
                      </span>
                    )}
                  </div>

                  {loadingUserCourses ? (
                    <div className={styles.emptyStateBox}>
                      <span className={`${styles.spinner} ${styles.spinnerDark}`} />
                      <span className={styles.emptyStateText}>Загрузка курсов сотрудника из Moodle...</span>
                    </div>
                  ) : !unenrolUserId ? (
                    <div className={styles.emptyStateBox}>
                      <div className={styles.placeholderIconWrap}>
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                          <path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
                          <circle cx="12" cy="7" r="4" />
                        </svg>
                      </div>
                      <span className={styles.emptyStateTitle}>Сотрудник не выбран</span>
                      <span className={styles.emptyStateText}>
                        Выберите сотрудника, чтобы просмотреть список назначенных курсов и успеваемость
                      </span>
                    </div>
                  ) : userCourses.length === 0 ? (
                    <div className={styles.emptyStateBox}>
                      <div className={styles.placeholderIconWrap}>
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                          <circle cx="12" cy="12" r="10" />
                          <line x1="12" y1="8" x2="12" y2="12" />
                          <line x1="12" y1="16" x2="12.01" y2="16" />
                        </svg>
                      </div>
                      <span className={styles.emptyStateTitle}>Нет записанных курсов</span>
                      <span className={styles.emptyStateText}>
                        У сотрудника {selectedUnenrolEmployee?.name} сейчас нет активных курсов в Moodle LMS. Вы можете записать его с помощью формы слева.
                      </span>
                    </div>
                  ) : (
                    <div className={styles.coursesScrollContainer}>
                      {userCourses.map((course, idx) => {
                        const progressVal = course.progress != null ? Math.min(100, Math.max(0, course.progress)) : null
                        const isComplete = progressVal === 100

                        return (
                          <div
                            key={course.id}
                            className={styles.courseItemCard}
                            style={{ animationDelay: `${idx * 30}ms` }}
                          >
                            <div className={styles.courseMainInfo}>
                              <div className={styles.courseTitleRow}>
                                <span className={styles.courseName} title={course.fullname}>
                                  {course.fullname}
                                </span>
                                {course.shortname && (
                                  <span className={styles.courseShortnameChip}>
                                    {course.shortname}
                                  </span>
                                )}
                              </div>

                              <div className={styles.courseProgressRow}>
                                {progressVal != null ? (
                                  <>
                                    <div className={styles.progressTrack} title={`Прогресс: ${progressVal}%`}>
                                      <div
                                        className={`${styles.progressBar} ${
                                          isComplete ? styles.progressBarComplete : ''
                                        }`}
                                        style={{ width: `${progressVal}%` }}
                                      />
                                    </div>
                                    <span
                                      className={`${styles.progressLabel} ${
                                        isComplete ? styles.progressLabelComplete : ''
                                      }`}
                                    >
                                      {isComplete ? 'Завершён (100%)' : `${progressVal}%`}
                                    </span>
                                  </>
                                ) : (
                                  <span className={styles.progressNotTracked}>
                                    Без трекинга прогресса
                                  </span>
                                )}
                              </div>
                            </div>

                            <button
                              type="button"
                              disabled={unenrolSubmitting}
                              onClick={() =>
                                setConfirmUnenrolData({
                                  courseId: course.id,
                                  courseName: course.fullname,
                                })
                              }
                              className={`${styles.btn} ${styles.btnDangerSubtle} ${styles.btnSm}`}
                              title="Отчислить сотрудника с данного курса"
                            >
                              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                                <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
                                <circle cx="9" cy="7" r="4" />
                                <line x1="22" y1="11" x2="16" y2="11" />
                              </svg>
                              <span>Отчислить</span>
                            </button>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </section>
        </div>
      </main>

      {/* Диалог подтверждения удаления сервиса */}
      <ConfirmDialog
        open={confirmDeleteOpen}
        title="Удаление сервиса Moodle"
        message={
          selectedService
            ? `Вы действительно хотите удалить подключение к сервису «${selectedService.name}» (${selectedService.url})?\nЭто действие нельзя отменить.`
            : 'Удалить выбранный сервис Moodle? Это действие нельзя отменить.'
        }
        confirmLabel="Удалить"
        cancelLabel="Отмена"
        danger
        onConfirm={() => {
          void handleDeleteService()
        }}
        onCancel={() => setConfirmDeleteOpen(false)}
      />

      {/* Диалог подтверждения отчисления с курса */}
      <ConfirmDialog
        open={Boolean(confirmUnenrolData)}
        title="Отчисление сотрудника с курса"
        message={
          confirmUnenrolData
            ? `Отчислить сотрудника с курса «${confirmUnenrolData.courseName}»?\nПри необходимости сотрудника можно будет записать повторно в любой момент.`
            : ''
        }
        confirmLabel="Отчислить"
        cancelLabel="Отмена"
        danger
        onConfirm={() => {
          if (confirmUnenrolData) {
            void handleUnenrolCourse(confirmUnenrolData.courseId)
          }
        }}
        onCancel={() => setConfirmUnenrolData(null)}
      />
    </div>
  )
}
