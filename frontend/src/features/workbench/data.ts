import type { Metrics, Run } from '../../types';
import { useRemote } from '../../hooks/useRemote';

export type Batch = Pick<
  Run,
  | 'key'
  | 'name'
  | 'display_name'
  | 'suite'
  | 'reviewer'
  | 'model'
  | 'judge_model'
  | 'evaluator'
  | 'created'
  | 'metrics'
  | 'status'
  | 'total'
  | 'skill_name'
  | 'skill_mode'
  | 'skill_version'
  | 'skill_versions'
  | 'can_resume_score'
  | 'retry_failed'
  | 'simulation'
> & { scored_cases: number | null; dataset_sha256?: string; case_set_digest?: string };
export const metricNames = {
  f1: 'F1',
  precision: '精确率',
  recall: '召回率',
  test_pass_rate: '测试通过率',
  state_accuracy: '状态准确率',
  transition_accuracy: '状态转移准确率',
};
export type Metric = keyof typeof metricNames;
const metricKeys = Object.keys(metricNames) as Metric[];
const reviewers: Record<string, string> = {
  cline_skill: 'Cline',
  dsh_skill: 'DSH',
  lcr: 'LCR CLI',
  ocr: '阿里 OpenCodeReview CLI',
  server_agent: '服务端 Agent',
  llm_direct: '直接模型',
};
const evaluators: Record<string, string> = {
  original: '案例集原始评分',
  martian: 'Martian 语义评分',
};
export const toolName = (r: Pick<Run, 'reviewer'>) => reviewers[r.reviewer] ?? r.reviewer;
export const evaluatorName = (r: Batch) => evaluators[r.evaluator] ?? r.evaluator;
export function scheme(r: Batch) {
  if (r.reviewer === 'dsh_skill' && r.skill_mode === 'baseline') return 'DSH 基线';
  if (r.skill_mode === 'skill' || r.skill_versions?.length || r.skill_version)
    return [toolName(r), r.skill_name || 'Skill'].join(' + ');
  return toolName(r);
}
export const batchName = (r: Batch) => r.display_name || r.name;
export const actionable = (r: Batch) => !!(r.retry_failed?.count || r.can_resume_score);
export const running = (r: Batch) =>
  ['running', 'reviewing', 'scoring', 'cancelling'].includes(r.status);
export const unit = (r: Batch) => (r.suite === 'mcr' ? '轮' : '例');
export const samples = (r: Batch) => (r.scored_cases ?? '未知') + ' / ' + r.total;
export const metricValue = (r: { metrics?: Metrics }, key: Metric) => r.metrics?.[key];
export const common = (rows: Batch[]) =>
  metricKeys.filter((k) => rows.length && rows.every((r) => Number.isFinite(metricValue(r, k))));
export const eligible = (r: Batch) =>
  !r.simulation && (r.scored_cases ?? 0) > 0 && common([r]).length > 0;
export const groupKey = (r: Batch) =>
  JSON.stringify([
    r.suite,
    r.evaluator,
    r.judge_model,
    r.dataset_sha256 || null,
    r.case_set_digest,
  ]);
export const comparableJudge = (r: Batch) =>
  r.suite === 'ccrab' || !!(r.judge_model && !['—', '未设置', '未知'].includes(r.judge_model));
export function groupsOf(rows: Batch[]) {
  const map = new Map<string, Batch[]>();
  for (const row of rows.filter((r) => eligible(r) && comparableJudge(r) && !!r.case_set_digest)) {
    const k = groupKey(row);
    if (!map.has(k)) map.set(k, []);
    map.get(k)!.push(row);
  }
  const diversity = (rows: Batch[]) => new Set(rows.map(scheme)).size;
  return [...map.values()]
    .filter((g) => g.length >= 2)
    .sort((a, b) => diversity(b) - diversity(a) || b.length - a.length);
}
export function chooseGroup(rows: Batch[][]) {
  for (const group of rows) {
    const latest = group
      .filter((r, i) => group.findIndex((other) => scheme(other) === scheme(r)) === i)
      .slice(0, 6);
    if (latest.length >= 2 && common(latest).length) return latest;
    for (const key of metricKeys) {
      const pair = group.filter((row) => Number.isFinite(metricValue(row, key))).slice(0, 2);
      if (pair.length === 2) return pair;
    }
  }
  return [];
}
export const chooseUrl = (keys: string[]) =>
  '/compare?' + new URLSearchParams(keys.map((k) => ['key', k])).toString();
export const options = (items: string[], label = (s: string) => s) =>
  [...new Set(items)].sort().map((value) => ({ value, label: label(value) }));
export function useBatchIndex() {
  return useRemote<{ items: Batch[] }>('/api/workbench/runs', 30000);
}
