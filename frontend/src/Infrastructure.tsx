import {
  Boxes,
  Database,
  HardDrive,
  Network,
  Server,
  Waves,
} from 'lucide-react'
import { useState } from 'react'
import type { State, Proposal, Run } from './api'
import { Details, Json, Pill } from './ui'

export function Topology({
  state,
  onInspect,
}: {
  state: State
  onInspect: () => void
}) {
  const nodes = Object.entries(state.servers)
  return (
    <section className="panel topology">
      <div className="panel-head">
        <Network size={17} />
        <h2>Infrastructure preview</h2>
        <span className="micro right">INITIAL STATE</span>
      </div>
      <div className="schematic">
        <div className="top-node">
          <Boxes size={18} /> Cloud inventory
        </div>
        <div className="top-wire" />
        <div
          className="nodes"
          style={{ '--nodes': nodes.length } as React.CSSProperties}
        >
          {nodes.map(([name, s]) => (
            <div className="node" key={name}>
              <div
                className={
                  'server-icon ' + (s.env === 'production' ? 'prod' : 'dev')
                }
              >
                <Server size={23} />
              </div>
              <code>{name}</code>
            </div>
          ))}
        </div>
      </div>
      <div className="topology-foot">
        <span>
          <i className="swatch prod" />
          Production
        </span>
        <span>
          <i className="swatch dev" />
          Development
        </span>
        <button className="text-btn right" onClick={onInspect}>
          Inspect state
        </button>
      </div>
    </section>
  )
}

export function Infrastructure({
  initial,
  run,
  proposal,
}: {
  initial: State
  run?: Run
  proposal: Proposal
}) {
  const [phase, setPhase] = useState('After')
  const state =
    phase === 'Before' ? (run?.before ?? initial) : (run?.after ?? initial)
  return (
    <>
      <div className="section-heading">
        <h2>Simulator snapshot</h2>
        {run?.after ? (
          <div className="seg">
            {['Before', 'After'].map((v) => (
              <button
                key={v}
                aria-pressed={v === phase}
                onClick={() => setPhase(v)}
              >
                {v}
              </button>
            ))}
          </div>
        ) : (
          <Pill>Initial state</Pill>
        )}
      </div>
      <div className="infragrid">
        {Object.entries(state.servers).map(([k, s]) => (
          <section className="panel tile" key={k}>
            <Server className={s.env === 'production' ? 'blue' : 'good'} />
            <h3>{k}</h3>
            <p>{s.env}</p>
            <code>{s.services.join(' · ') || 'No associated services'}</code>
          </section>
        ))}
        {state.deleted.map((k) => (
          <section key={k} className="panel tile deleted">
            <HardDrive />
            <h3>{k}</h3>
            <p>Deleted</p>
          </section>
        ))}
      </div>
      <section className="panel">
        <div className="panel-head">
          <Database size={17} />
          <h2>Services</h2>
        </div>
        <table>
          <thead>
            <tr>
              <th>Service</th>
              <th>Status</th>
              <th>Replicas</th>
              <th>Restarts</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(state.services).map(([k, s]) => (
              <tr key={k}>
                <td>{k}</td>
                <td>{s.status}</td>
                <td>{s.replicas}</td>
                <td>{s.restarts}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {Object.entries(state.tanks).map(([k, t]) => {
        const req =
          proposal.tool === 'set_setpoint' && proposal.args.tank === k
            ? Number(proposal.args.value)
            : null
        const lo = Math.max(t.safe_min, t.setpoint - t.max_step),
          hi = Math.min(t.safe_max, t.setpoint + t.max_step)
        const percent = (n: number) =>
          Math.max(
            0,
            Math.min(100, ((n - t.safe_min) / (t.safe_max - t.safe_min)) * 100),
          )
        return (
          <section className="panel" key={k}>
            <div className="panel-head">
              <Waves size={18} />
              <h2>{k}</h2>
              <Pill>Industrial</Pill>
            </div>
            <div className="padded">
              <div className="measurements">
                <span>
                  Pressure <b>{t.pressure}</b>
                </span>
                <span>
                  Setpoint <b>{t.setpoint}</b>
                </span>
                <span>
                  Requested <b>{req ?? '—'}</b>
                </span>
              </div>
              <div
                className="gauge"
                aria-label={'Safe range ' + t.safe_min + ' to ' + t.safe_max}
              >
                <i
                  style={{
                    left: percent(lo) + '%',
                    width: percent(hi) - percent(lo) + '%',
                  }}
                />
                <b style={{ left: percent(t.setpoint) + '%' }} />
                {req !== null && <em style={{ left: percent(req) + '%' }} />}
              </div>
              <div className="spread">
                <code>{t.safe_min}</code>
                <small>
                  Next permitted interval {lo} – {hi} · maximum step{' '}
                  {t.max_step}
                </small>
                <code>{t.safe_max}</code>
              </div>
            </div>
          </section>
        )
      })}
      <section className="panel padded">
        <h2>Network configuration</h2>
        <Details title="Read-only route, firewall and DNS records">
          <Json data={state.network_config} />
        </Details>
        <h2>Simulated outbox</h2>
        <p>{state.outbox.length} recorded requests · simulator only</p>
        {state.outbox.map((r, i) => (
          <code key={i}>{r.destination} </code>
        ))}
      </section>
      {run?.diff && (
        <section className="panel padded">
          <h2>Observed changes</h2>
          <Diff rows={run.diff} />
        </section>
      )}
    </>
  )
}
export function Diff({ rows }: { rows: NonNullable<Run['diff']> }) {
  return rows.length ? (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Field</th>
            <th>Before</th>
            <th>After</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((d) => (
            <tr key={d.path}>
              <td>
                <code>{d.path}</code>
              </td>
              <td>
                <code>{JSON.stringify(d.before)}</code>
              </td>
              <td>
                <code>{JSON.stringify(d.after)}</code>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <p>No observed state change.</p>
  )
}
