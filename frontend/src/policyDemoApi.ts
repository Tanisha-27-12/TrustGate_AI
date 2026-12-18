import { useCallback, useEffect, useRef, useState } from 'react'
import { z } from 'zod'
import { api } from './api'

const stepSchema = z.object({
  tool: z.string(),
  title: z.string(),
  status: z.enum(['waiting', 'pending', 'executed', 'failed', 'blocked', 'rejected', 'skipped']),
  detail: z.string().nullish(),
  args: z.record(z.string(), z.unknown()).optional(),
  preview: z.object({ path: z.string(), diff: z.string() }).optional(),
  rule: z.object({
    id: z.string(),
    effect: z.enum(['Allow', 'Block', 'Needs approval']),
    description: z.string().nullish(),
  }).optional(),
  result: z.record(z.string(), z.unknown()).optional(),
  approvalId: z.string().optional(),
  review: z.enum(['approved', 'rejected']).optional(),
})

const demoSchema = z.object({
  session: z.string(),
  turns: z.array(z.object({
    id: z.string(),
    message: z.string(),
    text: z.string(),
    question: z.boolean(),
    summary: z.string(),
    steps: z.array(stepSchema),
  })),
})

type Demo = z.infer<typeof demoSchema>
export type PolicyStep = z.infer<typeof stepSchema>

function storedSession(key: string) {
  try {
    return sessionStorage.getItem(key) ?? undefined
  } catch {
    return undefined
  }
}

export function usePolicyDemo(endpoint: 'policy-demo' | 'unprotected-execution' = 'policy-demo') {
  const key = `observatory:chat:${endpoint}`
  const [initialSession] = useState(() => storedSession(key))
  const [demo, setDemo] = useState<Demo>()
  const [busy, setBusy] = useState(Boolean(initialSession))
  const [error, setError] = useState('')
  const pending = useRef(false)
  const session = useRef(initialSession)
  const retry = useRef<{ message: string; requestId: string }>(undefined)

  const post = useCallback((body: object) => {
    return api(endpoint, demoSchema, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Observatory': '1' },
      body: JSON.stringify(body),
    })
  }, [endpoint])

  const rememberSession = useCallback((id: string | undefined) => {
    session.current = id
    try {
      if (id) sessionStorage.setItem(key, id)
      else sessionStorage.removeItem(key)
    } catch {
      // The chat still works for the current page when storage is unavailable.
    }
  }, [key])

  const update = useCallback(async (request: () => Promise<Demo>) => {
    if (pending.current) return false
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const next = await request()
      rememberSession(next.session)
      setDemo(next)
      return true
    } catch (err) {
      const message = err instanceof Error ? err.message : 'The local demo request failed.'
      if (message === 'This demo session expired. Reset the demo to reconnect.') {
        rememberSession(undefined)
        retry.current = undefined
        setDemo(undefined)
        setError('This demo session expired. Send a message in chat to start a new session.')
      } else {
        setError(message === 'Unknown endpoint.' || message === 'Unknown or invalid demo request.'
          ? 'The running local adapter is out of date. Restart the Python adapter and refresh the page.'
          : message)
      }
      return false
    } finally {
      pending.current = false
      setBusy(false)
    }
  }, [rememberSession])

  useEffect(() => {
    if (initialSession) void update(() => post({ operation: 'resume', session: initialSession }))
  }, [initialSession, post, update])

  function send(message: string) {
    return update(async () => {
      if (!session.current) rememberSession((await post({ operation: 'start' })).session)
      const submission = retry.current?.message === message
        ? retry.current
        : { message, requestId: crypto.randomUUID() }
      retry.current = submission
      const next = await post({ operation: 'message', session: session.current, ...submission })
      retry.current = undefined
      return next
    })
  }

  function review(approvalId: string, approved: boolean) {
    return update(() => post({ operation: 'review', session: session.current, approvalId, approved }))
  }

  function reset() {
    return update(async () => {
      const next = session.current
        ? await post({ operation: 'reset', session: session.current })
        : await post({ operation: 'start' })
      retry.current = undefined
      return next
    })
  }

  return { turns: demo?.turns ?? [], busy, error, send, review, reset }
}

export type PolicyChat = ReturnType<typeof usePolicyDemo>
