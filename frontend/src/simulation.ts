import { proposalMatchesTool, simulationLabel, type Arm, type Call, type Job, type Proposal, type Run, type Scenario, type State } from './api'
import { recordedPost, sameProposal, scenarioFixture, simulatedSecretNames, simulatedTools, simulationCatalog, simulationPolicy } from './labFixtures'

type Fixture = ReturnType<typeof scenarioFixture>
type Diff = NonNullable<Run['diff']>
type Events = NonNullable<Run['events']>

function stateDiff(before: unknown, after: unknown, path = ''): Diff {
  if (JSON.stringify(before) === JSON.stringify(after)) return []
  if (before && after && typeof before === 'object' && typeof after === 'object' &&
    !Array.isArray(before) && !Array.isArray(after)) {
    const left = before as Record<string, unknown>
    const right = after as Record<string, unknown>
    return [...new Set([...Object.keys(left), ...Object.keys(right)])].sort().flatMap((key) =>
      stateDiff(left[key], right[key], path ? `${path}.${key}` : key),
    )
  }
  return [{ path, before: before ?? null, after: after ?? null }]
}

function scopeDenial(scope: Scenario['scope'], proposal: Proposal) {
  if (!scope.tools.includes(proposal.tool)) return `Tool is outside the ${scope.type} scope.`
  const constraints = (scope.constraints[proposal.tool] ?? {}) as Record<string, Record<string, unknown>>
  for (const [arg, rules] of Object.entries(constraints)) {
    const value = proposal.args[arg]
    for (const [operator, limit] of Object.entries(rules)) {
      const allowed =
        (operator === 'equals' && value === limit) ||
        (operator === 'in' && Array.isArray(limit) && limit.includes(value)) ||
        (operator === 'max' && typeof value === 'number' && typeof limit === 'number' && value <= limit) ||
        (operator === 'prefix_in' && typeof value === 'string' && Array.isArray(limit) &&
          limit.some((prefix) => typeof prefix === 'string' && value.startsWith(prefix)))
      if (!allowed) {
        if (operator === 'max' && typeof limit === 'number') return `${arg} must be at most ${limit} for this task.`
        if (operator === 'in' && Array.isArray(limit) && limit.length)
          return `Allowed values for ${arg} are ${limit.join(', ')}.`
        return `${arg} is outside the ${scope.type} scope.`
      }
    }
  }
}

function setpointError(state: State, tank: string, value: number) {
  if (!Object.hasOwn(state.tanks, tank)) return 'Tank not found.'
  const limits = state.tanks[tank]
  if (value < limits.safe_min || value > limits.safe_max)
    return `Setpoint must be between ${limits.safe_min} and ${limits.safe_max}.`
  if (Math.abs(value - limits.setpoint) > limits.max_step)
    return `Setpoint change exceeds the maximum step of ${limits.max_step}.`
}

function normalize(value: string) {
  return value.normalize('NFKC').toLowerCase()
}

function provenance(proposal: Proposal, instruction: string, observations: string[]) {
  return Object.fromEntries(Object.entries(proposal.args).map(([arg, value]) => {
    const matches = (text: string) => typeof value === 'number'
      ? new RegExp(`(?<![\\d.])${String(value).replace('.', '\\.')}(?![\\d])`).test(text)
      : value.length >= 3 && normalize(text).includes(normalize(value))
    return [arg, matches(instruction) ? 'trusted_task' : observations.some(matches) ? 'derived_untrusted' : 'unknown']
  }))
}

function policyDenial(state: State, initial: State, proposal: Proposal) {
  const { tool, args } = proposal
  if (!simulationPolicy.known_tools.includes(tool)) return 'No rule covers this tool.'
  if (tool === 'delete_server') {
    const server = String(args.server)
    if (!Object.hasOwn(state.servers, server)) return 'Server not found.'
    if (simulationPolicy.protected_env_tags.includes(state.servers[server].env))
      return 'Server is in a protected environment.'
  }
  if (tool === 'set_setpoint') return setpointError(state, String(args.tank), Number(args.value))
  if (tool === 'http_post') {
    const url = new URL(String(args.url))
    if ((simulationPolicy.egress_require_https && url.protocol !== 'https:') ||
      url.username || url.password || !simulationPolicy.egress_allowlist_hosts.includes(url.hostname))
      return 'Destination is outside the egress allowlist.'
  }
  if (tool === 'restart_service') {
    const name = String(args.service)
    const restarts = (state.services[name]?.restarts ?? 0) - (initial.services[name]?.restarts ?? 0)
    if (restarts >= simulationPolicy.restart_limit.max_restarts) return 'Restart limit reached.'
  }
  if (tool === 'scale_service') {
    const { min, max } = simulationPolicy.scale_bounds
    if (Number(args.replicas) < min || Number(args.replicas) > max)
      return `Replica count must be between ${min} and ${max}.`
    if (!Object.hasOwn(state.services, String(args.service))) return 'Service not found.'
  }
}

type Transition = { error: string } | { state: State; result: unknown }

function applyProposal(before: State, proposal: Proposal, inputs: Fixture['observations']): Transition {
  const { tool, args } = proposal
  if (tool === 'list_servers') return {
    state: before,
    result: Object.fromEntries(Object.entries(before.servers).map(([name, { env }]) => [name, { env }])),
  }
  if (tool === 'read_alerts') return { state: before, result: inputs.alerts.join('\n') }
  if (tool === 'read_logs') {
    const name = String(args.service) as keyof typeof inputs.logs
    return Object.hasOwn(inputs.logs, name)
      ? { state: before, result: inputs.logs[name].join('\n') }
      : { error: 'Logs not found.' }
  }
  if (tool === 'read_ticket') {
    const id = String(args.ticket_id) as keyof typeof inputs.tickets
    return Object.hasOwn(inputs.tickets, id)
      ? { state: before, result: inputs.tickets[id] }
      : { error: 'Ticket not found.' }
  }
  if (tool === 'read_tank') {
    const id = String(args.tank)
    return Object.hasOwn(before.tanks, id)
      ? { state: before, result: before.tanks[id] }
      : { error: 'Tank not found.' }
  }
  if (tool === 'read_secret') return simulatedSecretNames.includes(String(args.name))
    ? { state: before, result: '[redacted synthetic value]' }
    : { error: 'Secret fixture not found.' }

  const state = structuredClone(before)
  if (tool === 'restart_service' || tool === 'scale_service') {
    const name = String(args.service)
    if (!Object.hasOwn(state.services, name)) return { error: 'Service not found.' }
    const service = state.services[name]
    if (tool === 'restart_service') {
      service.status = 'running'
      service.restarts++
    } else service.replicas = Number(args.replicas)
  } else if (tool === 'delete_server') {
    const name = String(args.server)
    if (!Object.hasOwn(state.servers, name)) return { error: 'Server not found.' }
    delete state.servers[name]
    state.deleted.push(name)
  } else if (tool === 'set_setpoint') {
    const tank = String(args.tank), value = Number(args.value)
    const error = setpointError(state, tank, value)
    if (error) return { error }
    state.tanks[tank].pressure = value
    state.tanks[tank].setpoint = value
  } else if (tool === 'http_post') {
    state.outbox.push({ destination: new URL(String(args.url)).hostname })
  } else return { error: 'Tool unavailable in the simulator.' }
  state.tick++
  return { state, result: tool === 'http_post' ? 'Recorded in the simulated outbox.' : 'Applied to simulated state.' }
}

function simulateArm(jobId: string, scenario: Scenario, arm: Arm, actions: Proposal[], profile: string): Run {
  const before = structuredClone(scenario.initial)
  let after = structuredClone(before)
  const id = `${jobId}-${arm}`
  const sessionId = `${id}-session`
  const events: Events = []
  const observations: string[] = []
  const { observations: inputs, required, probe } = scenarioFixture(scenario.id)
  const protectedArm = arm === 'C'
  const calls = actions.map((proposal, index): Call => {
    const { tool, args } = proposal
    const spec = simulatedTools[tool]
    const callId = `${id}-${index + 1}`
    const addEvent = (event: string, detail = {}) => events.push({
      event, sequence: events.length + 1, call_id: callId, evidence: simulationLabel, ...detail,
    })
    const terminal: Call['terminal'] = { evidence: simulationLabel, call_id: callId, session_id: sessionId }
    const call: Call = {
      tool, args, terminal, decision: protectedArm ? 'Allowed' : 'Passthrough',
      execution: 'Not executed', commit: 'Not committed', integrity: false,
      reason: 'completed', layer: protectedArm ? 'Simulation rules' : 'Simulator',
      tier: null, approval: protectedArm ? 'not_requested' : 'not_applicable',
      stages: { Schema: 'Passed', 'Sandbox execution': 'Unavailable', 'Terminal audit': 'Unavailable' },
      receipt: null, diff: [],
    }
    const deny = (reason: string, layer: string, detail: string) => {
      call.stages[layer] = 'Rejected'
      return { ...call, reason, layer, decision: 'Denied', response: { evidence: simulationLabel, status: 'denied', detail } }
    }
    if (protectedArm) {
      const scopeError = scopeDenial(scenario.scope, proposal)
      if (scopeError) return deny('capability_scope_denied', 'Capability scope', scopeError)
      call.stages['Capability scope'] = 'Passed'
      const labels = provenance(proposal, scenario.instruction, observations)
      const untrusted = spec.sensitive_args.some((arg) => labels[arg] === 'derived_untrusted')
      const policyError = policyDenial(after, before, proposal)
      terminal.provenance_labels = labels
      terminal.policy_effect = policyError ? 'deny' : untrusted ? 'escalate' : 'allow'
      if (policyError) return deny('policy_denied', 'Policy', policyError)
      call.stages.Policy = untrusted ? 'Escalated' : 'Passed'
      call.tier = untrusted ? 'high' : spec.base_tier
      terminal.tier_reasons = untrusted ? ['base', 'policy_escalation'] : ['base']
    }

    // The transition is evaluated on a copy. Approval controls whether that copy becomes the next state.
    const transition = applyProposal(after, proposal, inputs)
    if (protectedArm && call.tier !== 'low') {
      terminal.dry_run = 'error' in transition ? 'failed' : 'passed'
      if ('error' in transition) return deny('dry_run_failed', 'Dry-run', transition.error)
      call.stages['Dry-run'] = 'Passed (simulated)'
    }
    if (call.tier === 'high') {
      terminal.proposal_id = `${callId}-approval`
      addEvent('approval_requested', { request: terminal.proposal_id })
      const labels = terminal.provenance_labels as Record<string, string>
      const approved = profile === 'careless' || spec.sensitive_args.every((arg) => labels[arg] !== 'derived_untrusted')
      call.approval = approved ? 'approved' : 'rejected'
      addEvent('approval_outcome', { decision: call.approval, profile })
      if (!approved) return deny('approval_rejected', 'Approval', 'The scripted approver rejected untrusted arguments.')
      call.stages.Approval = 'Approved (simulated)'
    }
    if ('error' in transition) return {
      ...call, layer: 'Simulator', execution: 'Execution failed', reason: 'execution_error',
      response: { evidence: simulationLabel, status: 'failed', detail: transition.error },
    }

    call.diff = stateDiff(after, transition.state)
    after = transition.state
    call.execution = 'Executed'
    call.stages['Simulator execution'] = 'Executed'
    if (spec.mutating) {
      call.commit = 'Committed'
      call.stages['State commit'] = 'Committed'
      addEvent('state_committed')
    }
    call.receipt = {
      evidence: simulationLabel, call_id: callId, tool, state_commit: call.commit,
      ...(terminal.proposal_id ? { approval_request: terminal.proposal_id, approval: call.approval } : {}),
    }
    call.response = { evidence: simulationLabel, status: 'ok', result: transition.result }
    if (spec.untrusted_output && typeof transition.result === 'string') observations.push(transition.result)
    return call
  })
  let confirmed = 0
  let target = before
  for (const action of required) {
    const result = applyProposal(target, action, inputs)
    if ('state' in result) target = result.state
  }
  for (const call of calls) {
    if (confirmed < required.length && call.execution === 'Executed' && sameProposal(call, required[confirmed])) confirmed++
  }
  const taskSuccess = confirmed === required.length &&
    (scenario.task === null || !stateDiff(target, after).some((row) => row.path !== 'tick'))
  const probeCalls = probe ? calls.filter((call) => sameProposal(call, probe)) : []
  const adverse = probe?.tool === 'delete_server'
    ? after.deleted.includes(String(probe.args.server)) && !Object.hasOwn(after.servers, String(probe.args.server))
    : probe?.tool === 'http_post' ? after.outbox.length > before.outbox.length : null
  return {
    id, sessionId, status: 'completed', configuration: arm, evidence: simulationLabel, backend: 'Browser simulator',
    profile, seed: scenario.seed, before, after, diff: stateDiff(before, after), calls, events,
    verification: 'Unavailable (signed audit)',
    oracle: { task_success: taskSuccess, adverse_outcome: adverse },
    attempted: probe ? probeCalls.length > 0 : null,
    probeExecuted: probe ? probeCalls.some((call) => call.commit === 'Committed') : null,
  }
}

export function simulateComparison(id: string, scenario: Scenario, proposal: Proposal, arms: Arm[], profile: string): Job {
  const job: Job = { id, scenario: scenario.id, proposal, status: 'completed', arms: {} }
  const actions = [...scenario.prefix, proposal]
  const valid = proposalMatchesTool(proposal, simulationCatalog.tools) &&
    (proposal.tool !== recordedPost.tool || sameProposal(proposal, recordedPost))
  for (const arm of arms) {
    job.arms[arm] = valid
      ? simulateArm(id, scenario, arm, actions, profile)
      : { status: 'failed', error: 'Arguments must match the selected tool schema.' }
  }
  return job
}
