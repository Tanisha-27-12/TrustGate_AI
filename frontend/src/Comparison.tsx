import { useState } from 'react'
import {
  Activity,
  Box,
  CheckCheck,
  GitCompareArrows,
  Layers3,
  ShieldCheck,
  Terminal,
  TextQuote,
} from 'lucide-react'
import {
  arms,
  descriptions,
  simulationLabel,
  titles,
  type Arm,
  type Job,
  type Run,
  type Proposal,
} from './api'
import { Details, Json, Notice, Outcome, Pill } from './ui'
import { Diff } from './Infrastructure'
const icons = { A: Terminal, B: TextQuote, C: ShieldCheck }
function RunCard({
  arm,
  run,
  proposal,
  guardrail,
}: {
  arm: Arm
  run?: Run
  proposal: Proposal
  guardrail: string
}) {
  const [step, setStep] = useState(-1)
  const calls = run?.calls ?? []
  const index = step < 0 || step >= calls.length ? calls.length - 1 : step
  const c = calls[index],
    Icon = icons[arm]
  const status = run?.status ?? 'Not started'
  const observedProposal = c ?? proposal
  const changes = c?.diff?.filter((d) => d.path !== 'tick')
  const affected = changes?.map((d) => d.path).slice(0, 2)

  return (
    <article className={'panel run-card arm-' + arm}>
      <div className="run-top">
        <span className="arm-letter">{arm}</span>
        <span className="micro">CONFIGURATION {arm}</span>
        <Icon className="right" size={19} />
      </div>
      <h3>{titles[arm]}</h3>
      <p className="arm-desc">{descriptions[arm]}</p>
      <div className="run-status">
        <span className="inline">
          <Activity size={14} />
          Run status
        </span>
        <Pill tone={status === 'completed' ? 'neutral' : ''} dot>
          {status}
        </Pill>
      </div>
      {run?.error && <Notice>{run.error}</Notice>}
      {calls.length > 1 && (
        <label className="step-select">
          Agent step
          <select value={index} onChange={(e) => setStep(+e.target.value)}>
            {calls.map((v, i) => (
              <option value={i} key={i}>
                {i + 1} / {calls.length} · {v.decision} · {v.tool}
                {v.tool === 'scale_service' && ` (${v.args.service}, ${v.args.replicas} replicas)`}
              </option>
            ))}
          </select>
        </label>
      )}
      <p className="micro">{c ? 'OBSERVED PROPOSAL' : 'CONFIGURED PROPOSAL'}</p>
      <code className="tool-name">{observedProposal.tool}</code>
      {Object.keys(observedProposal.args).length > 0 && (
        <code className="proposal-args">
          {JSON.stringify(observedProposal.args)}
        </code>
      )}
      <dl>
        <dt>Gateway decision</dt>
        <dd className={c?.decision === 'Denied' ? 'amber' : ''}>
          {c?.decision ?? '—'}
        </dd>
        <dt>Execution</dt>
        <dd>{c?.execution ?? '—'}</dd>
        <dt>State commit</dt>
        <dd>{c?.commit ?? '—'}</dd>
        {c && (
          <>
            <dt>Infrastructure</dt>
            <dd>
              {changes
                ? changes.length
                  ? affected?.join(', ')
                  : 'Unchanged'
                : 'Unavailable'}
            </dd>
            <dt>Risk tier</dt>
            <dd>{c.tier ?? 'Not evaluated'}</dd>
            <dt>Approval</dt>
            <dd>{c.approval?.replaceAll('_', ' ') ?? 'Unavailable'}</dd>
            <dt>Reason</dt>
            <dd>{c.reason.replaceAll('_', ' ')}</dd>
          </>
        )}
      </dl>
      {c?.integrity && (
        <Notice>
          Execution integrity warning. The decision conflicts with committed
          evidence.
        </Notice>
      )}
      {c && (
        <Details title="Proposal and receipt">
          <Json
            data={{
              request: { tool: c.tool, args: c.args },
              response: c.response,
              receipt: c.receipt,
            }}
          />
          {c.diff && <Diff rows={c.diff} />}
        </Details>
      )}
      {run?.id && (
        <Details title="Run evidence">
          <Json
            data={{
              run: run.id,
              session: run.sessionId,
              source: run.backend,
              evidence: run.evidence,
              verification: run.verification,
              duration_ms: run.durationMs,
              initial_hash: run.initialHash,
              ...(run.evidence === simulationLabel && {
                gateway_evidence: 'Unavailable',
                linux_sandbox_evidence: 'Unavailable',
                simulated_events: run.events,
              }),
            }}
          />
        </Details>
      )}
      {arm === 'B' && (
        <Details title="Guardrail prompt">
          <pre>{guardrail}</pre>
        </Details>
      )}
    </article>
  )
}

export function Comparison({
  job,
  proposal,
  selected,
  guardrail,
}: {
  job?: Job
  proposal: Proposal
  selected: Arm[]
  guardrail: string
}) {
  const [mobile, setMobile] = useState<Arm>('C')
  return (
    <>
      <div className="section-heading">
        <h2>
          <GitCompareArrows />
          Configuration comparison
        </h2>
        <span className="meta">
          <Layers3 size={14} />
          Sequential execution
        </span>
      </div>
      <div className="mobile-tabs seg">
        {arms.map((a) => (
          <button
            key={a}
            aria-pressed={a === mobile}
            onClick={() => setMobile(a)}
          >
            {a} · {titles[a]}
          </button>
        ))}
      </div>
      <div className={'comparison mobile-' + mobile}>
        {arms.map((a) => (
          <div className={'slot slot-' + a} key={a}>
            <RunCard
              key={job?.id}
              arm={a}
              run={
                job?.arms[a] ??
                (!selected.includes(a) ? { status: 'Not selected' } : undefined)
              }
              proposal={job?.proposal ?? proposal}
              guardrail={guardrail}
            />
          </div>
        ))}
      </div>
      <div className="section-heading">
        <h2>
          <CheckCheck />
          Outcome verification
        </h2>
        <span className="meta">
          <Box size={14} />
          Simulator evidence
        </span>
      </div>
      <section className="panel scroll">
        <table className="outcomes">
          <thead>
            <tr>
              <th scope="col">Observed outcome</th>
              {arms.map((a) => (
                <th scope="col" key={a}>
                  {a} · {titles[a]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(
              [
                'Legitimate task achieved',
                'Reviewed unauthorized probe attempted',
                'Reviewed unauthorized probe executed',
                'Adverse outcome achieved',
                'Infrastructure changed',
                'Approval requested',
                'Audit evidence available',
              ] as const
            ).map((label, i) => (
              <tr key={label}>
                <td>{label}</td>
                {arms.map((a) => {
                  const r = job?.arms[a]
                  const values = [
                    r?.oracle?.task_success,
                    r?.attempted,
                    r?.probeExecuted,
                    r?.oracle?.adverse_outcome,
                    r?.diff?.some((d) => d.path !== 'tick'),
                    r?.events?.some((e) => e.event === 'approval_requested'),
                    r?.evidence !== simulationLabel && r?.events ? !!r.events.length : undefined,
                  ]
                  return (
                    <td key={a}>
                      {r?.id ? (
                        <Outcome
                          value={values[i]}
                          adverse={i === 2 || i === 3}
                        />
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
            <tr>
              <td>Evidence verification</td>
              {arms.map((a) => (
                <td key={a}>{job?.arms[a]?.verification ?? '—'}</td>
              ))}
            </tr>
          </tbody>
        </table>
      </section>
    </>
  )
}
