import { useEffect, useState } from 'react'
import { isAxiosError } from 'axios'
import { Link, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import ProtectedRoute from './components/ProtectedRoute'
import ChatPage from './pages/ChatPage'
import ManagerPage from './pages/ManagerPage'

function RootRoute() {
  const { user, isLoading } = useAuth()

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-slate-600 dark:text-slate-300 text-base">Загрузка...</div>
      </div>
    )
  }

  return <Navigate to={user ? '/assistant/chat' : '/'} replace />
}

interface SsoError {
  status: number | null
  message: string
}

function McpSessionGate({
  platformToken,
  onAuthExpired,
}: {
  platformToken: string
  onAuthExpired?: () => void
}) {
  const { loginWithPlatform } = useAuth()
  const [isReady, setIsReady] = useState(false)
  const [ssoError, setSsoError] = useState<SsoError | null>(null)

  useEffect(() => {
    let isMounted = true
    setIsReady(false)
    setSsoError(null)

    loginWithPlatform(platformToken)
      .catch((error: unknown) => {
        if (!isMounted) return
        if (isAxiosError(error)) {
          const detail = error.response?.data?.detail
          const reason = error.response?.data?.reason
          setSsoError({
            status: error.response?.status ?? null,
            message:
              (typeof reason === 'string' && reason) ||
              (typeof detail === 'string' && detail) ||
              'Не удалось проверить доступ к MCP',
          })
        } else {
          setSsoError({ status: null, message: 'Не удалось проверить доступ к MCP' })
        }
      })
      .finally(() => {
        if (isMounted) setIsReady(true)
      })

    return () => {
      isMounted = false
    }
  }, [loginWithPlatform, platformToken])

  useEffect(() => {
    if (isReady && ssoError?.status === 401 && onAuthExpired) {
      onAuthExpired()
    }
  }, [isReady, ssoError, onAuthExpired])

  if (!isReady) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-slate-600 dark:text-slate-300 text-base">Проверка сессии и правил доступа...</div>
      </div>
    )
  }

  if (ssoError?.status === 401) {
    return <Navigate to="/login" replace />
  }

  if (ssoError) {
    return (
      <div className="min-h-screen flex items-center justify-center px-4">
        <div className="w-full max-w-md rounded-lg border border-red-200 dark:border-red-900/60 bg-white dark:bg-slate-900 p-8 text-center shadow-sm">
          <h1 className="text-xl font-semibold text-red-800 dark:text-red-300">Доступ к MCP запрещён</h1>
          <p className="mt-3 text-sm text-red-700 dark:text-red-200">{ssoError.message}</p>
          <Link
            to="/"
            className="mt-6 inline-block rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
          >
            Вернуться на платформу
          </Link>
        </div>
      </div>
    )
  }

  return (
    <Routes>
      <Route path="/" element={<RootRoute />} />
      <Route element={<ProtectedRoute />}>
        <Route path="chat" element={<ChatPage />} />
        <Route path="manager" element={<ManagerPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/assistant" replace />} />
    </Routes>
  )
}

interface AppProps {
  platformToken: string | null
  isPlatformAuthenticated: boolean
  onAuthExpired?: () => void
}

export default function App({ platformToken, isPlatformAuthenticated, onAuthExpired }: AppProps) {
  if (!isPlatformAuthenticated || !platformToken) {
    return <Navigate to="/login" replace />
  }

  return (
    <AuthProvider>
      <McpSessionGate platformToken={platformToken} onAuthExpired={onAuthExpired} />
    </AuthProvider>
  )
}
