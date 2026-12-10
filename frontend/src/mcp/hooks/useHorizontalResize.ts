import { useCallback, useEffect, useRef, useState } from 'react'

interface UseHorizontalResizeOptions {
  defaultWidth: number
  minWidth: number
  maxWidth: number
  storageKey?: string
}

function safeReadNumber(key: string | undefined, fallback: number): number {
  if (!key) return fallback
  try {
    const saved = localStorage.getItem(key)
    const parsed = saved ? Number(saved) : fallback
    return Number.isFinite(parsed) ? parsed : fallback
  } catch {
    return fallback
  }
}

function safeWriteNumber(key: string | undefined, value: number): void {
  if (!key) return
  try {
    localStorage.setItem(key, String(value))
  } catch {
    /* storage is optional */
  }
}

export function useHorizontalResize({
  defaultWidth,
  minWidth,
  maxWidth,
  storageKey,
}: UseHorizontalResizeOptions) {
  const containerRef = useRef<HTMLDivElement>(null)
  const widthRef = useRef(defaultWidth)

  const [width, setWidth] = useState(() => safeReadNumber(storageKey, defaultWidth))
  const [isResizing, setIsResizing] = useState(false)

  widthRef.current = width

  const startResize = useCallback(() => {
    setIsResizing(true)
  }, [])

  const adjustWidth = useCallback((delta: number) => {
    const container = containerRef.current
    const dynamicMax = container ? Math.min(maxWidth, container.getBoundingClientRect().width * 0.62) : maxWidth
    setWidth((current) => {
      const next = Math.min(dynamicMax, Math.max(minWidth, current + delta))
      widthRef.current = next
      safeWriteNumber(storageKey, next)
      return next
    })
  }, [maxWidth, minWidth, storageKey])

  useEffect(() => {
    const clampToContainer = () => {
      const container = containerRef.current
      if (!container || container.getBoundingClientRect().width <= 0) return
      const dynamicMax = Math.min(maxWidth, container.getBoundingClientRect().width * 0.62)
      setWidth((current) => Math.min(dynamicMax, Math.max(minWidth, current)))
    }
    clampToContainer()
    window.addEventListener('resize', clampToContainer)
    return () => window.removeEventListener('resize', clampToContainer)
  }, [maxWidth, minWidth])

  useEffect(() => {
    if (!isResizing) return

    const onMouseMove = (event: MouseEvent) => {
      const container = containerRef.current
      if (!container) return

      const rect = container.getBoundingClientRect()
      const dynamicMax = Math.min(maxWidth, rect.width * 0.62)
      const nextWidth = Math.min(dynamicMax, Math.max(minWidth, rect.right - event.clientX))
      setWidth(nextWidth)
    }

    const stopResize = () => {
      setIsResizing(false)
      safeWriteNumber(storageKey, widthRef.current)
    }

    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'

    window.addEventListener('mousemove', onMouseMove)
    window.addEventListener('mouseup', stopResize)
    window.addEventListener('blur', stopResize)

    return () => {
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
      window.removeEventListener('mousemove', onMouseMove)
      window.removeEventListener('mouseup', stopResize)
      window.removeEventListener('blur', stopResize)
    }
  }, [isResizing, maxWidth, minWidth, storageKey])

  return {
    containerRef,
    width,
    isResizing,
    startResize,
    adjustWidth,
  }
}
