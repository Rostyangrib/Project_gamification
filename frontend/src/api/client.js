import { useCallback, useMemo } from 'react';
import { useAuth } from '../context/AuthContext.jsx';

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

function formatErrorDetail(data, fallback) {
  if (!data || typeof data !== 'object') {
    return typeof data === 'string' && data.trim() ? data : fallback;
  }
  const detail = data.detail ?? data.message;
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail)) {
    const joined = detail
      .map((item) => (typeof item === 'string' ? item : item?.msg))
      .filter(Boolean)
      .join('; ');
    if (joined) return joined;
  }
  if (detail && typeof detail === 'object') {
    return detail.reason || detail.detail || detail.message || fallback;
  }
  return fallback;
}

export const useApi = () => {
  const { token, logout } = useAuth();

  const request = useCallback(async (endpoint, options = {}) => {
    const url = endpoint.startsWith('http') ? endpoint : `${API_BASE_URL}${endpoint}`;
    const headers = {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    };
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }

    const config = {
      ...options,
      headers,
    };

    let response;
    try {
      response = await fetch(url, config);
    } catch (error) {
      if (error?.name === 'AbortError') {
        throw error;
      }
      throw new Error('Нет подключения к серверу');
    }

    if (response.status === 401) {
      logout?.();
      throw new Error('Сессия истекла. Пожалуйста, войдите снова.');
    }

    if (response.status === 204) {
      return null;
    }

    const contentType = response.headers.get('content-type') || '';
    const isJson = contentType.includes('application/json');
    const rawText = await response.text();
    let data = rawText;
    if (isJson && rawText) {
      try {
        data = JSON.parse(rawText);
      } catch {
        data = rawText;
      }
    }

    if (!response.ok) {
      throw new Error(formatErrorDetail(data, `Ошибка ${response.status}`));
    }

    return data;
  }, [token, logout]);

  return useMemo(() => ({
    get: (endpoint, options = {}) => request(endpoint, { method: 'GET', ...options }),
    post: (endpoint, body, options = {}) => request(endpoint, { method: 'POST', body: JSON.stringify(body), ...options }),
    put: (endpoint, body, options = {}) => request(endpoint, { method: 'PUT', body: JSON.stringify(body), ...options }),
    patch: (endpoint, body, options = {}) => request(endpoint, { method: 'PATCH', body: JSON.stringify(body), ...options }),
    delete: (endpoint, options = {}) => request(endpoint, { method: 'DELETE', ...options }),
  }), [request]);
};
