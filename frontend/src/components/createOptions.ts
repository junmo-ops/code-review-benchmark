import { creationName } from '../creation';
import { availableProfiles, canSubmit } from '../presentation';
import type { Inference, Snapshot } from '../types';

export interface Values {
  evaluation_mode: 'quality' | 'stability';
  suite: string;
  dataset: string;
  name: string;
  display_name?: string;
  review_profile: string;
  judge_profile?: string;
  reviewer: string;
  skill_mode?: 'baseline' | 'skill';
  skill_versions?: string[];
  evaluator: string;
  timeout_minutes: number;
  max_case_retries: number;
  max_tokens: number;
  review_parameters?: Inference;
}
const identifier = (suite: string) => creationName(suite === 'swe_prbench_llm' ? 'swe' : suite);
export const skillMode = (values: Values) => values.reviewer === 'dsh_skill' ? values.skill_mode : undefined;
export function defaults(state: Snapshot, suiteId?: string, datasetId?: string): Values {
  const suite = state.catalog.find((s) => s.id === suiteId) ??
    state.catalog[0] ?? { id: '', datasets: [] };
  const profile = availableProfiles(state).find((p) => p.review_ready)?.id ?? '';
  const reviewer = defaultReviewer(state, suite.id);
  return {
    evaluation_mode: 'quality',
    suite: suite.id,
    dataset: datasetId ?? suite.datasets[0]?.id ?? '',
    name: identifier(suite.id || 'run'),
    review_profile: profile,
    judge_profile: profile,
    reviewer,
    skill_mode: reviewer === 'dsh_skill' ? 'baseline' : undefined,
    evaluator:
      suite.id === 'ccrab' ? 'executable' : suite.id === 'codefuse_cr' ? 'martian' : 'original',
    timeout_minutes: reviewer === 'server_agent' ? 60 : 10,
    max_case_retries: 1,
    max_tokens: 32768,
  };
}
function defaultReviewer(state: Snapshot, suite: string) {
  const options = reviewers(state, suite);
  const preferred = suite === 'mcr' ? 'llm_direct' : 'lcr';
  return options.find(tool => tool.value === preferred)?.value ?? options[0]?.value ?? '';
}
export function reviewers(state: Snapshot, suite: string) {
  return state.reviewer_tools.filter(tool => tool.enabled && tool.suites.includes(suite))
    .map(tool => ({ value: tool.id, label: tool.label }));
}
export function evaluators(suite: string) {
  if (suite === 'ccrab') return [{ value: 'executable', label: '发布测试' }];
  if (suite === 'mcr') return [{ value: 'original', label: 'MCR 一对一 + 状态' }];
  const result = [{ value: 'martian', label: 'Martian 语义评分' }];
  if (suite !== 'codefuse_cr') result.push({ value: 'original', label: '案例集原始评分' });
  return result;
}
export function ready(state: Snapshot, values: Partial<Values>) {
  const model = state.profiles.find((p) => p.id === values.review_profile);
  const judgeId = values.judge_profile ?? '',
    legacy = judgeId.startsWith('legacy-judge:');
  const judge = state.profiles.find((p) => p.id === judgeId.replace('legacy-judge:', ''));
  return (
    canSubmit(state) &&
    !!model?.review_ready &&
    (values.suite === 'ccrab' || (legacy ? !!judge?.ready : !!judge?.review_ready))
  );
}
