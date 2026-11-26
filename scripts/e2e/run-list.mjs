import assert from 'node:assert/strict';
import { cp, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { state } from './helpers.mjs';

export async function runPagination({ page, fixtures }) {
  const snapshot = await state(page);
  const source = snapshot.runs.find((run) => run.metrics?.f1 === 1);
  assert.ok(source, '分页验收需要已完成的离线测评');
  const root = join(fixtures, '..');
  const labelsPath = join(root, 'ui-state/display-names.json');
  const labels = JSON.parse(await readFile(labelsPath, 'utf8').catch(() => '{}'));
  for (let index = 0; index < 12; index++) {
    const key = `pagination-${String(index).padStart(2, '0')}`;
    await cp(join(root, 'runs', source.key), join(root, 'runs', key), { recursive: true });
    labels[key] = `分页验证-${String(index).padStart(2, '0')}`;
  }
  await writeFile(labelsPath, JSON.stringify(labels));
  await page.goto('/runs');
  await page.getByPlaceholder('测评名称、编号或模型').fill('分页验证');
  await page.getByRole('button', { name: /^查\s*询$/ }).click();
  await page.getByText('共 12 条 · 已选 0 个批次', { exact: true }).waitFor();
  assert.equal(await page.locator('.ant-table-tbody > tr[data-row-key]').count(), 10);
  await page.locator('.ant-pagination-next button').click();
  await page.getByRole('button', { name: '分页验证-00', exact: true }).waitFor();
  assert.equal(await page.locator('.ant-table-tbody > tr[data-row-key]').count(), 2);
  await page.getByRole('button', { name: '分页验证-00', exact: true }).click();
  await page.waitForURL((url) => url.searchParams.get('run') === 'pagination-00');
}

export async function listPollingRecovery({ page }) {
  await page.goto('/runs');
  await page.getByRole('columnheader', { name: '测评名称 / 编号' }).waitFor();
  await page.locator('.ant-table-tbody > tr[data-row-key]').first().waitFor();
  const before = await page.locator('.ant-table-tbody > tr[data-row-key]').count();
  let failed = false;
  await page.route('**/api/workbench/runs', (route) => {
    if (failed) return route.continue();
    failed = true;
    return route.fulfill({ status: 503, json: { error: '列表故障注入' } });
  });
  try {
    await page.getByText('列表故障注入', { exact: true }).waitFor({ timeout: 40000 });
    assert.equal(await page.locator('.ant-table-tbody > tr[data-row-key]').count(), before);
    await page.getByText('列表故障注入', { exact: true }).waitFor({ state: 'hidden', timeout: 40000 });
  } finally {
    await page.unroute('**/api/workbench/runs');
  }
}
