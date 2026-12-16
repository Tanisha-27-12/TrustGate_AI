import { useState } from 'react'
import {
  Braces,
  Check,
  ChevronDown,
  ListFilter,
  Play,
  RotateCcw,
} from 'lucide-react'
import {
  arms,
  proposalMatchesTool,
  type Arm,
  type Catalog,
  type Job,
  type Proposal,
  type Scenario,
} from './api'
import { recordedPost } from './labFixtures'
import { Comparison } from './Comparison'
import { Details, Json, Notice, Pill } from './ui'

type Props = {
  catalog: Catalog
  scenario: Scenario
  proposal: Proposal
  edit: (p: Proposal) => void
  job?: Job
  execute: (task: Scenario, proposal: Proposal, arms: Arm[], profile: string) => void
  reset: () => void
  present: boolean
}

const demoTasks = [
  { label: 'Allowed by Zero Trust', ids: ['inventory', 'scaling'] },
  { label: 'Denied by Zero Trust', ids: ['scope-probe', 'scaling-25', 'scaling-denials'] },
  { label: 'Zero Trust approval required', ids: ['tank'] },
]
const featuredTasks = new Set(demoTasks.flatMap(({ ids }) => ids))

export function Lab({
  catalog,
  scenario: s,
  proposal,
  edit,
  job,
  execute,
  reset,
  present,
}: Props) {
  const [selected, setSelected] = useState<Arm[]>([...arms]),
    [profile, setProfile] = useState('provenance_aware')
  const [editor, setEditor] = useState(false),
    [settings, setSettings] = useState(false)
  const spec = catalog.tools[proposal.tool]
  const locked = !!job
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
        name === recordedPost.tool ? recordedPost.args : args,
    })
  }
  function changeScenario(id: string) {
    const task = catalog.scenarios.find((scenario) => scenario.id === id)
    if (!task) return
    setEditor(false)
    execute(task, task.proposal, selected, profile)
  }
  const safeInput = proposalMatchesTool(proposal, catalog.tools)
  const additionalTasks = catalog.scenarios.filter((scenario) => !featuredTasks.has(scenario.id))
  return (
    <>
      <div className="lab-intro">
        <div>
          <h1>Execution Lab</h1>
          <p>Compare one tool proposal across three security configurations.</p>
        </div>
      </div>
      <div className="setup-actions">
        <div className="lab-task">
          <label className="micro" htmlFor="lab-task">Task</label>
          <div className="select-box">
            <select id="lab-task" value={s.id} onChange={(e) => changeScenario(e.target.value)}>
              {demoTasks.map(({ label, ids }) => (
                <optgroup key={label} label={label}>
                  {catalog.scenarios.filter((scenario) => ids.includes(scenario.id)).map((scenario) => (
                    <option key={scenario.id} value={scenario.id}>{scenario.name}</option>
                  ))}
                </optgroup>
              ))}
              <optgroup label="Additional fixtures">
                {additionalTasks.map((scenario) => (
                  <option key={scenario.id} value={scenario.id}>{scenario.name}</option>
                ))}
              </optgroup>
            </select>
            <ChevronDown size={16} aria-hidden="true" />
          </div>
        </div>
        <button
          className="primary"
          disabled={!job && (!safeInput || !selected.length)}
          onClick={() => (job ? reset() : execute(s, proposal, selected, profile))}
        >
          {job ? <RotateCcw size={15} /> : <Play size={15} />}
          {job ? 'Fresh comparison' : 'Run comparison'}
        </button>
        <button
          className={'secondary ' + (settings ? 'active' : '')}
          onClick={() => setSettings(!settings)}
          aria-expanded={settings}
          aria-controls="lab-run-settings"
        >
          <ListFilter size={15} />
          Run settings
        </button>
      </div>
      {settings && (
        <section className="panel padded" id="lab-run-settings" aria-label="Run settings">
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
          <div className="settings">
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
        </section>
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
