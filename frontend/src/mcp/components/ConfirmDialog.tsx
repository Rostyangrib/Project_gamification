import { useEffect } from 'react'

interface ConfirmDialogProps {
  open: boolean
  title: string
  message: string
  confirmLabel?: string
  cancelLabel?: string
  danger?: boolean
  onConfirm: () => void
  onCancel: () => void
}

export default function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = 'Подтвердить',
  cancelLabel = 'Отмена',
  danger = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  useEffect(() => {
    if (!open) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCancel()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [open, onCancel])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button
        type="button"
        aria-label="Закрыть"
        className="absolute inset-0 bg-slate-900/40 backdrop-blur-xs"
        style={{
          animation: 'confirmBackdropFade 160ms cubic-bezier(0.23, 1, 0.32, 1) forwards',
        }}
        onClick={onCancel}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        className="relative w-full max-w-md rounded-2xl border border-gray-200/80 dark:border-slate-700/80 bg-white/95 dark:bg-slate-850 p-6 shadow-2xl backdrop-blur-md"
        style={{
          transformOrigin: 'center',
          animation: 'dialogPopIn 180ms cubic-bezier(0.23, 1, 0.32, 1) forwards',
        }}
      >
        <h2 id="confirm-dialog-title" className="text-base font-semibold text-gray-900 dark:text-gray-50 tracking-tight">
          {title}
        </h2>
        <p className="mt-2.5 text-sm text-gray-600 dark:text-gray-300 whitespace-pre-wrap leading-relaxed">
          {message}
        </p>
        <div className="mt-6 flex justify-end gap-2.5">
          <button
            type="button"
            onClick={onCancel}
            className="px-4 py-2 rounded-lg border border-gray-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-gray-50 dark:hover:bg-slate-700/80 text-gray-700 dark:text-gray-200 text-sm font-medium transition-[transform,background-color,border-color] duration-150 active:scale-[0.97] cursor-pointer"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className={`px-4 py-2 rounded-lg text-sm font-semibold text-white transition-[transform,background-color,box-shadow] duration-150 active:scale-[0.97] cursor-pointer shadow-sm ${
              danger
                ? 'bg-red-600 hover:bg-red-700 active:bg-red-800 shadow-red-500/20'
                : 'bg-[#f04a2d] hover:bg-[#dc3e23] active:bg-[#c9351b] shadow-orange-500/25'
            }`}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
      <style>{`
        @keyframes confirmBackdropFade {
          from {
            opacity: 0;
          }
          to {
            opacity: 1;
          }
        }
        @keyframes dialogPopIn {
          0% {
            opacity: 0;
            transform: scale(0.95);
          }
          100% {
            opacity: 1;
            transform: scale(1);
          }
        }
        @media (prefers-reduced-motion: reduce) {
          [role="dialog"], button {
            animation: none !important;
            transition: none !important;
            transform: none !important;
          }
        }
      `}</style>
    </div>
  )
}
