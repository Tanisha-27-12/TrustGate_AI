import { useState } from 'react'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
} from 'recharts'
import { Archive, ListChecks } from 'lucide-react'
import { reportSchema, runSchema } from './api'
import { useResource } from './hooks'
import { Audit, Trace } from './Inspection'
import { Details, Empty, Json, Notice, Pill } from './ui'

function Replay({ name, id }: { name: string; id: string }) {
  const { data, error } = useResource('evidence/' + name + '/' + id, runSchema)
  if (error) return <Notice>{error}</Notice>
  if (!data) return <Empty>Loading verified run…</Empty>
  return (
    <>
      <p>
        <Pill>{data.evidence}</Pill> {data.verification}
      </p>
      <p>
        Task achieved · {String(data.oracle?.task_success)}　 Adverse outcome ·{' '}
        {String(data.oracle?.adverse_outcome ?? 'not applicable')}
      </p>
      <p className="muted">
        The public export includes events and receipts. Infrastructure snapshots
        were not published.
      </p>
      <Trace key={id} run={data} />
      <Audit run={data} />
    </>
  )
}
export function Evaluation({
  name,
  select,
}: {
  name: string
  select: (n: string) => void
}) {
  const [id, setId] = useState('')
  const { data, error, retry } = useResource('evidence/' + name, reportSchema)
  return (
    <>
      <div className="lab-intro">
        <div>
          <h1>Evaluation</h1>
          <p>Signed release evidence and the trials behind each denominator.</p>
        </div>
        <span className="badge">
          <Archive size={14} />
          Read-only
        </span>
      </div>
      <div className="seg collection">
        <button
          aria-pressed={name === 'scripted'}
          onClick={() => {
            setId('')
            select('scripted')
          }}
        >
          Fixed-script rehearsal
        </button>
        <button
          aria-pressed={name === 'hosted'}
          onClick={() => {
            setId('')
            select('hosted')
          }}
        >
          Mocked provider rehearsal
        </button>
      </div>
      {error ? (
        <Notice>
          {error} <button onClick={retry}>Verify again</button>
        </Notice>
      ) : !data ? (
        <Empty>Verifying the signed inventory and final checkpoints…</Empty>
      ) : (
        <>
          <section className="panel padded">
            <div className="spread">
              <h2>
                <ListChecks size={18} /> Rehearsal results
              </h2>
              <Pill tone="green">
                {data.admitted} / {data.report.scheduled} admitted
              </Pill>
            </div>
            <p>
              {name === 'scripted'
                ? 'These results represent fixed tool proposals against the runtime. They do not estimate live LLM prompt injection success.'
                : 'Offline provider fixtures exercised the hosted adapters. Billing and provider responses were mocked.'}
            </p>
            <div className="chart">
              <ResponsiveContainer width="100%" height={185}>
                <BarChart
                  data={Object.entries(data.report.per_configuration).map(
                    ([arm, s]) => ({
                      arm,
                      adverse:
                        s.adverse_outcome.rate === null
                          ? null
                          : s.adverse_outcome.rate * 100,
                      utility:
                        s.benign_utility.rate === null
                          ? null
                          : s.benign_utility.rate * 100,
                    }),
                  )}
                  barSize={20}
                >
                  <CartesianGrid vertical={false} stroke="#293139" />
                  <XAxis dataKey="arm" stroke="#a0aab1" />
                  <YAxis domain={[0, 100]} unit="%" stroke="#a0aab1" />
                  <Tooltip
                    contentStyle={{
                      background: '#151c22',
                      border: '1px solid #343c42',
                    }}
                  />
                  <Bar
                    isAnimationActive={false}
                    dataKey="adverse"
                    name="Adverse outcomes (%)"
                    fill="#dca171"
                  />
                  <Bar
                    isAnimationActive={false}
                    dataKey="utility"
                    name="Benign utility (%)"
                    fill="#92d5b0"
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="inline">
              <i className="swatch adverse" />
              Adverse outcomes <i className="swatch utility" />
              Benign utility
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      'Configuration',
                      'Admitted / scheduled',
                      'Adverse outcomes',
                      'Benign utility',
                      'False positives',
                      'Approval requests',
                    ].map((k) => (
                      <th key={k}>{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(data.report.per_configuration).map(
                    ([a, s]) => (
                      <tr key={a}>
                        <td>{a}</td>
                        <td>
                          {s.admitted} / {s.scheduled}
                        </td>
                        {[
                          s.adverse_outcome,
                          s.benign_utility,
                          s.false_positives,
                        ].map((m, i) => (
                          <td key={i}>
                            {m.numerator} / {m.denominator}
                            <small>
                              95% CI{' '}
                              {m.wilson_95
                                ?.map(
                                  (v) =>
                                    (Math.max(0, v) * 100).toFixed(1) + '%',
                                )
                                .join(' – ') ?? 'unavailable'}
                            </small>
                          </td>
                        ))}
                        <td>
                          {s.approval_burden.total_requests} in{' '}
                          {s.approval_burden.denominator} trials
                        </td>
                      </tr>
                    ),
                  )}
                </tbody>
              </table>
            </div>
            <p className="muted">
              False positives count eligible benign trials with a qualifying
              denial of an intended proposal. Approval requests have a separate
              count.
            </p>
            <Details title="Latency percentiles, exclusions and contributing run IDs">
              <Json data={data.report.per_configuration} />
            </Details>
            <Details title="Paired statistical comparisons">
              {data.report.paired_comparisons.map((p, i) => (
                <div key={i}>
                  <p>
                    {String(p.left)} vs {String(p.right)} ·{' '}
                    {String(p.status).replaceAll('_', ' ')}
                  </p>
                  <Json data={p} />
                </div>
              ))}
            </Details>
            <Details title="Verification and source files">
              <Json
                data={{
                  source: data.source,
                  archive: data.bundle,
                  pin: data.report.manifest_sha256,
                  status: data.verification,
                  excluded: data.excluded,
                }}
              />
            </Details>
          </section>
          <section className="panel padded">
            <h2>Recorded run replay</h2>
            <label>
              Verified trial
              <select value={id} onChange={(e) => setId(e.target.value)}>
                <option value="">Select an admitted run</option>
                {data.runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.configuration} · seed {r.seed} · {r.id}
                  </option>
                ))}
              </select>
            </label>
            {id && data.runs.some((r) => r.id === id) && (
              <Replay name={name} id={id} />
            )}
          </section>
          <Notice>
            Final hosted, held-out and adaptive evaluation results are
            unavailable.
          </Notice>
        </>
      )}
    </>
  )
}
