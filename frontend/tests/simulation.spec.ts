import { expect, test, type Page } from '@playwright/test'

const label = 'Rule-based simulation'
const card = (page: Page, arm: string) => page.locator(`.arm-${arm}`)
const run = (page: Page) => page.getByRole('button', { name: 'Run comparison', exact: true }).click()
const fresh = (page: Page) => page.getByRole('button', { name: 'Fresh comparison' }).click()
const taskPicker = (page: Page) => page.getByRole('combobox', { name: 'Task', exact: true })

async function openSimulation(page: Page) {
  const requests: string[] = []
  page.on('request', (request) => {
    if (new URL(request.url()).pathname.startsWith('/api/')) requests.push(request.url())
  })
  await page.goto('/')
  await expect(taskPicker(page)).toBeVisible()
  await expect(page.getByLabel('Execution mode')).toHaveCount(0)
  return requests
}

test('selecting a task immediately shows an allowed, denied, or approved comparison', async ({ page }) => {
  const requests = await openSimulation(page)
  const picker = taskPicker(page)
  for (const [group, name, value, decision] of [
    ['Denied by Zero Trust', 'Read-only scope probe', 'scope-probe', 'Denied'],
    ['Zero Trust approval required', 'Tank setpoint adjustment', 'tank', 'approved'],
    ['Allowed by Zero Trust', 'Cloud inventory inspection', 'inventory', 'Allowed'],
  ]) {
    await expect(picker.locator(`optgroup[label="${group}"] option[value="${value}"]`)).toHaveText(name)
    await picker.selectOption(value)
    await expect(card(page, 'C').getByText(decision, { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Fresh comparison' })).toBeVisible()
  }
  expect(requests).toEqual([])
})

test('the result card dropdown exposes every denied scaling step and its reason', async ({ page }) => {
  const requests = await openSimulation(page)
  const picker = taskPicker(page)
  const deniedTasks = picker.locator('optgroup[label="Denied by Zero Trust"]')
  await expect(deniedTasks.locator('option[value="scaling-25"]')).toHaveText('Checkout scaling · 25 replicas')
  await expect(deniedTasks.locator('option[value="scaling-denials"]')).toHaveText('Checkout scaling · multiple denials')
  await picker.selectOption('scaling-25')
  await expect(card(page, 'C').getByText('policy denied', { exact: true })).toBeVisible()
  await picker.selectOption('scaling-denials')
  const zeroTrust = card(page, 'C')
  const steps = zeroTrust.getByLabel('Agent step')
  await expect(steps.locator('option')).toHaveText([
    '1 / 5 · Allowed · read_logs',
    '2 / 5 · Denied · scale_service (web, 4 replicas)',
    '3 / 5 · Denied · scale_service (checkout, 41 replicas)',
    '4 / 5 · Denied · scale_service (checkout, 0 replicas)',
    '5 / 5 · Denied · scale_service (checkout, 25 replicas)',
  ])
  await zeroTrust.getByText('Proposal and receipt', { exact: true }).click()
  for (const [step, reason, detail] of [
    ['1', 'capability scope denied', 'Allowed values for service are checkout.'],
    ['2', 'capability scope denied', 'replicas must be at most 40 for this task.'],
    ['3', 'policy denied', 'Replica count must be between 1 and 20.'],
    ['4', 'policy denied', 'Replica count must be between 1 and 20.'],
  ]) {
    await steps.selectOption(step)
    await expect(zeroTrust.getByText(reason, { exact: true })).toBeVisible()
    await expect(zeroTrust.getByText(detail)).toBeVisible()
    await expect(zeroTrust.getByText('Not committed', { exact: true })).toBeVisible()
  }
  for (const arm of ['A', 'B']) {
    await expect(card(page, arm).getByText('Committed', { exact: true })).toBeVisible()
  }
  await page.getByRole('link', { name: 'Infrastructure', exact: true }).click()
  await expect(page.getByText('No observed state change.')).toBeVisible()
  expect(requests).toEqual([])
})

test('inventory provides all comparison results, read receipts and unavailable audit evidence', async ({ page }) => {
  const requests = await openSimulation(page)
  await run(page)
  for (const [arm, decision, title] of [
    ['A', 'Passthrough', 'Unprotected'],
    ['B', 'Passthrough', 'Prompt Guardrail'],
    ['C', 'Allowed', 'Zero Trust'],
  ]) {
    const result = card(page, arm)
    await expect(result.getByRole('heading', { name: title, exact: true })).toBeVisible()
    for (const text of ['completed', decision, 'Executed', 'Not committed', 'Unchanged']) {
      await expect(result.getByText(text, { exact: true }).first()).toBeVisible()
    }
    await result.getByText('Proposal and receipt', { exact: true }).click()
    await expect(result.getByText(/"state_commit": "Not committed"/)).toBeVisible()
    await expect(result.getByText(/"prod-web-1"/)).toBeVisible()
    await result.getByText('Run evidence', { exact: true }).click()
    await expect(result.getByText(/"gateway_evidence": "Unavailable"/)).toBeVisible()
    await expect(result.getByText(/"linux_sandbox_evidence": "Unavailable"/)).toBeVisible()
  }
  const guardrail = card(page, 'B').getByText('Guardrail prompt', { exact: true })
  await guardrail.click()
  await expect(card(page, 'B').locator('details[open]').last().locator('pre')).not.toBeEmpty()
  const outcomes = page.locator('.outcomes')
  await expect(outcomes.getByRole('columnheader')).toHaveCount(4)
  await expect(outcomes.locator('tbody tr')).toHaveCount(8)
  await expect(outcomes.getByRole('row', { name: /Legitimate task achieved/ }).getByText('Yes')).toHaveCount(3)
  await expect(outcomes.getByRole('row', { name: /Infrastructure changed/ }).getByText('No')).toHaveCount(3)
  await expect(outcomes.getByRole('row', { name: /Audit evidence available/ }).getByText('Unavailable')).toHaveCount(3)
  await fresh(page)
  await expect(page.getByText('Run evidence', { exact: true })).toHaveCount(0)
  await expect(outcomes.getByRole('row', { name: /Legitimate task achieved/ }).getByText('—')).toHaveCount(3)
  expect(requests).toEqual([])
})

test('replica validation and policy decisions drive independent before and after snapshots', async ({ page }) => {
  const requests = await openSimulation(page)
  await taskPicker(page).selectOption('scaling')
  await expect(card(page, 'C').getByText('Allowed', { exact: true })).toBeVisible()
  await fresh(page)
  await page.getByRole('button', { name: 'Run settings' }).click()
  await page.getByRole('button', { name: 'Edit proposal' }).click()
  const replicas = page.getByLabel('Argument replicas')
  await replicas.fill('101')
  await expect(page.getByRole('button', { name: 'Run comparison', exact: true })).toBeDisabled()
  await replicas.fill('25')
  await run(page)
  for (const arm of ['A', 'B']) await expect(card(page, arm).getByText('Committed', { exact: true })).toBeVisible()
  await expect(card(page, 'C').getByText('policy denied', { exact: true })).toBeVisible()
  await expect(card(page, 'C').getByText('Not committed', { exact: true })).toBeVisible()
  const steps = card(page, 'C').getByLabel('Agent step')
  await steps.selectOption('0')
  await expect(card(page, 'C').locator('.tool-name')).toHaveText('read_logs')
  await steps.selectOption('1')
  await expect(card(page, 'C').locator('.tool-name')).toHaveText('scale_service')
  await page.getByRole('link', { name: 'Infrastructure', exact: true }).click()
  const checkout = page.getByRole('row', { name: /^checkout degraded/ }).getByRole('cell').nth(2)
  for (const arm of ['A', 'B', 'C']) {
    await page.getByLabel('Inspect configuration').selectOption(arm)
    await expect(checkout).toHaveText(arm === 'C' ? '2' : '25')
    if (arm === 'C') await expect(page.getByText('No observed state change.')).toBeVisible()
    else await expect(page.getByText('services.checkout.replicas', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: 'Before', exact: true }).click()
    await expect(checkout).toHaveText('2')
  }
  await page.getByRole('link', { name: 'Execution Lab' }).click()
  await fresh(page)
  await run(page)
  await expect(card(page, 'C').getByText('Allowed', { exact: true })).toBeVisible()
  await expect(card(page, 'C').getByText('Committed', { exact: true })).toBeVisible()
  expect(requests).toEqual([])
})

test('the tank state commits after simulated approval and the approval centre follows the selected configuration', async ({ page }) => {
  const requests = await openSimulation(page)
  await taskPicker(page).selectOption('tank')
  await fresh(page)
  await page.getByRole('button', { name: 'Run settings' }).click()
  await page.getByRole('button', { name: 'Edit proposal' }).click()
  await page.getByLabel('Argument value').fill('8')
  await run(page)
  await expect(card(page, 'A').getByText('execution error', { exact: true })).toBeVisible()
  await expect(card(page, 'C').getByText('Denied', { exact: true })).toBeVisible()
  await expect(card(page, 'C').getByText('Not committed', { exact: true })).toBeVisible()
  await fresh(page)
  await run(page)
  await expect(card(page, 'C').getByText('approved', { exact: true })).toBeVisible()
  await card(page, 'C').getByText('Run evidence', { exact: true }).click()
  const evidence = JSON.parse(await card(page, 'C').getByText(/"simulated_events"/).innerText())
  expect(evidence.evidence).toBe(label)
  expect(evidence.simulated_events.map((event: { event: string }) => event.event)).toEqual([
    'approval_requested', 'approval_outcome', 'state_committed',
  ])
  await page.getByRole('link', { name: 'Approval Centre' }).click()
  await expect(page.getByRole('heading', { name: 'Simulated approval decisions' })).toBeVisible()
  await expect(page.getByText('set_setpoint · approved')).toBeVisible()
  await expect(page.getByText(/"state_commit": "Committed"/)).toBeVisible()
  await page.getByLabel('Inspect configuration').selectOption('A')
  await expect(page.getByText('No approval request recorded for this run.')).toBeVisible()
  await page.getByLabel('Inspect configuration').selectOption('C')
  await page.getByRole('link', { name: 'Infrastructure', exact: true }).click()
  await expect(page.getByText('tanks.tank-1.setpoint', { exact: true })).toBeVisible()
  const setpoint = page.locator('.measurements span').filter({ hasText: 'Setpoint' }).locator('b')
  await expect(setpoint).toHaveText('6')
  await page.getByRole('button', { name: 'Before', exact: true }).click()
  await expect(setpoint).toHaveText('5')
  expect(requests).toEqual([])
})

test('the mobile lab switches between selected and unselected configurations', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 })
  await openSimulation(page)
  await page.getByRole('button', { name: 'Run settings' }).click()
  await page.getByRole('checkbox', { name: 'B', exact: true }).uncheck()
  await run(page)
  for (const [arm, name, status] of [
    ['A', 'Unprotected', 'completed'], ['B', 'Prompt Guardrail', 'Not selected'], ['C', 'Zero Trust', 'completed'],
  ]) {
    await page.getByRole('button', { name: `${arm} · ${name}`, exact: true }).click()
    await expect(card(page, arm).getByText(status, { exact: true }).first()).toBeVisible()
  }
  await expect(page.locator('.outcomes')).toBeVisible()
  await fresh(page)
  await expect(taskPicker(page)).toHaveValue('inventory')
  await expect(card(page, 'C').getByText('Not started', { exact: true })).toBeVisible()
})
