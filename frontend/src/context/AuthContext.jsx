// src/context/AuthContext.jsx
import { createContext, useCallback, useContext, useEffect, useState } from 'react';

const AuthContext = createContext();
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

function readStoredUser() {
  try {
    const raw = localStorage.getItem('auth_user');
    return raw ? JSON.parse(raw) : null;
  } catch {
    localStorage.removeItem('auth_user');
    return null;
  }
}

export const AuthProvider = ({ children }) => {
  const [authState, setAuthState] = useState(() => {
    const token = localStorage.getItem('auth_token');
    return {
      token,
      user: readStoredUser(),
      isAuthenticated: !!token,
    };
  });

  const setToken = useCallback((token, user = null) => {
    localStorage.setItem('auth_token', token);
    setAuthState((prev) => {
      const nextUser = user || prev.user;
      if (nextUser) {
        localStorage.setItem('auth_user', JSON.stringify(nextUser));
      }
      return {
        token,
        user: nextUser,
        isAuthenticated: true,
      };
    });
  }, []);

  const updateUser = useCallback((nextUser) => {
    if (!nextUser) return;
    setAuthState((prev) => {
      const mergedUser = { ...prev.user, ...nextUser };
      localStorage.setItem('auth_user', JSON.stringify(mergedUser));
      return {
        ...prev,
        user: mergedUser,
        isAuthenticated: !!prev.token,
      };
    });
  }, []);

  const logout = useCallback(() => {
    fetch(`${API_BASE_URL}/api/auth/logout`, {
      method: 'POST',
      credentials: 'include',
    }).catch(() => undefined);
    localStorage.removeItem('auth_token');
    localStorage.removeItem('auth_user');
    setAuthState({
      token: null,
      user: null,
      isAuthenticated: false,
    });
  }, []);

  useEffect(() => {
    const token = authState.token;
    if (!token) return undefined;

    const controller = new AbortController();
    let active = true;

    const loadUserData = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/users/me`, {
          method: 'GET',
          signal: controller.signal,
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
        });

        if (!active) return;

        if (response.ok) {
          const userData = await response.json();
          if (!active) return;
          setAuthState((prev) => {
            if (prev.token !== token) return prev;
            const mergedUser = { ...prev.user, ...userData };
            localStorage.setItem('auth_user', JSON.stringify(mergedUser));
            return {
              ...prev,
              user: mergedUser,
            };
          });
        } else if (response.status === 401) {
          localStorage.removeItem('auth_token');
          localStorage.removeItem('auth_user');
          setAuthState({
            token: null,
            user: null,
            isAuthenticated: false,
          });
        }
      } catch (error) {
        if (error?.name !== 'AbortError') {
          console.error('Ошибка загрузки данных пользователя:', error);
        }
      }
    };

    loadUserData();
    return () => {
      active = false;
      controller.abort();
    };
  }, [authState.token]);

  return (
    <AuthContext.Provider value={{ ...authState, setToken, logout, updateUser }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return context;
};
