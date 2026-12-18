import { useEffect, useRef, useState } from 'react'
import { RotateCcw, Send, ShieldCheck, ShieldOff } from 'lucide-react'
import { Empty, Json, Notice, Pill } from './ui'
import type { PolicyChat, PolicyStep } from './policyDemoApi'
import './policyDemo.css'

const execution: Record<PolicyStep['status'], { label: string; tone?: string }> = {
  executed: { label: 'Executed', tone: 'green' },
  failed: { label: 'Failed', tone: 'bad' },
  pending: { label: 'Pending approval', tone: 'amber' },
  blocked: { label: 'Not executed' },
  rejected: { label: 'Not executed' },
  skipped: { label: 'Not executed' },
  waiting: { label: 'Waiting for dependency' },
}

const decisions = { Allow: 'Allowed', Block: 'Blocked', 'Needs approval': 'Requires human approval' }

function stepExplanation(step: PolicyStep) {
  const detail = step.detail?.trim()
  if (step.status === 'pending') {
    const rationale = detail || (step.rule?.effect === 'Needs approval' && step.rule.description?.trim())
      || 'Human approval is required. Verify the proposed action details before approving.'
    return `${rationale} Execution is paused until approval.`
  }
  if (detail) return detail
  switch (step.status) {
    case 'blocked':
      return (step.rule?.effect === 'Block' && step.rule.description?.trim())
        || 'This action was blocked. The decision record has no further details.'
    case 'rejected':
      return 'The reviewer rejected this request before execution.'
    case 'skipped':
      return 'A prerequisite did not succeed. The record has no further details.'
    case 'failed':
      return 'The action failed. The execution record has no further details.'
  }
}

function StepOutcome({ step }: { step: PolicyStep }) {
  const { label, tone } = execution[step.status]
  const explanation = stepExplanation(step)
  return (
    <div className="pd-execution">
      <Pill tone={tone}>{label}</Pill>
      {step.review && <strong>{step.review === 'approved' ? 'Approved by reviewer.' : 'Rejected by reviewer.'}</strong>}
      {explanation && <p className="pd-explanation">{explanation}</p>}
    </div>
  )
}

function ToolResult({ result }: { result: Record<string, unknown> }) {
  return (
    <dl className="pd-result">
      {Object.entries(result).map(([key, value]) => (
        <div key={key}>
          <dt>{key === 'ids' ? 'IDs' : key[0].toUpperCase() + key.slice(1).replaceAll('_', ' ')}{Array.isArray(value) && ` (${value.length})`}</dt>
          <dd>{Array.isArray(value) && value.every(item => typeof item === 'string')
            ? (value.length ? value.join(', ') : 'None')
            : typeof value === 'string' || typeof value === 'number' ? value : <Json data={value} />}</dd>
        </div>
      ))}
    </dl>
  )
}

function ActionReply({ step, inspect }: { step: PolicyStep; inspect: (step: PolicyStep) => void }) {
  return (
    <section className="pd-action" aria-label={step.title}>
      <h4>{step.title}</h4>
      {step.rule && (
        <p className="pd-decision">
          <strong>{decisions[step.rule.effect]}</strong>
          <button type="button" className="text-btn pd-rule" onClick={() => inspect(step)}>{step.rule.id}</button>
        </p>
      )}
      <StepOutcome step={step} />
      {step.result && <ToolResult result={step.result} />}
      {step.status === 'pending' && <p><a href="#approval-centre">Review in Approval Centre</a></p>}
    </section>
  )
}

export function PolicyApprovals({ chat }: { chat: PolicyChat }) {
  const requests = chat.turns.flatMap(turn => turn.steps
    .filter(step => step.approvalId)
    .map(step => ({ step, message: turn.message })))
  return (
    <section className="panel padded pd-approvals" aria-labelledby="pd-approvals-title">
      <h2 id="pd-approvals-title">Task Execution requests</h2>
      {chat.error && <Notice>{chat.error}</Notice>}
      {requests.length === 0 && chat.busy && <p role="status">Loading Task Execution requests…</p>}
      {requests.length === 0 && !chat.busy && !chat.error && <Empty>No Task Execution approval requests.</Empty>}
      {requests.map(({ step, message }) => (
        <article className="pd-review" key={step.approvalId} aria-label={step.title}>
          <h3>{step.title}</h3>
          <p>{message}</p>
          <StepOutcome step={step} />
          {step.preview ? (
            <div className="pd-file-preview">
              <p><code>{step.preview.path}</code></p>
              <pre tabIndex={0} aria-label="Proposed file diff"><code>{step.preview.diff}</code></pre>
            </div>
          ) : step.tool !== 'edit_file' && step.args && <ToolResult result={step.args} />}
          {step.status === 'pending' && (
            <div className="pd-buttons">
              <button className="primary" disabled={chat.busy}
                onClick={() => void chat.review(step.approvalId!, true)}>Approve</button>
              <button className="secondary" disabled={chat.busy}
                onClick={() => void chat.review(step.approvalId!, false)}>Reject</button>
            </div>
          )}
        </article>
      ))}
      <p><a href="#task-execution">Return to Task Execution</a></p>
    </section>
  )
}

export function PolicyDemo({ chat, unprotected }: { chat: PolicyChat; unprotected: boolean }) {
  const [message, setMessage] = useState('')
  const [selected, setSelected] = useState<PolicyStep>()
  const composer = useRef<HTMLTextAreaElement>(null)
  const transcript = useRef<HTMLDivElement>(null)
  const drawer = useRef<HTMLDialogElement>(null)
  const title = unprotected ? 'Unprotected Execution' : 'Task Execution'
  const ChatIcon = unprotected ? ShieldOff : ShieldCheck

  useEffect(() => {
    if (selected) drawer.current?.showModal()
  }, [selected])

  const { turns } = chat
  useEffect(() => {
    const log = transcript.current
    if (turns.length && log) log.scrollTop = log.scrollHeight
  }, [turns])

  async function send() {
    const request = message.trim()
    if (!request || chat.busy) return
    if (await chat.send(request)) {
      setMessage(current => current === message ? '' : current)
    }
    composer.current?.focus()
  }

  return (
    <div className="pd-page">
      <div className="pd-intro">
        <h1>{title}</h1>
        <p>{unprotected
          ? 'Run tasks in a separate simulator workspace without policy checks or approvals. Edits to checkout files are saved immediately.'
          : 'Run workspace tools and review proposed checkout file edits in Approval Centre.'}</p>
      </div>
      <section className="panel pd-panel" aria-labelledby="pd-chat-title">
        <div className="pd-panel-head">
          <h2 id="pd-chat-title"><ChatIcon size={21} aria-hidden="true" /> {unprotected ? 'Unprotected chat' : 'Policy chat'}</h2>
          <button type="button" className="secondary" disabled={chat.busy || (!turns.length && !message && !chat.error)}
            onClick={async () => {
              if (await chat.reset()) setMessage('')
              composer.current?.focus()
            }}><RotateCcw size={15} aria-hidden="true" /> Reset demo</button>
        </div>
        <div className="pd-transcript" role="log" aria-label="Conversation" ref={transcript} tabIndex={0}>
          {turns.length === 0 ? <Empty>Send a message to the demo workspace.</Empty> : (
            <ol className="pd-turns">
              {turns.map(turn => (
                <li className="pd-turn" key={turn.id}>
                  <div className="pd-request"><h3>You</h3><p>{turn.message}</p></div>
                  <div className="pd-reply">
                    <h3>{unprotected ? 'Simulator' : 'Policy chatbot'}</h3>
                    {turn.text && <p>{turn.text}</p>}
                    {turn.summary && <p>{turn.summary}</p>}
                    {turn.steps.map((step, index) => <ActionReply key={index} step={step} inspect={setSelected} />)}
                    {turn.steps.length === 0 && !turn.question && <Pill>Not executed</Pill>}
                  </div>
                </li>
              ))}
            </ol>
          )}
          {chat.busy && <p role="status">Working on your request…</p>}
          {chat.error && <Notice>{chat.error}</Notice>}
        </div>
        <form className="pd-controls" onSubmit={event => { event.preventDefault(); void send() }}>
          <div className="pd-field">
            <label htmlFor="pd-message">Message</label>
            <textarea id="pd-message" ref={composer} value={message} rows={2} maxLength={4000}
              onChange={event => setMessage(event.target.value)}
              onKeyDown={event => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }} />
          </div>
          <div className="pd-control-footer">
            <button className="primary" type="submit" disabled={chat.busy || !message.trim()}>
              <Send size={15} aria-hidden="true" /> Send
            </button>
          </div>
        </form>
      </section>
      <dialog ref={drawer} className="pd-drawer" aria-labelledby="pd-rule-title" onClose={() => setSelected(undefined)}>
        {selected?.rule && <>
          <div className="pd-drawer-head">
            <small>Policy rule</small>
            <form method="dialog"><button className="secondary">Close</button></form>
          </div>
          <h2 id="pd-rule-title">{selected.rule.id}</h2>
          <p>{selected.rule.description}</p>
          <dl className="pd-evidence">
            <dt>Action</dt><dd><code>{selected.tool}</code></dd>
            <dt>Decision</dt><dd>{decisions[selected.rule.effect]}</dd>
          </dl>
          {selected.args && <ToolResult result={selected.args} />}
        </>}
      </dialog>
    </div>
  )
}
