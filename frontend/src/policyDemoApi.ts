import { useRef, useState } from 'react'
import { z } from 'zod'
import { api } from './api'

const stepSchema = z.object({
  tool: z.string(),
  title: z.string(),
  status: z.enum(['waiting', 'pending', 'executed', 'failed', 'blocked', 'rejected', 'skipped']),
  detail: z.string(),
  args: z.record(z.string(), z.unknown()).optional(),
  preview: z.object({ path: z.string(), diff: z.string() }).optional(),
  rule: z.object({
    id: z.string(),
    effect: z.enum(['Allow', 'Block', 'Needs approval']),
    description: z.string(),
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

export function usePolicyDemo(endpoint: 'policy-demo' | 'unprotected-execution' = 'policy-demo') {
  const [demo, setDemo] = useState<Demo>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef(false)
  const session = useRef<string>(undefined)
  const retry = useRef<{ message: string; requestId: string }>(undefined)

  function post(body: object) {
    return api(endpoint, demoSchema, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Observatory': '1' },
      body: JSON.stringify(body),
    })
  }

  async function update(request: () => Promise<Demo>) {
    if (pending.current) return false
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const next = await request()
      session.current = next.session
      setDemo(next)
      return true
    } catch (err) {
      const message = err instanceof Error ? err.message : 'The local demo request failed.'
      setError(message === 'Unknown endpoint.'
        ? 'The running local adapter is out of date. Restart the Python adapter and send the message again.'
        : message)
      return false
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  function send(message: string) {
    return update(async () => {
      if (!session.current) session.current = (await post({ operation: 'start' })).session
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
      const next = session.current && !error.includes('session expired')
        ? await post({ operation: 'reset', session: session.current })
        : await post({ operation: 'start' })
      retry.current = undefined
      return next
    })
  }

  return { turns: demo?.turns ?? [], busy, error, send, review, reset }
}

export type PolicyChat = ReturnType<typeof usePolicyDemo>
