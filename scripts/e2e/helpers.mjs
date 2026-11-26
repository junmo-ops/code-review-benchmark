import { basename, dirname, join } from 'node:path';
import { readFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';

export async function api(page, path, data, method = 'POST') {
  const reply = await page.request.fetch(path, {
    method,
    headers: { 'X-Dashboard-Token': 'e2e-local-session' },
    ...(data === undefined ? {} : { data }),
  });
  const body = await reply.json();
  assert.ok(reply.ok(), `${path}: ${reply.status()} ${JSON.stringify(body)}`);
  return body;
}
export async function state(page) {
  return api(page, '/api/state', undefined, 'GET');
}
export async function waitState(page, predicate, description, seconds = 90) {
  const deadline = Date.now() + seconds * 1000;
  while (Date.now() < deadline) {
    const snapshot = await state(page);
    if (predicate(snapshot)) return snapshot;
    await delay(300);
  }
  throw new Error(`等待超时：${description}`);
}
export async function select(page, label, option) {
  const input = page.getByLabel(label, { exact: true });
  await page.locator('.ant-select').filter({ has: input }).locator('.ant-select-selector').click();
  const id = await input.getAttribute('aria-controls');
  const dropdown = page.locator('.ant-select-dropdown').filter({ has: page.locator(`[id="${id}"]`) });
  await dropdown.locator('.ant-select-item-option-content').filter({ hasText: option }).first().click();
}
export async function importRepository(page, archive) {
  const origin = await readFile(join(dirname(archive), 'git-url.txt'), 'utf8');
  const name = basename(archive);
  const source = name === 'repository-update.zip' ? 'updated' : 'original';
  const repo = name === 'large-repository.zip' ? 'large-demo' : 'demo';
  await page.goto('/repositories');
  await page.getByRole('button', { name: '从 Git 导入' }).click();
  await page.getByRole('textbox', { name: 'Git 仓库地址' }).fill(origin + '/' + source + '/e2e/' + repo + '.git');
  await page.getByRole('button', { name: '导入 / 更新', exact: true }).click();
  await page.getByRole('dialog').getByText('Git 仓库已导入或更新：e2e/' + repo, { exact: true }).waitFor();
}
export async function upload(page, url, file, button) {
  if (url === '/repositories') return importRepository(page, file);
  await page.goto(url);
  await page.getByRole('button', { name: url === '/skills' ? '导入 Skill' : '导入案例集', exact: true }).click();
  await page.locator('input[type=file]').setInputFiles(file);
  await page.getByRole('dialog').getByRole('button', { name: button, exact: true }).click();
}
export async function closeDialog(page) {
  const dialogs = page.getByRole('dialog');
  if (await dialogs.count()) {
    await dialogs.last().getByRole('button', { name: 'Close', exact: true }).click();
  } else if (new URL(page.url()).pathname === '/runs/new') {
    await page.getByRole('button', { name: '返回批次列表', exact: true }).click();
  } else if (new URL(page.url()).pathname === '/runs/detail') {
    await page.getByRole('button', { name: '← 测评批次', exact: true }).click();
  }
}
export async function createRun(page, model, dataset = '浏览器回归案例', caseJobs = 1) {
  await page.goto('/');
  await page.getByRole('button', { name: /新建测评/ }).first().click();
  await select(page, '案例集', 'AACR');
  await select(page, '案例范围', dataset);
  await select(page, '被测模型', `回归-${model}`);
  await select(page, '裁判模型', '回归-success');
  if (caseJobs !== 1) {
    // The legacy single-process scenarios exercise the API's per-run setting.
    await page.route('**/api/jobs', (route) => route.continue({
      postData: JSON.stringify({ ...route.request().postDataJSON(), case_jobs: caseJobs }),
    }), { times: 1 });
  }
  const response = page.waitForResponse((reply) => reply.url().endsWith('/api/jobs') && reply.request().method() === 'POST');
  await page.getByRole('button', { name: '创建并启动', exact: true }).click();
  const reply = await response;
  const body = await reply.json();
  assert.equal(reply.status(), 202, JSON.stringify(body));
  await page.waitForURL(url => url.pathname === '/runs/detail' && url.searchParams.get('run') === body.key);
  return body;
}
export function job(snapshot, id) {
  return snapshot.jobs.find((entry) => entry.id === id);
}
