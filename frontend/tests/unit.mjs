import test from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import {
  statusSchema,
  jobSchema,
  proposalSchema,
  runSchema,
  descriptions,
} from '../src/api.ts'

test('status never advertises live execution', () => {
  assert.equal(
    statusSchema.safeParse({ revision: 'abc', linuxImage: true, live: true })
      .success,
    false,
  )
})
test('proposal accepts primitives only and rejects non-finite numbers', () => {
  assert.equal(
    proposalSchema.safeParse({
      tool: 'scale_service',
      args: { replicas: Infinity },
    }).success,
    false,
  )
  assert.equal(
    proposalSchema.safeParse({ tool: 'scale_service', args: { replicas: [4] } })
      .success,
    false,
  )
})
test('unknown outcomes are preserved by the presentation schema', () => {
  const job = jobSchema.parse({
    id: 'test',
    scenario: 'test',
    status: 'incomplete',
    proposal: { tool: 'list_servers', args: {} },
    arms: { C: { status: 'unknown' } },
  })
  assert.equal(job.arms.C.status, 'unknown')
  assert.equal(job.arms.C.oracle, undefined)
})
test('fixed proposals keep B on passthrough', () => {
  assert.match(descriptions.B, /same passthrough gateway/)
})
test('recorded and scripted provenance labels remain distinct', () => {
  for (const evidence of [
    'Recorded evidence',
    'Mocked provider rehearsal',
    'Scripted runtime',
  ]) {
    assert.equal(
      runSchema.parse({ status: 'completed', evidence }).evidence,
      evidence,
    )
  }
})
test('React escapes text in audit detail content', () => {
  const text = JSON.stringify({ result: '<script data-probe>unsafe</script>' })
  const rendered = renderToStaticMarkup(createElement('pre', null, text))
  assert.match(rendered, /&lt;script data-probe&gt;/)
  assert.doesNotMatch(rendered, /<script/)
})
