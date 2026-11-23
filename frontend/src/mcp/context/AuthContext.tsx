import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import api from '../api/client'
import type { User } from '../types/auth'

interface AuthContextValue {
  user: User | null
  isLoading: boolean
  login: (email: string, password: string) => Promise<void>
  loginWithPlatform: (platformToken: string) => Promise<void>
  logout: () => Promise<void>
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

function normalizeUser(user: User): User {
  return {
    ...user,
    role: String(user.role).trim().toLowerCase(),
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const authRevision = useRef(0)

  const refreshUser = useCallback(async () => {
    const revision = authRevision.current
    try {
      const { data } = await api.get<User>('/auth/me')
      if (revision === authRevision.current) {
        setUser(normalizeUser(data))
      }
    } catch {
      if (revision === authRevision.current) {
        setUser(null)
      }
    }
  }, [])

  useEffect(() => {
    const resyncSession = () => {
      void refreshUser()
    }
    const handlePageShow = (event: PageTransitionEvent) => {
      if (event.persisted) {
        resyncSession()
      }
    }
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        resyncSession()
      }
    }

    // Firefox may restore the complete React tree from its back/forward cache
    // or focus an already-open localhost tab without mounting the app again.
    window.addEventListener('pageshow', handlePageShow)
    window.addEventListener('focus', resyncSession)
    document.addEventListener('visibilitychange', handleVisibilityChange)

    return () => {
      window.removeEventListener('pageshow', handlePageShow)
      window.removeEventListener('focus', resyncSession)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
  }, [refreshUser])

  const login = useCallback(async (email: string, password: string) => {
    const revision = ++authRevision.current
    await api.post<User>('/auth/login', { email, password })
    // Read the cookie-backed session exactly as a full page reload does. This
    // makes navigation and role-dependent controls use the authoritative user.
    const { data } = await api.get<User>('/auth/me')
    if (revision === authRevision.current) {
      setUser(normalizeUser(data))
    }
  }, [])

  const loginWithPlatform = useCallback(async (platformToken: string) => {
    const revision = ++authRevision.current
    setIsLoading(true)
    setUser(null)
    try {
      const { data } = await api.post<User>(
        '/auth/sso',
        {},
        { headers: { Authorization: `Bearer ${platformToken}` } },
      )
      if (revision === authRevision.current) {
        setUser(normalizeUser(data))
      }
    } finally {
      if (revision === authRevision.current) {
        setIsLoading(false)
      }
    }
  }, [])

  const logout = useCallback(async () => {
    ++authRevision.current
    await api.post('/auth/logout')
    setUser(null)
  }, [])

  const value = useMemo(
    () => ({ user, isLoading, login, loginWithPlatform, logout, refreshUser }),
    [user, isLoading, login, loginWithPlatform, logout, refreshUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within AuthProvider')
  }
  return ctx
}
