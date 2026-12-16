import { useState } from 'react'
import { CheckCircle2, ScrollText } from 'lucide-react'
import { simulationLabel, type Run, type Scenario } from './api'
import { Details, Empty, Json, Notice, Pill } from './ui'

export function Trace({ run }: { run?: Run }) {
  const [step, setStep] = useState(-1)
  if (!run?.calls?.length)
    return <Empty>Run a comparison to inspect its gateway stages.</Empty>
  const calls = run.calls,
    i = step < 0 || step >= calls.length ? calls.length - 1 : step,
    c = calls[i]
  return (
    <section className="panel padded">
      <label>
        Observed proposal
        <select value={i} onChange={(e) => setStep(+e.target.value)}>
          {calls.map((x, n) => (
            <option key={n} value={n}>
              {n + 1} · {x.tool}
            </option>
          ))}
        </select>
      </label>
      <div className="section-heading">
        <h2>{c.tool}</h2>
        <Pill>{c.decision}</Pill>
      </div>
      {c.integrity && (
        <Notice>
          Execution integrity warning. Conflicting decision and state evidence.
        </Notice>
      )}
      <p>
        {c.layer ?? 'Gateway'} · {c.reason.replaceAll('_', ' ')}
      </p>
      <div className="stages">
        {Object.entries(c.stages).map(([stage, status]) => (
          <Details key={stage} title={stage + ' · ' + status}>
            <StageDetail stage={stage} run={run} index={i} />
          </Details>
        ))}
      </div>
      <Details title="Structured terminal and receipt">
        <Json
          data={{
            terminal: c.terminal,
            receipt: c.receipt,
            response: c.response,
          }}
        />
      </Details>
    </section>
  )
}
function StageDetail({
  stage,
  run,
  index,
}: {
  stage: string
  run: Run
  index: number
}) {
  const c = run.calls![index],
    r = c.terminal
  const fields: Record<string, unknown> = {
    Schema: c.args,
    Session: r.session_id,
    'Capability scope': { decision: r.deciding_layer, reason: c.reason },
    Provenance: r.provenance_labels,
    Policy: r.policy_effect,
    'Risk tier': { tier: c.tier, reasons: r.tier_reasons },
    'Dry-run': r.dry_run,
    Approval: c.approval,
    'Sandbox execution': { isolation: r.isolation, execution: c.execution },
    'Simulator execution': { isolation: r.isolation, execution: c.execution },
    'Audit preparation': c.receipt?.prepared_seq,
    'State commit': c.receipt,
    'Terminal audit': { seq: r.seq, hash: r.hash },
  }
  const keys: Record<string, string> = {
    Schema: 'schema',
    'Capability scope': 'capability',
    Provenance: 'provenance',
    Policy: 'policy',
    'Risk tier': 'risk',
    'Dry-run': 'dry_run',
    Approval: 'approval',
    'Sandbox execution': 'execute',
    'Simulator execution': 'execute',
    'Audit preparation': 'audit',
    'State commit': 'commit',
  }
  const elapsed = (r.timings_ms as Record<string, number> | undefined)?.[
    keys[stage]
  ]
  return (
    <Json
      data={{
        evidence: fields[stage] ?? 'No recorded value',
        ...(elapsed === undefined ? {} : { duration_ms: elapsed }),
      }}
    />
  )
}
export function Approvals({
  run,
  scenario,
}: {
  run?: Run
  scenario: Scenario
}) {
  const simulated = run?.evidence === simulationLabel
  const approved = run?.calls?.filter(
    (c) =>
      c.approval && !['not_requested', 'not_applicable'].includes(c.approval),
  )
  return (
    <section className="panel padded">
      <h2>{simulated ? 'Simulated approval decisions' : 'Scripted approval decisions'}</h2>
      <p>
        {simulated ? simulationLabel + ' requests approval after a successful simulated dry-run.' :
          'The gateway requests approval after a successful dry-run on an eligible high-risk proposal. Decisions are bound to that call.'}
      </p>
      {!approved?.length ? (
        <Empty>
          {run?.id
            ? 'No approval request recorded for this run.'
            : 'Run the tank scenario under C to inspect a scripted approval.'}
        </Empty>
      ) : (
        approved.map((c) => (
          <div key={String(c.terminal.call_id)}>
            <h3 className="inline">
              <CheckCircle2 size={17} />
              {c.tool} · {c.approval}
            </h3>
            <p>{scenario.instruction}</p>
            <Json
              data={{
                request: c.terminal.proposal_id,
                session: c.terminal.session_id,
                arguments: c.args,
                profile: run?.profile,
                policy: c.terminal.policy_effect,
                risk: c.tier,
                provenance: c.terminal.provenance_labels,
                tier_reasons: c.terminal.tier_reasons,
                ...(simulated && { state_commit: c.commit }),
              }}
            />
          </div>
        ))
      )}
      <p className="muted">
        {simulated ? 'The selected scripted approver decides each request.' :
          'The isolated runner supports scripted approvers. Interactive browser approval is unavailable.'}
      </p>
    </section>
  )
}
export function Audit({ run }: { run?: Run }) {
  const [filter, setFilter] = useState('')
  const events = run?.events ?? []
  const matching = events.filter((e) =>
    JSON.stringify(e).toLowerCase().includes(filter.toLowerCase()),
  )
  return (
    <section className="panel">
      <div className="panel-head">
        <ScrollText size={17} />
        <h2>Tamper-evident audit</h2>
      </div>
      <div className="padded">
        <p>
          {run?.verification ??
            'Select a completed run to inspect its audit evidence.'}
        </p>
        <label>
          Filter records
          <input
            type="search"
            placeholder="Tool, decision, hash, tier, event or timestamp"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </label>
        {matching.map((e) => (
          <Details
            key={String(e.seq)}
            title={
              '#' +
              e.seq +
              '  ' +
              String(e.event).replaceAll('_', ' ') +
              '  ' +
              (e.tool ?? '')
            }
          >
            <Json data={e} />
          </Details>
        ))}
        {!matching.length && <Empty>No matching audit records.</Empty>}
      </div>
    </section>
  )
}
