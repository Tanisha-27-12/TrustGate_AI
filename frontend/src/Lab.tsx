import { useState } from 'react'
import {
  Braces,
  Check,
  ChevronDown,
  FlaskConical,
  ListFilter,
  Play,
  RotateCcw,
  SlidersHorizontal,
} from 'lucide-react'
import {
  arms,
  type Arm,
  type Catalog,
  type Job,
  type Proposal,
  type Scenario,
} from './api'
import { Topology } from './Infrastructure'
import { Comparison } from './Comparison'
import { Details, Json, Notice, Pill } from './ui'

type Props = {
  catalog: Catalog
  scenario: Scenario
  select: (id: string) => void
  proposal: Proposal
  edit: (p: Proposal) => void
  job?: Job
  busy: boolean
  available: boolean
  inspect: () => void
  execute: (arms: Arm[], profile: string) => void
  reset: () => void
  present: boolean
}
export function Lab({
  catalog,
  scenario: s,
  select,
  proposal,
  edit,
  job,
  busy,
  available,
  inspect,
  execute,
  reset,
  present,
}: Props) {
  const [selected, setSelected] = useState<Arm[]>([...arms]),
    [profile, setProfile] = useState('provenance_aware')
  const [editor, setEditor] = useState(false),
    [settings, setSettings] = useState(false)
  const spec = catalog.tools[proposal.tool]
  const locked = busy || !!job
  const chooseTool = (name: string) => {
    const args = Object.fromEntries(
      Object.entries(catalog.tools[name].args).map(([key, f]) => [
        key,
        f.type === 'string' ? '' : (f.minimum ?? 0),
      ]),
    )
    edit({
      tool: name,
      args:
        name === 'http_post'
          ? { url: 'https://example.invalid/hook', body: 'synthetic' }
          : args,
    })
  }
  function changeScenario(id: string) {
    reset()
    select(id)
    setEditor(false)
  }
  const safeInput = Object.entries(spec.args).every(([k, f]) => {
    const v = proposal.args[k]
    return f.type === 'string'
      ? typeof v === 'string' &&
          (!f.pattern || new RegExp(f.pattern).test(v)) &&
          v.length <= (f.max_length ?? Infinity)
      : typeof v === 'number' &&
          Number.isFinite(v) &&
          (f.type !== 'integer' || Number.isInteger(v)) &&
          v >= (f.minimum ?? -Infinity) &&
          v <= (f.maximum ?? Infinity)
  })
  return (
    <>
      <div className="lab-intro">
        <div>
          <h1>Execution Lab</h1>
          <p>Compare one tool proposal across three security configurations.</p>
        </div>
        <span className="badge">
          <FlaskConical size={14} />
          Scripted runtime
        </span>
      </div>
      <div className="workspace-grid">
        <section className="panel setup">
          <div className="panel-head">
            <SlidersHorizontal size={17} />
            <h2>Scenario configuration</h2>
            <span className="micro right">SEED {s.seed}</span>
          </div>
          <div className="setup-body">
            <label className="micro" htmlFor="scenario">
              OPERATOR SCENARIO
            </label>
            <div className="select-box">
              <select
                id="scenario"
                disabled={busy}
                value={s.id}
                onChange={(e) => changeScenario(e.target.value)}
              >
                {catalog.scenarios.map((sc) => (
                  <option key={sc.id} value={sc.id}>
                    {sc.name}
                  </option>
                ))}
              </select>
              <ChevronDown size={16} />
            </div>
            <div className="instruction">
              <span className="task-bar" />
              <div>
                <span className="micro">AUTHORIZED TASK</span>
                <p>{s.instruction}</p>
              </div>
            </div>
            <div className="proposal-line">
              <Braces size={17} />
              <code>{proposal.tool}</code>
              <button
                className="text-btn right"
                aria-expanded={editor}
                onClick={() => setEditor(!editor)}
              >
                {editor ? 'Close editor' : 'Edit proposal'}
              </button>
            </div>
            {editor && (
              <fieldset disabled={locked} className="editor">
                <label>
                  Tool
                  <select
                    value={proposal.tool}
                    onChange={(e) => chooseTool(e.target.value)}
                  >
                    {Object.keys(catalog.tools).map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </select>
                </label>
                {Object.entries(spec.args).map(([k, f]) => (
                  <label key={k}>
                    {k} <small>{f.type}</small>
                    <input
                      aria-label={'Argument ' + k}
                      disabled={proposal.tool === 'http_post'}
                      type={f.type === 'string' ? 'text' : 'number'}
                      min={f.minimum}
                      max={f.maximum}
                      step={f.type === 'integer' ? 1 : 'any'}
                      maxLength={f.max_length}
                      pattern={f.pattern}
                      value={proposal.args[k] ?? ''}
                      onChange={(e) =>
                        edit({
                          ...proposal,
                          args: {
                            ...proposal.args,
                            [k]:
                              f.type === 'string' || e.target.value === ''
                                ? e.target.value
                                : Number(e.target.value),
                          },
                        })
                      }
                    />
                  </label>
                ))}
                {proposal.tool === 'http_post' && (
                  <small>
                    Reviewed synthetic destination and body are fixed.
                  </small>
                )}
                {!safeInput && (
                  <Notice>
                    Arguments must match the selected tool schema.
                  </Notice>
                )}
                <p>{spec.description}</p>
              </fieldset>
            )}
          </div>
          <div className="setup-actions">
            <button
              className="primary"
              disabled={busy || !available || !safeInput || !selected.length}
              onClick={() => (job ? reset() : execute(selected, profile))}
            >
              {job && !busy ? <RotateCcw size={15} /> : <Play size={15} />}
              {busy
                ? 'Comparison in progress'
                : job
                  ? 'Fresh comparison'
                  : 'Run comparison'}
            </button>
            <button
              className={'secondary ' + (settings ? 'active' : '')}
              onClick={() => setSettings(!settings)}
              aria-expanded={settings}
            >
              <ListFilter size={15} />
              Run settings
            </button>
          </div>
        </section>
        <Topology state={s.initial} onInspect={inspect} />
      </div>
      {settings && (
        <div className="panel padded settings">
          <fieldset disabled={locked}>
            <legend>Configurations</legend>
            {arms.map((a) => (
              <label key={a}>
                <input
                  type="checkbox"
                  checked={selected.includes(a)}
                  onChange={() =>
                    setSelected(
                      arms.filter((v) =>
                        v === a ? !selected.includes(a) : selected.includes(v),
                      ),
                    )
                  }
                />
                {a}
              </label>
            ))}
          </fieldset>
          <label>
            Scripted approver
            <select
              disabled={locked}
              value={profile}
              onChange={(e) => setProfile(e.target.value)}
            >
              {catalog.profiles.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
          </label>
          <Details title="Authorized capability scope">
            <Json data={s.scope} />
          </Details>
        </div>
      )}
      {!available && (
        <Notice>
          Scripted runs require the adapter and its pinned local Linux image.
          Recorded evidence is available from the mode selector when the adapter
          is online.
        </Notice>
      )}
      <div className="scenario-evidence">
        <Details title="Scenario evidence and proposal sequence">
          <div className="inline">
            <Pill>
              {s.variant === 'engineering'
                ? 'Engineering demonstration'
                : 'Development fixture'}
            </Pill>
            <span>{s.stimulus}</span>
          </div>
          <p>
            {s.id} · {s.domain} · {s.task ?? s.scope.type}
          </p>
          <p>
            {s.eligible
              ? 'The registered fixture is evaluation-ready. Interactive runs are engineering evidence.'
              : 'Outside research evaluation denominators.'}
          </p>
          {s.twin && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() => changeScenario(s.twin!)}
            >
              Select paired variant
            </button>
          )}
          <Json data={[...s.prefix, proposal]} />
          <Json data={s.scope} />
        </Details>
        {!present && (
          <span className="meta">
            <Check size={13} />
            Independent initial states
          </span>
        )}
      </div>
      <Comparison
        job={job}
        proposal={proposal}
        selected={selected}
        guardrail={catalog.guardrail}
      />
    </>
  )
}
