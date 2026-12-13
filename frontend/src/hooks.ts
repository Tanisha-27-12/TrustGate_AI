import { useCallback, useEffect, useRef, useState } from 'react'
import type { z } from 'zod'
import { api, jobSchema, type Job, type Proposal } from './api'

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

export function useComparison() {
  const [job, setJob] = useState<Job>()
  const [key, setKey] = useState(() =>
    sessionStorage.getItem('observatory-key'),
  )
  const [error, setError] = useState('')
  const pending = useRef(false)
  const [sending, setSending] = useState(false)
  const [epoch, setEpoch] = useState(0)
  useEffect(() => {
    if (!key || sending) return
    let active = true
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const data = await api('comparison/' + key, jobSchema)
        if (!active) return
        setJob(data)
        setError('')
        if (data.status === 'running') timer = setTimeout(poll, 450)
      } catch (e) {
        if (active)
          setError(
            message(e) +
              ' Check the recorded request before starting another comparison.',
          )
      }
    }
    void poll()
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [key, sending, epoch])
  const run = async (
    scenario: string,
    proposal: Proposal,
    configurations: string[],
    profile: string,
  ) => {
    if (pending.current || job?.status === 'running' || (key && !job)) return
    pending.current = true
    setSending(true)
    setError('')
    const next = crypto.randomUUID()
    sessionStorage.setItem('observatory-key', next)
    setKey(next)
    setJob(undefined)
    try {
      const data = await api('compare', jobSchema, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Observatory': '1' },
        body: JSON.stringify({
          key: next,
          mode: 'scripted',
          scenario,
          proposal,
          configurations,
          profile,
        }),
      })
      setJob(data)
    } catch (e) {
      setError(message(e))
    } finally {
      pending.current = false
      setSending(false)
    }
  }
  const reset = useCallback(() => {
    sessionStorage.removeItem('observatory-key')
    setKey(null)
    setJob(undefined)
    setError('')
  }, [])
  return {
    job,
    run,
    reset,
    error,
    sending,
    recheck: () => setEpoch((n) => n + 1),
    recovering: !!key && !job,
  }
}
