export const STATUS_SEMANTICS = {
  todo: {
    bg: 'bg-blue-50 dark:bg-blue-950/40', border: 'border-blue-200 dark:border-blue-800/60', text: 'text-blue-700 dark:text-blue-300', dot: 'bg-blue-500', step: 1, desc: 'Ожидает выполнения',
    calendar: { background: '#eff6ff', darkBackground: 'rgba(23, 37, 84, 0.4)', text: '#1d4ed8', darkText: '#93c5fd', dot: '#3b82f6' },
  },
  in_progress: {
    bg: 'bg-amber-50 dark:bg-amber-950/40', border: 'border-amber-200 dark:border-amber-800/60', text: 'text-amber-700 dark:text-amber-300', dot: 'bg-amber-500', step: 2, desc: 'В работе',
    calendar: { background: '#fffbeb', darkBackground: 'rgba(69, 26, 3, 0.4)', text: '#b45309', darkText: '#fcd34d', dot: '#f59e0b' },
  },
  'hold done': {
    bg: 'bg-purple-50 dark:bg-purple-950/40', border: 'border-purple-200 dark:border-purple-800/60', text: 'text-purple-700 dark:text-purple-300', dot: 'bg-purple-500', step: 3, desc: 'На проверке',
    calendar: { background: '#faf5ff', darkBackground: 'rgba(59, 7, 100, 0.4)', text: '#7e22ce', darkText: '#d8b4fe', dot: '#a855f7' },
  },
  hold_done: {
    bg: 'bg-purple-50 dark:bg-purple-950/40', border: 'border-purple-200 dark:border-purple-800/60', text: 'text-purple-700 dark:text-purple-300', dot: 'bg-purple-500', step: 3, desc: 'На проверке',
    calendar: { background: '#faf5ff', darkBackground: 'rgba(59, 7, 100, 0.4)', text: '#7e22ce', darkText: '#d8b4fe', dot: '#a855f7' },
  },
  done: {
    bg: 'bg-emerald-50 dark:bg-emerald-950/40', border: 'border-emerald-200 dark:border-emerald-800/60', text: 'text-emerald-700 dark:text-emerald-300', dot: 'bg-emerald-500', step: 4, desc: 'Выполнено',
    calendar: { background: '#ecfdf5', darkBackground: 'rgba(2, 44, 34, 0.4)', text: '#047857', darkText: '#6ee7b7', dot: '#10b981' },
  },
  wasted: {
    bg: 'bg-rose-50 dark:bg-rose-950/40', border: 'border-rose-200 dark:border-rose-800/60', text: 'text-rose-700 dark:text-rose-300', dot: 'bg-rose-500', step: 5, desc: 'Отменено',
    calendar: { background: '#fff1f2', darkBackground: 'rgba(76, 5, 25, 0.4)', text: '#be123c', darkText: '#fda4af', dot: '#f43f5e' },
  },
};

export const DEFAULT_STATUS_SEMANTICS = {
  bg: 'bg-slate-50 dark:bg-slate-800/40', border: 'border-slate-200 dark:border-slate-700', text: 'text-slate-700 dark:text-slate-300', dot: 'bg-slate-400', step: 0, desc: 'Пользовательский статус',
  calendar: { background: '#f8fafc', darkBackground: 'rgba(30, 41, 59, 0.72)', text: '#334155', darkText: '#cbd5e1', dot: '#94a3b8' },
};

export const normalizeTaskStatusCode = (code = '') => String(code).toLowerCase().trim();

export const getStatusStyle = (code = '') =>
  STATUS_SEMANTICS[normalizeTaskStatusCode(code)] || DEFAULT_STATUS_SEMANTICS;

export const getCalendarStatusStyle = (code = '') => getStatusStyle(code).calendar;
