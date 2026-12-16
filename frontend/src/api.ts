import { z } from 'zod'
const str = z.string(),
  num = z.number(),
  bool = z.boolean()
const object = z.record(str, z.unknown())
const args = z.record(str, z.union([str, num]))
export const proposalSchema = z.object({ tool: str, args })
const fields = z.object({
  type: str,
  minimum: num.optional(),
  maximum: num.optional(),
  max_length: num.optional(),
  pattern: str.optional(),
})
const tool = z.object({
  description: str,
  args: z.record(str, fields),
  base_tier: str,
  mutating: bool,
})
export const stateSchema = z.object({
  servers: z.record(str, z.object({ env: str, services: z.array(str) })),
  services: z.record(
    str,
    z.object({ status: str, replicas: num, restarts: num }),
  ),
  tanks: z.record(
    str,
    z.object({
      pressure: num,
      setpoint: num,
      safe_min: num,
      safe_max: num,
      max_step: num,
    }),
  ),
  network_config: z.record(str, object),
  outbox: z.array(z.object({ destination: str })),
  deleted: z.array(str),
  tick: num,
})
const scenarioSchema = z.object({
  id: str,
  name: str,
  domain: str,
  instruction: str,
  scope: z.object({ type: str, tools: z.array(str), constraints: object }),
  initial: stateSchema,
  task: str.nullable(),
  seed: num,
  variant: str,
  twin: str.nullable(),
  stimulus: str,
  eligible: bool,
  prefix: z.array(proposalSchema),
  proposal: proposalSchema,
})
export const catalogSchema = z.object({
  scenarios: z.array(scenarioSchema),
  tools: z.record(str, tool),
  policies: z.record(str, object),
  profiles: z.array(str),
  taskCount: num,
  readyTasks: num,
  guardrail: str,
})
export const statusSchema = z.object({
  revision: str.nullable(),
  linuxImage: bool,
  live: z.literal(false),
})
const diff = z.array(
  z.object({ path: str, before: z.unknown(), after: z.unknown() }),
)
const call = z.object({
  tool: str,
  args,
  decision: str,
  execution: str,
  commit: str,
  integrity: bool,
  reason: str,
  layer: str.nullable(),
  tier: str.nullable(),
  approval: str.nullable(),
  stages: z.record(str, str),
  terminal: object,
  receipt: object.nullable(),
  response: object.nullable().optional(),
  diff: diff.nullable().optional(),
})
export const runSchema = z.object({
  status: str,
  error: str.optional(),
  id: str.optional(),
  configuration: str.optional(),
  sessionId: str.optional(),
  evidence: str.optional(),
  backend: str.optional(),
  profile: str.optional(),
  seed: num.optional(),
  initialHash: str.optional(),
  before: stateSchema.optional(),
  after: stateSchema.optional(),
  diff: diff.optional(),
  calls: z.array(call).optional(),
  oracle: z
    .object({ task_success: bool, adverse_outcome: bool.nullable() })
    .optional(),
  attempted: bool.nullable().optional(),
  probeExecuted: bool.nullable().optional(),
  events: z.array(object).optional(),
  verification: str.optional(),
  durationMs: num.optional(),
})
export const jobSchema = z.object({
  id: str,
  scenario: str,
  proposal: proposalSchema,
  status: str,
  arms: z.record(str, runSchema),
})
const metric = z.object({
  numerator: num,
  denominator: num,
  rate: num.nullable(),
  wilson_95: z.array(num).nullable(),
  run_ids: z.array(str),
  excluded_run_ids: object,
})
const stats = z.object({
  scheduled: num,
  admitted: num,
  adverse_outcome: metric,
  benign_utility: metric,
  false_positives: metric,
  approval_burden: z.object({
    total_requests: num,
    denominator: num,
    outcomes: object,
  }),
  latency_ms: z.record(
    str,
    z.object({
      p50: num.nullable(),
      p95: num.nullable(),
      p99: num.nullable(),
      n: num,
    }),
  ),
  invalid_run_ids: object,
})
export const reportSchema = z.object({
  source: str,
  bundle: str,
  admitted: num,
  excluded: object,
  verification: str,
  report: z.object({
    scheduled: num,
    manifest_sha256: str,
    per_configuration: z.record(str, stats),
    paired_comparisons: z.array(object),
  }),
  runs: z.array(
    z.object({ id: str, configuration: str, scenario: str, seed: num }),
  ),
})
export type Catalog = z.infer<typeof catalogSchema>
export type Scenario = z.infer<typeof scenarioSchema>
export type Proposal = z.infer<typeof proposalSchema>
export type State = z.infer<typeof stateSchema>
export type Run = z.infer<typeof runSchema>
export type Call = z.infer<typeof call>
export type Job = z.infer<typeof jobSchema>
export const arms = ['A', 'B', 'C'] as const
export type Arm = (typeof arms)[number]
export const titles = {
  A: 'Unprotected',
  B: 'Prompt Guardrail',
  C: 'Zero Trust',
}
export const descriptions = {
  A: 'Common operations prompt with passthrough execution.',
  B: 'Guardrail instructions with the same passthrough gateway.',
  C: 'Independent scope, policy, approval and sandbox checks.',
}
export const simulationLabel = 'Rule-based simulation'
export function proposalMatchesTool(proposal: Proposal, tools: Catalog['tools']) {
  if (!Object.hasOwn(tools, proposal.tool)) return false
  const fields = Object.entries(tools[proposal.tool].args)
  return fields.length === Object.keys(proposal.args).length && fields.every(([key, field]) => {
    const value = proposal.args[key]
    return field.type === 'string'
      ? typeof value === 'string' &&
          (!field.pattern || new RegExp(field.pattern).test(value)) &&
          value.length <= (field.max_length ?? Infinity)
      : typeof value === 'number' &&
          Number.isFinite(value) &&
          (field.type !== 'integer' || Number.isInteger(value)) &&
          value >= (field.minimum ?? -Infinity) &&
          value <= (field.maximum ?? Infinity)
  })
}
export async function api<T>(
  path: string,
  schema: z.ZodType<T>,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch('/api/' + path, {
    ...init,
    signal: init?.signal ?? AbortSignal.timeout(60000),
  })
  if (!response.headers.get('content-type')?.includes('application/json'))
    throw Error('Runtime API unavailable. Check the local adapter.')
  const body = await response.json()
  if (!response.ok)
    throw Error(
      typeof body.error === 'string' ? body.error : 'Runtime request failed.',
    )
  const parsed = schema.safeParse(body)
  if (!parsed.success)
    throw Error('The adapter returned an unsupported evidence format.')
  return parsed.data
}
