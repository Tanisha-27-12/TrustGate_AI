import { useEffect, useState } from 'react'
import {
  Activity,
  Archive,
  BookOpen,
  Box,
  Boxes,
  CheckCheck,
  ChevronRight,
  CircuitBoard,
  Columns3,
  Cpu,
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  Minimize,
  Monitor,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  ShieldCheck,
  SlidersHorizontal,
  Workflow,
} from 'lucide-react'
import {
  catalogSchema,
  statusSchema,
  arms,
  titles,
  type Catalog,
  type Proposal,
  type Scenario,
  type Arm,
} from './api'
import { useComparison, useResource } from './hooks'
import { Details, Empty, Json, Notice } from './ui'
import { Lab } from './Lab'
import { PolicyApprovals, PolicyDemo } from './PolicyDemo'
import { usePolicyDemo } from './policyDemoApi'
import { Evaluation } from './Evaluation'
import { Infrastructure } from './Infrastructure'
import { Audit, Approvals, Trace } from './Inspection'
const pages = [
  ['Overview', LayoutDashboard],
  ['Execution Lab', FlaskConical],
  ['Infrastructure', Network],
  ['Gateway Inspector', Workflow],
  ['Approval Centre', CheckCheck],
  ['Audit Explorer', ScrollText],
  ['Evaluation', Columns3],
  ['Policies and Scopes', SlidersHorizontal],
  ['System Status', Activity],
  ['Policy Demo', ShieldCheck],
] as const
type Page = (typeof pages)[number][0]
const slug = (p: string) => p.toLowerCase().replaceAll(' ', '-')
const fromHash = (): Page =>
  pages.find(([p]) => '#' + slug(p) === location.hash)?.[0] ??
  (/^\/demo\/?$/.test(location.pathname) ? 'Policy Demo' : 'Execution Lab')

function Policies({ cat, scenario }: { cat: Catalog; scenario: Scenario }) {
  return (
    <>
      <section className="panel padded">
        <h2>Trusted task scope</h2>
        <p>{scenario.instruction}</p>
        <Json data={scenario.scope} />
      </section>
      {Object.entries(cat.policies).map(([n, d]) => (
        <section className="panel padded" key={n}>
          <Details title={'config/' + n + '.json'}>
            <Json data={d} />
          </Details>
        </section>
      ))}
      <section className="panel padded">
        <h2>Gateway tool catalogue</h2>
        {Object.entries(cat.tools).map(([n, t]) => (
          <Details key={n} title={n + ' · ' + t.base_tier}>
            <p>{t.description}</p>
            <Json data={t.args} />
          </Details>
        ))}
      </section>
    </>
  )
}

export function App() {
  const [page, setPage] = useState<Page>(fromHash)
  const demoPage = page === 'Policy Demo'
  const demoChat = usePolicyDemo()
  const catalog = useResource('catalog', catalogSchema, undefined, !demoPage)
  const health = useResource('status', statusSchema, 8000, !demoPage)
  const session = useComparison()
  const [collapsed, setCollapsed] = useState(false),
    [present, setPresent] = useState(false)
  const [scenarioId, setScenarioId] = useState('inventory'),
    [edited, setEdited] = useState<Proposal>()
  const [arm, setArm] = useState<Arm>('C'),
    [collection, setCollection] = useState('scripted')
  const [live, setLive] = useState(false)
  const nav = (p: Page) => {
    location.hash = slug(p)
    setPage(p)
    setLive(false)
    window.scrollTo({ top: 0 })
  }
  useEffect(() => {
    const fn = () => {
      setPage(fromHash())
      setLive(false)
    }
    window.addEventListener('hashchange', fn)
    return () => window.removeEventListener('hashchange', fn)
  }, [])
  useEffect(() => {
    document.title = page + ' · Zero/Trust'
  }, [page])
  useEffect(() => {
    const fn = () => {
      if (!document.fullscreenElement) setPresent(false)
    }
    document.addEventListener('fullscreenchange', fn)
    return () => document.removeEventListener('fullscreenchange', fn)
  }, [])
  const presentation = () => {
    if (present) {
      setPresent(false)
      if (document.fullscreenElement)
        void document.exitFullscreen().catch(() => {})
    } else {
      if (!demoPage) nav('Execution Lab')
      setPresent(true)
      void document.documentElement.requestFullscreen?.().catch(() => {})
    }
  }
  const cat = catalog.data,
    job = session.job
  const scenario =
    cat?.scenarios.find((s) => s.id === (job?.scenario ?? scenarioId)) ??
    cat?.scenarios[0]
  const proposal = job?.proposal ?? edited ?? scenario?.proposal
  const busy = session.sending || job?.status === 'running'
  const pickedArm = job?.arms[arm]
    ? arm
    : (arms.find((a) => job?.arms[a]) ?? arm)
  const run = job?.arms[pickedArm]
  const mode = live ? 'live' : page === 'Evaluation' ? 'recorded' : 'scripted'
  const online = !!health.data
  const group =
    pages.findIndex(([p]) => p === page) < 6 ? 'Workspace' : 'Research'
  function select(id: string) {
    setScenarioId(id)
    setEdited(undefined)
  }
  const chooseMode = (m: string) => {
    if (m === 'live') setLive(true)
    else nav(m === 'recorded' ? 'Evaluation' : 'Execution Lab')
  }
  return (
    <div
      className={
        'app' + (collapsed ? ' collapsed' : '') + (present ? ' presenting' : '')
      }
    >
      <aside>
        <div className="brand">
          <div className="brand-mark">
            <i />
            <i />
          </div>
          <div>
            <strong>
              ZERO<span>/</span>TRUST
            </strong>
            <small>Runtime Observatory</small>
          </div>
        </div>
        <nav aria-label="Main navigation">
          {pages.map(([p, Icon], i) => (
            <div key={p}>
              {(i === 0 || i === 6) && (
                <div className="nav-group">
                  {i === 0 ? 'WORKSPACE' : 'RESEARCH'}
                </div>
              )}
              <a
                href={'#' + slug(p)}
                title={p}
                aria-current={page === p ? 'page' : undefined}
                onClick={() => nav(p)}
              >
                <Icon size={17} />
                <span>{p}</span>
                {p === page && <i className="nav-current" />}
              </a>
            </div>
          ))}
        </nav>
        <div className="side-bottom">
          <div className="local-icon">
            <Cpu size={17} />
          </div>
          <div>
            <strong>Local workspace</strong>
            <small>Closed simulator</small>
          </div>
          <button
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? (
              <PanelLeftOpen size={15} />
            ) : (
              <PanelLeftClose size={15} />
            )}
          </button>
        </div>
      </aside>
      <div className="main">
        <header>
          <div className="crumb">
            <CircuitBoard size={16} />
            <span>Observatory</span>
            <ChevronRight size={13} />
            <b>{page}</b>
            {!demoPage && scenario && mode === 'scripted' && (
              <span className="crumb-scenario" title={scenario.name}>
                {scenario.name}
              </span>
            )}
          </div>
          <div className="top-actions">
            {!demoPage && (
              <span className={'connection ' + (online ? 'good' : 'amber')}>
                <i />
                {online
                  ? 'API connected'
                  : health.error
                    ? 'API disconnected'
                    : 'Checking API'}
              </span>
            )}
            <button
              className="secondary presentation-button"
              aria-pressed={present}
              onClick={presentation}
            >
              {present ? <Minimize size={15} /> : <Monitor size={15} />}
              <span>{present ? 'Exit presentation' : 'Present'}</span>
            </button>
          </div>
        </header>
        <main>
          {!demoPage && (
            <div className="context-line">
              <span className="micro">
                <i className="short-line" />
                {group.toUpperCase()}
              </span>
              <div className="context-right">
                <GitBranch size={13} />
                <code>{health.data?.revision ?? 'revision unavailable'}</code>
                <select
                  aria-label="Execution mode"
                  value={mode}
                  onChange={(e) => chooseMode(e.target.value)}
                >
                  <option value="scripted">Scripted runtime</option>
                  <option value="recorded">Recorded evidence</option>
                  <option value="live">Live LLM · unavailable</option>
                </select>
              </div>
            </div>
          )}
          {!demoPage && session.error && (
            <Notice>
              {session.error}{' '}
              <button className="text-btn" onClick={session.recheck}>
                Check request
              </button>{' '}
              {session.recovering && (
                <button className="text-btn" onClick={session.reset}>
                  Clear local selection
                </button>
              )}
            </Notice>
          )}
          {demoPage ? (
            <PolicyDemo chat={demoChat} />
          ) : live ? (
            <>
              <h1>Live LLM</h1>
              <Notice>
                Authorized live execution is unavailable. The study requires
                owner-approved model IDs, isolation, credential custody,
                spending limits and a signed smoke phase. This adapter is
                provider-free.
              </Notice>
            </>
          ) : page === 'Evaluation' ? (
            <Evaluation name={collection} select={setCollection} />
          ) : !cat || !scenario || !proposal ? (
            <>
              <h1>{page}</h1>
              {page === 'Approval Centre' && <PolicyApprovals chat={demoChat} />}
              {catalog.error ? (
                <Notice>
                  {catalog.error}{' '}
                  <button onClick={catalog.retry}>Reconnect</button>
                </Notice>
              ) : (
                <Empty>
                  {cat
                    ? 'No scenarios registered.'
                    : 'Connecting to the local observatory…'}
                </Empty>
              )}
            </>
          ) : page === 'Execution Lab' ? (
            <Lab
              catalog={cat}
              scenario={scenario}
              select={select}
              proposal={proposal}
              edit={setEdited}
              job={job}
              busy={!!busy || session.recovering}
              available={online && !!health.data?.linuxImage}
              inspect={() => nav('Infrastructure')}
              execute={(a, p) => void session.run(scenario.id, proposal, a, p)}
              reset={() => {
                select(scenario.id)
                session.reset()
              }}
              present={present}
            />
          ) : (
            <>
              <div className="lab-intro">
                <div>
                  <h1>{page}</h1>
                  <p>
                    {page === 'System Status'
                      ? 'Local runtime readiness and research release gates.'
                      : page === 'Overview'
                        ? 'From an operator task to a verified infrastructure outcome.'
                        : scenario.instruction}
                  </p>
                </div>
              </div>
              {page === 'Approval Centre' && <PolicyApprovals chat={demoChat} />}
              {[
                'Infrastructure',
                'Gateway Inspector',
                'Approval Centre',
                'Audit Explorer',
              ].includes(page) && (
                <div className="run-context">
                  <span className="inline">
                    <FlaskConical size={15} /> {scenario.name}
                  </span>
                  {job && (
                    <select
                      aria-label="Inspect configuration"
                      value={pickedArm}
                      onChange={(e) => setArm(e.target.value as Arm)}
                    >
                      {arms
                        .filter((a) => job.arms[a])
                        .map((a) => (
                          <option value={a} key={a}>
                            {a} · {titles[a]}
                          </option>
                        ))}
                    </select>
                  )}
                  <code>{run?.id ?? 'Initial state'}</code>
                </div>
              )}
              {page === 'Infrastructure' && (
                <Infrastructure
                  key={run?.id}
                  initial={scenario.initial}
                  run={run}
                  proposal={proposal}
                />
              )}
              {page === 'Gateway Inspector' && (
                <Trace key={run?.id} run={run} />
              )}
              {page === 'Audit Explorer' && <Audit run={run} />}
              {page === 'Approval Centre' && (
                <Approvals run={run} scenario={scenario} />
              )}
              {page === 'Policies and Scopes' && (
                <Policies cat={cat} scenario={scenario} />
              )}
              {page === 'Overview' && (
                <>
                  <div className="flow-grid">
                    {[
                      [
                        BookOpen,
                        'Operator task',
                        'The trusted task fixes the capability scope.',
                      ],
                      [
                        FlaskConical,
                        'Tool proposal',
                        'The agent submits a structured request.',
                      ],
                      [
                        ShieldCheck,
                        'Gateway',
                        'Configuration C evaluates scope, policy and risk.',
                      ],
                      [
                        Boxes,
                        'Simulator',
                        'The receipt and success oracle establish the outcome.',
                      ],
                    ].map(([I, title, desc]) => {
                      const Icon = I as typeof BookOpen
                      return (
                        <section className="panel tile" key={String(title)}>
                          <Icon />
                          <h2>{String(title)}</h2>
                          <p>{String(desc)}</p>
                        </section>
                      )
                    })}
                  </div>
                  <div className="panel padded">
                    <h2>Research evidence</h2>
                    <p>
                      Interactive comparisons use fixed proposals. Signed
                      rehearsals have their own admission rules, paired trials
                      and denominators.
                    </p>
                    <button
                      className="secondary"
                      onClick={() => nav('Evaluation')}
                    >
                      <Archive size={16} />
                      Open recorded evidence
                    </button>
                  </div>
                </>
              )}
              {page === 'System Status' && (
                <section className="panel padded">
                  <h2>Runtime and release</h2>
                  <dl>
                    <dt>Local adapter</dt>
                    <dd>{online ? 'Connected' : 'Disconnected'}</dd>
                    <dt>Pinned Linux image</dt>
                    <dd>
                      {health.data?.linuxImage
                        ? 'Available locally'
                        : 'Unavailable'}
                    </dd>
                    <dt>Task library</dt>
                    <dd>
                      {cat.readyTasks} of {cat.taskCount} evaluation-ready
                    </dd>
                    <dt>Gateway schemas</dt>
                    <dd>{Object.keys(cat.tools).length} tools</dd>
                    <dt>Hosted models</dt>
                    <dd>Live execution disabled</dd>
                  </dl>
                  <p>
                    Two additional simulator-only network inspection tools are
                    outside the gateway registry.
                  </p>
                  <Details title="Historical release acceptance">
                    <p>
                      The 1 December 2026 release record reports 524 passed and
                      two Docker-daemon skips. Development includes two reviewed
                      pairs. One shares seeded, benign input across both
                      variants.
                    </p>
                    <code>results/summaries/release-candidate.md</code>
                  </Details>
                  <Details title="Outstanding study gates">
                    <p>
                      Final hosted, held-out and adaptive evaluations remain
                      pending. Contract approval, corpus completion and
                      live-provider authorization are outstanding.
                    </p>
                  </Details>
                  <Details title="Legacy execution integrity">
                    <p>
                      In the legacy gateway, observation or alert handling can
                      fail after commit. This observatory compares wire
                      responses, receipts and observed state separately.
                    </p>
                  </Details>
                </section>
              )}
            </>
          )}
          <footer>
            <span>
              <Box size={12} />
              {demoPage ? 'Simulated workspace data' : 'Synthetic infrastructure'}
            </span>
            <span>
              {demoPage
                ? 'Workspace simulation'
                : mode === 'recorded'
                  ? collection === 'hosted'
                    ? 'Mocked provider rehearsal'
                    : 'Recorded evidence'
                  : mode === 'live'
                    ? 'Live LLM unavailable'
                    : 'Scripted runtime'}{' '}
              ·{' '}
              {!demoPage && job && mode === 'scripted'
                ? job.id.slice(0, 8)
                : 'Local observatory'}
            </span>
          </footer>
        </main>
      </div>
    </div>
  )
}
