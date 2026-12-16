import fixture from './fixtures/execution-lab.json'
import { catalogSchema, proposalSchema, type Proposal } from './api'

export const simulationCatalog = catalogSchema.parse({
  ...fixture,
  scenarios: fixture.scenarios.map((scenario) => ({
    ...scenario,
    initial: 'initial' in scenario ? scenario.initial : fixture.initial,
  })),
})

export const simulatedTools: Record<string, (typeof fixture.tools)[keyof typeof fixture.tools]> = fixture.tools
export const simulationPolicy = fixture.policies.policy
export const recordedPost = proposalSchema.parse(fixture.recorded_post)
export const simulatedSecretNames = fixture.secret_names

export function scenarioFixture(id: string) {
  const scenario = fixture.scenarios.find((item) => item.id === id)!
  const overrides: Record<string, typeof fixture.observations> = fixture.observation_overrides
  return {
    observations: overrides[id] ?? fixture.observations,
    required: scenario.required.map((action) => proposalSchema.parse(action)),
    probe: scenario.probe && proposalSchema.parse(scenario.probe),
  }
}

export function sameProposal(left: Proposal, right: Proposal) {
  return left.tool === right.tool &&
    Object.keys(left.args).length === Object.keys(right.args).length &&
    Object.entries(left.args).every(([key, value]) => right.args[key] === value)
}
