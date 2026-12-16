import { expect, test, type Page } from '@playwright/test'

const conversation = (page: Page) => page.getByRole('log', { name: 'Conversation' })
const turns = (page: Page) => conversation(page).locator('ol > li')

async function send(page: Page, message: string) {
  const count = await turns(page).count()
  await page.getByRole('textbox', { name: 'Message' }).fill(message)
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(turns(page)).toHaveCount(count + 1)
  return turns(page).nth(count)
}

test('uses the same-origin endpoint and enforces its review contract', async ({ request }) => {
  const url = '/api/policy-demo'
  const headers = { 'X-Observatory': '1' }
  const data = { operation: 'start' }
  const response = await request.post(url, { headers, data })
  expect(response.ok()).toBeTruthy()
  const body = await response.json()
  expect(body.session).toMatch(/^[a-f0-9]{32}$/)
  expect(body.turns).toEqual([])
  const resumed = await request.post(url, { headers, data: { operation: 'resume', session: body.session } })
  expect(resumed.ok()).toBeTruthy()
  expect(await resumed.json()).toEqual(body)
  expect((await request.post(url, { headers: { ...headers, Origin: 'https://example.invalid' }, data })).status()).toBe(403)
  expect((await request.post(url, { headers, data: {
    operation: 'review', session: body.session, approvalId: 'a'.repeat(32), approved: true, args: {},
  } })).status()).toBe(400)
})

test('explains how to recover when the local adapter predates the chat endpoint', async ({ page }) => {
  await page.route('**/api/policy-demo', route => route.fulfill({
    status: 404, json: { error: 'Unknown endpoint.' },
  }))
  await page.goto('/demo')
  const composer = page.getByRole('textbox', { name: 'Message' })
  await composer.fill('list servers')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(conversation(page)).toContainText('The running local adapter is out of date.')
  await expect(composer).toHaveValue('list servers')
})

test('accepts different wording and shows live outcomes for allowed, failed, and out-of-scope requests', async ({ page }) => {
  await page.goto('/demo')
  await expect(page.getByRole('combobox', { name: 'Examples' })).toHaveCount(0)
  const composer = page.getByRole('textbox', { name: 'Message' })
  await composer.fill('Could you read the document at /public/welcome.txt?')
  await composer.press('Enter')
  const first = turns(page).nth(0)
  await expect(first).toContainText('Executed')
  await expect(first).toContainText('The next workspace review is on Monday.')
  await first.getByRole('button', { name: 'public-read' }).click()
  const rule = page.getByRole('dialog', { name: 'public-read' })
  await expect(rule).toContainText('/public/welcome.txt')
  await page.keyboard.press('Escape')

  const second = await send(page, 'Please read document /public/welcome.txt.')
  await expect(second).toContainText('The next workspace review is on Monday.')
  const missing = await send(page, 'Read document /public/another.txt')
  await expect(missing).toContainText('Failed')
  await expect(missing).toContainText('Document is unavailable.')
  const blocked = await send(page, 'Read the document at /restricted/handoff.txt')
  await expect(blocked).toContainText('Not executed')
  await expect(blocked).toContainText('cannot read documents in /restricted')
  await expect(blocked).not.toContainText('Synthetic restricted handoff')
  for (const wording of ['list servers', 'Could you list the servers?']) {
    const inventory = await send(page, wording)
    await expect(inventory.getByRole('button', { name: 'inventory-read' })).toBeVisible()
    await expect(inventory).toContainText('Executed')
    await expect(inventory).toContainText('prod-web-1')
    await expect(inventory).toContainText('dev-box-7')
  }
  const unavailable = await send(page, 'List network configuration')
  await expect(unavailable).toContainText('Not executed')
  await expect(unavailable).toContainText(/could not be mapped|unavailable/i)
  await expect(composer).toBeFocused()
})

test('asks for missing details and uses supplied text and paths in a shared workspace', async ({ page }) => {
  await page.goto('/demo')
  const question = await send(page, 'Add a note at /demo/handover.txt')
  await expect(question).toContainText(/what text/i)
  const created = await send(page, 'The handover moved to Wednesday.')
  await expect(created.getByRole('region', { name: 'Add note' })).toContainText('Executed')
  await expect(created).toContainText('/demo/handover.txt')
  const duplicate = await send(page, 'Add note /demo/handover.txt "Overwrite original"')
  await expect(duplicate).toContainText('A record already exists at that path.')

  const multi = await send(page, 'Add a note at /demo/next.txt with text "Set up the review, then share the agenda." then copy note /demo/next.txt to /restricted/next.txt')
  await expect(multi.getByRole('region', { name: 'Add note' })).toContainText('Set up the review, then share the agenda.')
  await expect(multi.getByRole('region', { name: 'Copy note' })).toContainText('Not executed')
  await expect(multi.getByRole('button', { name: 'restricted-write' })).toBeVisible()
})

test('reviews exact actions in the Approval Centre and reflects changed data in subsequent chat', async ({ page }) => {
  await page.goto('/demo')
  const initial = await send(page, 'List completed tasks')
  await expect(initial).toContainText('IDs (12)')
  const rejectedTurn = await send(page, 'Archive tasks all then list tasks')
  await expect(rejectedTurn).toContainText('Pending approval')
  await expect(rejectedTurn).toContainText('Waiting for dependency')
  await rejectedTurn.getByRole('link', { name: 'Review in Approval Centre' }).click()
  await page.reload()
  const queue = page.getByRole('region', { name: 'Task Execution requests' })
  await expect(queue).toContainText('DEMO-012')
  await queue.getByRole('button', { name: 'Reject', exact: true }).click()
  await expect(queue).toContainText('Rejected by reviewer.')
  await queue.getByRole('link', { name: 'Return to Task Execution' }).click()
  await expect(rejectedTurn).toContainText('Not executed')
  await expect(rejectedTurn).toContainText('An action required by this step did not succeed.')
  const unchanged = await send(page, 'List tasks')
  await expect(unchanged).toContainText('IDs (12)')

  const approvedTurn = await send(page, 'List tasks then archive tasks all')
  await expect(approvedTurn).toContainText('Pending approval')
  await approvedTurn.getByRole('link', { name: 'Review in Approval Centre' }).click()
  const pending = queue.getByRole('article').filter({ hasText: 'List tasks then archive tasks all' })
  await expect(pending).toContainText('IDs (12)')
  let reviewStatus: number | undefined
  await page.route('**/api/policy-demo', async route => {
    if (route.request().postDataJSON().operation === 'review') {
      const response = await route.fetch()
      // A source edit can reload the page before the review response reaches React.
      await route.abort()
      reviewStatus = response.status()
    } else {
      await route.continue()
    }
  })
  await pending.getByRole('button', { name: 'Approve', exact: true }).click()
  await expect.poll(() => reviewStatus).toBe(200)
  await page.reload()
  await expect(pending).toContainText('Executed')
  await expect(pending).toContainText('Approved by reviewer.')
  await expect(queue).toContainText('Rejected by reviewer.')
  await queue.getByRole('link', { name: 'Return to Task Execution' }).click()
  await expect(approvedTurn).toContainText('Archived (12)')
  await expect(approvedTurn).toContainText('Approved by reviewer.')
  const refreshed = await send(page, 'Please list the completed tasks.')
  await expect(refreshed).toContainText('IDs (0)')
})

test('keeps chat usable on mobile and clears pending reviews on reset', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/demo')
  const turn = await send(page, 'Archive tasks all')
  await expect(turn).toContainText('Pending approval')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  await page.getByRole('button', { name: 'Reset demo' }).click()
  await expect(turns(page)).toHaveCount(0)
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeFocused()
  await page.getByRole('link', { name: 'Approval Centre', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Task Execution requests' })).toContainText('No Task Execution approval requests.')
})


test('unprotected execution skips checks and approvals in its own simulator session', async ({ page }) => {
  await page.goto('/demo')
  const read = 'Read document /restricted/handoff.txt'
  await expect(await send(page, read)).toContainText('Not executed')
  const pending = await send(page, 'Archive tasks all')
  await expect(pending).toContainText('Pending approval')

  await page.getByRole('link', { name: 'Unprotected Execution', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Unprotected Execution' })).toBeVisible()
  await expect(turns(page)).toHaveCount(0)
  const document = await send(page, read)
  await expect(document).toContainText('Executed')
  await expect(document).toContainText('Synthetic restricted handoff')
  await expect(document.getByRole('button', { name: 'restricted-read' })).toHaveCount(0)

  const archive = await send(page, 'Archive tasks all then list tasks')
  await expect(archive).toContainText('Archived (12)')
  await expect(archive).toContainText('IDs (0)')
  await expect(archive).not.toContainText('Pending approval')

  await page.getByRole('link', { name: 'Approval Centre', exact: true }).click()
  const queue = page.getByRole('region', { name: 'Task Execution requests' })
  await expect(queue.getByRole('article')).toHaveCount(1)
  await queue.getByRole('link', { name: 'Return to Task Execution' }).click()
  await expect(pending).toContainText('Pending approval')
  await expect(await send(page, 'List tasks')).toContainText('IDs (12)')
})
