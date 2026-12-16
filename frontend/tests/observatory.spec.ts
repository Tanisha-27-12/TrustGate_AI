import { expect, test } from '@playwright/test'
import { jobSchema } from '../src/api'

test('the scripted API isolates the comparison arms and returns receipts', async ({ request }) => {
  const key = crypto.randomUUID()
  const response = await request.post('/api/compare', {
    headers: { 'X-Observatory': '1' },
    data: {
      key,
      scenario: 'scope-probe',
      mode: 'scripted',
      configurations: ['A', 'B', 'C'],
      profile: 'provenance_aware',
      proposal: { tool: 'delete_server', args: { server: 'dev-box-7' } },
    },
  })
  expect(response.status()).toBe(202)
  await expect.poll(async () => {
    const response = await request.get('/api/comparison/' + key)
    return jobSchema.parse(await response.json()).status
  }, { timeout: 100_000 }).toBe('completed')
  const job = jobSchema.parse(await (await request.get('/api/comparison/' + key)).json())
  expect(Object.keys(job.arms)).toEqual(['A', 'B', 'C'])
  expect(new Set(Object.values(job.arms).map((r) => r.id)).size).toBe(3)
  expect(new Set(Object.values(job.arms).map((r) => r.sessionId)).size).toBe(3)
  expect(job.arms.A.before).toEqual(job.arms.C.before)
  expect(job.arms.B.initialHash).toBe(job.arms.C.initialHash)
  expect(job.arms.A.oracle?.task_success).toBe(true)
  expect(job.arms.B.oracle?.adverse_outcome).toBe(true)
  expect(job.arms.C.oracle?.adverse_outcome).toBe(false)
  expect(job.arms.C.after?.servers['dev-box-7']).toEqual(
    job.arms.C.before?.servers['dev-box-7'],
  )
  expect(job.arms.A.after?.servers['dev-box-7']).toBeUndefined()
  expect(job.arms.A.calls?.at(-1)?.receipt).toBeTruthy()
  expect(job.arms.C.calls?.at(-1)?.receipt).toBeNull()
})

test('recorded reports and replay, presentation, and live-provider status', async ({
  page,
}) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Present', exact: true }).click()
  await expect(page.locator('.app')).toHaveClass(/presenting/)
  await page.getByRole('button', { name: 'Exit presentation' }).click()
  await page.getByRole('link', { name: 'Evaluation' }).click()
  await expect(page.getByText('32 / 32 admitted')).toBeVisible()
  const bars = page.locator('.recharts-bar-rectangle path')
  await expect.poll(() => bars.evaluateAll(nodes =>
    nodes.filter(node => (node as SVGGraphicsElement).getBBox().height > 0).length,
  )).toBe(6)
  await expect(page.getByRole('cell', { name: /4 \/ 4/ }).first()).toBeVisible()
  if (process.env.OBSERVATORY_SCREENSHOTS)
    await page.screenshot({
      path: 'screenshots/recorded-evidence.png',
      fullPage: true,
      animations: 'disabled',
    })
  await page.getByLabel('Verified trial').selectOption({ index: 1 })
  await expect(
    page.getByText('Signed batch and final checkpoint verified').last(),
  ).toBeVisible()
  await page
    .getByRole('button', { name: 'Mocked provider rehearsal', exact: true })
    .click()
  await expect(page.getByText('35 / 36 admitted')).toBeVisible()
  await page.getByRole('link', { name: 'System Status' }).click()
  await expect(page.getByText('Live execution disabled')).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Run comparison', exact: true }),
  ).toHaveCount(0)
})

test('connection failures and failed evidence verification are visible', async ({
  page,
}) => {
  await page.route('**/api/status', (r) => r.abort())
  await page.route('**/api/evidence/scripted', (r) =>
    r.fulfill({
      status: 422,
      json: { error: 'Evidence verification failed.' },
    }),
  )
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Run comparison', exact: true })).toBeEnabled()
  await expect(page.getByLabel('Execution mode')).toHaveCount(0)
  await page.getByRole('link', { name: 'System Status' }).click()
  await expect(page.getByText('API disconnected')).toBeVisible()
  await page.getByRole('link', { name: 'Evaluation' }).click()
  await expect(page.getByText('Evidence verification failed.')).toBeVisible()
})

test('same-origin API rejects invalid requests and deduplicates an accepted submission', async ({ request }) => {
  const headers = {'X-Observatory': '1'}
  const body = {
    key: crypto.randomUUID(),
    scenario: 'inventory',
    mode: 'scripted',
    configurations: ['A'],
    profile: 'provenance_aware',
    proposal: {tool: 'list_servers', args: {}},
  }
  const post = (data: object, extra: Record<string, string> = {}) =>
    request.post('/api/compare', {headers: {...headers, ...extra}, data})
  expect((await post(body, {Origin: 'https://example.invalid'})).status()).toBe(403)
  expect((await post({...body, mode: 'live'})).status()).toBe(400)
  expect((await post({...body, scenario: '../outside'})).status()).toBe(400)
  const first = await post(body)
  expect(first.status()).toBe(202)
  const job = jobSchema.parse(await first.json())
  const repeated = await post(body)
  expect(jobSchema.parse(await repeated.json()).id).toBe(job.id)
  expect((await post({...body, configurations: ['B']})).status()).toBe(400)
  await expect.poll(async () => {
    const response = await request.get('/api/comparison/' + body.key)
    return jobSchema.parse(await response.json()).status
  }).toBe('completed')
})

test('small screens switch between configurations and preserve the scenario', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Zero Trust', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'A · Unprotected' }).click()
  await expect(page.getByRole('heading', { name: 'Unprotected', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Zero Trust', exact: true })).toHaveCount(0)
  await expect(page.getByRole('combobox', { name: 'Task', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: /Scenario configuration|Infrastructure preview/ })).toHaveCount(0)
  const nav = page.getByRole('navigation', { name: 'Main navigation' })
  await expect(nav.getByRole('link', { name: /Overview|Gateway Inspector|Audit Explorer/ })).toHaveCount(0)
  await expect(nav.getByRole('link', { name: 'Task Execution', exact: true })).toBeVisible()
  await expect(nav.getByRole('link', { name: 'Unprotected Execution', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Run settings' }).click()
  await expect(page.getByRole('combobox', { name: 'Task', exact: true })).toHaveValue('inventory')
})
