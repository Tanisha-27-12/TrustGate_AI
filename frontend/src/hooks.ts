import { useEffect, useState } from 'react'
import type { z } from 'zod'
import { api } from './api'

export const message = (e: unknown) =>
  e instanceof Error ? e.message : 'Request failed.'
export function useResource<T>(
  path: string,
  schema: z.ZodType<T>,
  interval?: number,
  enabled = true,
) {
  const [result, set] = useState<{ path: string; data?: T; error?: string }>({
    path,
  })
  const [version, reload] = useState(0)
  useEffect(() => {
    if (!enabled) return
    let active = true
    let timeout: ReturnType<typeof setTimeout>
    const ctrl = new AbortController()
    async function read() {
      try {
        const data = await api(path, schema, {
          signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(60000)]),
        })
        if (active) set({ path, data })
      } catch (e) {
        if (active) set({ path, error: message(e) })
      }
      if (active && interval) timeout = setTimeout(read, interval)
    }
    void read()
    return () => {
      active = false
      ctrl.abort()
      clearTimeout(timeout)
    }
  }, [path, schema, interval, version, enabled])
  return {
    ...(result.path === path ? result : {}),
    retry: () => reload((x) => x + 1),
  }
}
