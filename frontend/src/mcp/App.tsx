import { useEffect, useState } from 'react'
import { isAxiosError } from 'axios'
import { Link, Navigate, Route, Routes } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import { AuthProvider, useAuth } from './context/AuthContext'
import ProtectedRoute from './components/ProtectedRoute'
import ChatPage from './pages/ChatPage'
import ManagerPage from './pages/ManagerPage'
import WelcomePage from './pages/WelcomePage'

function RootRoute() {
  const { user, isLoading } = useAuth()

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-blue-50">
        <div className="text-blue-700 text-base">Загрузка...</div>
      </div>
    )
  }

  return <Navigate to={user ? '/assistant/chat' : '/login'} replace />
}

interface SsoError {
  status: number | null
  message: string
}

function McpSessionGate({ platformToken }: { platformToken: string }) {
  const { loginWithPlatform } = useAuth()
  const [isReady, setIsReady] = useState(false)
  const [ssoError, setSsoError] = useState<SsoError | null>(null)

  useEffect(() => {
    let isMounted = true

    loginWithPlatform(platformToken)
      .then(() => {
        if (isMounted) setIsReady(true)
      })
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

  if (!isReady) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-blue-50">
        <div className="text-blue-700 text-base">Проверка сессии и правил доступа...</div>
      </div>
    )
  }

  if (ssoError?.status === 401) {
    return <Navigate to="/login" replace />
  }

  if (ssoError) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-blue-50 px-4">
        <div className="w-full max-w-md rounded-lg border border-red-200 bg-white p-8 text-center shadow-sm">
          <h1 className="text-xl font-semibold text-red-800">Доступ к MCP запрещён</h1>
          <p className="mt-3 text-sm text-red-700">{ssoError.message}</p>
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
        <Route path="welcome" element={<WelcomePage />} />
      </Route>
      <Route path="*" element={<Navigate to="/assistant" replace />} />
    </Routes>
  )
}

interface AppProps {
  platformToken: string | null
  isPlatformAuthenticated: boolean
}

export default function App({ platformToken, isPlatformAuthenticated }: AppProps) {
  if (!isPlatformAuthenticated || !platformToken) {
    return <Navigate to="/login" replace />
  }

  return (
    <AuthProvider>
      <Toaster
        position="top-right"
        containerStyle={{
          top: '88px',
        }}
        toastOptions={{
          duration: 4000,
          style: {
            background: '#ffffff',
            color: '#1e3a8a',
            border: '1px solid #bfdbfe',
          },
        }}
      />
      <McpSessionGate platformToken={platformToken} />
    </AuthProvider>
  )
}
