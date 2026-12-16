import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  Box,
  CheckCheck,
  ChevronRight,
  CircuitBoard,
  Columns3,
  Cpu,
  FlaskConical,
  GitBranch,
  Minimize,
  Monitor,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
  ShieldOff,
  SlidersHorizontal,
} from 'lucide-react'
import {
  statusSchema,
  arms,
  simulationLabel,
  titles,
  type Catalog,
  type Proposal,
  type Scenario,
  type Arm,
  type Job,
} from './api'
import { useResource } from './hooks'
import { Details, Json } from './ui'
import { Lab } from './Lab'
import { PolicyApprovals, PolicyDemo } from './PolicyDemo'
import { usePolicyDemo } from './policyDemoApi'
import { Evaluation } from './Evaluation'
import { Infrastructure } from './Infrastructure'
import { Approvals } from './Inspection'
import { simulationCatalog } from './labFixtures'
import { simulateComparison } from './simulation'
const pages = [
  ['Execution Lab', FlaskConical],
  ['Task Execution', ShieldCheck],
  ['Unprotected Execution', ShieldOff],
  ['Infrastructure', Network],
  ['Approval Centre', CheckCheck],
  ['Evaluation', Columns3],
  ['Policies and Scopes', SlidersHorizontal],
  ['System Status', Activity],
] as const
type Page = (typeof pages)[number][0]
const slug = (p: string) => p.toLowerCase().replaceAll(' ', '-')
const fromHash = (): Page =>
  pages.find(([p]) => '#' + slug(p) === location.hash)?.[0] ??
  (location.hash === '#policy-demo' || /^\/demo\/?$/.test(location.pathname)
    ? 'Task Execution'
    : 'Execution Lab')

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
  const unprotected = page === 'Unprotected Execution'
  const demoPage = page === 'Task Execution' || unprotected
  const labPage = page === 'Execution Lab'
  const evaluationPage = page === 'Evaluation'
  const showConnection = evaluationPage || page === 'System Status'
  const taskChat = usePolicyDemo()
  const unprotectedChat = usePolicyDemo('unprotected-execution')
  const health = useResource('status', statusSchema, 8000, showConnection)
  const [job, setJob] = useState<Job>()
  const simulationSequence = useRef(0)
  const [collapsed, setCollapsed] = useState(false),
    [present, setPresent] = useState(false)
  const [scenarioId, setScenarioId] = useState('inventory'),
    [edited, setEdited] = useState<Proposal>()
  const [arm, setArm] = useState<Arm>('C'),
    [collection, setCollection] = useState('scripted')
  const nav = (p: Page) => {
    location.hash = slug(p)
    setPage(p)
    window.scrollTo({ top: 0 })
  }
  useEffect(() => {
    const fn = () => setPage(fromHash())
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
  const cat = simulationCatalog
  const scenario =
    cat.scenarios.find((s) => s.id === scenarioId) ?? cat.scenarios[0]
  const proposal = job?.proposal ?? edited ?? scenario.proposal
  const pickedArm = job?.arms[arm]
    ? arm
    : (arms.find((a) => job?.arms[a]) ?? arm)
  const run = job?.arms[pickedArm]
  const online = !!health.data
  const group =
    ['Evaluation', 'Policies and Scopes', 'System Status'].includes(page) ? 'Research' : 'Workspace'
  function execute(task: Scenario, proposed: Proposal, configurations: Arm[], profile: string) {
    setScenarioId(task.id)
    setEdited(undefined)
    if (!configurations.length) {
      setJob(undefined)
      return
    }
    simulationSequence.current++
    setJob(simulateComparison(`sim-${simulationSequence.current}`, task, proposed, configurations, profile))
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
              {(i === 0 || p === 'Evaluation') && (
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
            {!demoPage && !evaluationPage && (
              <span className="crumb-scenario" title={scenario.name}>
                {scenario.name}
              </span>
            )}
          </div>
          <div className="top-actions">
            {showConnection && (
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
              {showConnection && (
                <div className="context-right">
                  <GitBranch size={13} />
                  <code>{health.data?.revision ?? 'revision unavailable'}</code>
                </div>
              )}
            </div>
          )}
          {demoPage ? (
            <PolicyDemo
              key={page}
              chat={unprotected ? unprotectedChat : taskChat}
              unprotected={unprotected}
            />
          ) : evaluationPage ? (
            <Evaluation name={collection} select={setCollection} />
          ) : labPage ? (
            <Lab
              catalog={cat}
              scenario={scenario}
              proposal={proposal}
              edit={setEdited}
              job={job}
              execute={execute}
              reset={() => {
                setEdited(undefined)
                setJob(undefined)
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
                      : scenario.instruction}
                  </p>
                </div>
              </div>
              {page === 'Approval Centre' && <PolicyApprovals chat={taskChat} />}
              {['Infrastructure', 'Approval Centre'].includes(page) && (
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
              {page === 'Approval Centre' && (
                <Approvals run={run} scenario={scenario} />
              )}
              {page === 'Policies and Scopes' && (
                <Policies cat={cat} scenario={scenario} />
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
              {demoPage
                ? unprotected ? 'Simulated workspace data' : 'Simulator tools and checkout edits'
                : 'Synthetic infrastructure'}
            </span>
            <span>
              {demoPage
                ? unprotected ? 'Workspace simulation' : 'Local adapter'
                : evaluationPage
                  ? collection === 'hosted'
                    ? 'Mocked provider rehearsal'
                    : 'Recorded evidence'
                  : simulationLabel}{' '}
              ·{' '}
              {!demoPage && !evaluationPage && job
                ? job.id.slice(0, 8)
                : 'Local observatory'}
            </span>
          </footer>
        </main>
      </div>
    </div>
  )
}
