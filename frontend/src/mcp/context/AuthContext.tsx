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
import { isAxiosError } from 'axios'
import api from '../api/client'
import type { User } from '../types/auth'

interface AuthContextValue {
  user: User | null
  isLoading: boolean
  loginWithPlatform: (platformToken: string) => Promise<void>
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
    } catch (error) {
      if (revision !== authRevision.current) return
      const status = isAxiosError(error) ? error.response?.status : undefined
      if (status === 401 || status === 403) {
        setUser(null)
      }
    }
  }, [])

  useEffect(() => {
    const handlePageShow = (event: PageTransitionEvent) => {
      if (event.persisted) {
        void refreshUser()
      }
    }
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'visible') {
        void refreshUser()
      }
    }

    window.addEventListener('pageshow', handlePageShow)
    document.addEventListener('visibilitychange', handleVisibilityChange)

    return () => {
      window.removeEventListener('pageshow', handlePageShow)
      document.removeEventListener('visibilitychange', handleVisibilityChange)
    }
  }, [refreshUser])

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

  const value = useMemo(
    () => ({ user, isLoading, loginWithPlatform }),
    [user, isLoading, loginWithPlatform],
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
