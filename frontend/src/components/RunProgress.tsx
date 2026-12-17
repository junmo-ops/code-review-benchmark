import { Alert, Button, Empty, Steps, Space, Statistic, Table, Typography } from 'antd';
import { useWorkbench } from '../context';
import { actionBlocked, actions, labels, pct, runStages, runStatus, stamp, suiteName } from '../presentation';
import { skillMemberViews } from '../reportPresentation';
import { useRemote } from '../hooks/useRemote';
import { query } from '../api';
import { ActionControls, SavedAnswerScoreControls } from './RunActions';
import { EvaluationSummary } from './EvaluationSummary';
import { RunFields, RunPanel } from './RunSurface';
import { Status } from './Common';
import { recordedInference } from './InferenceFields';
import { toolName } from '../features/workbench/data';
import { evaluators } from './createOptions';
import type { Job, Run, SkillListing, TextReply } from '../types';

interface OperationProps {
  run: Run; pending: boolean; profile: string;
  onAction: (action: string, profile: string, task: string, retry: boolean) => void;
}
function Configuration({ run }: { run: Run }) {
  const { state } = useWorkbench();
  const listing = useRemote<SkillListing>(run.skill_mode === 'skill' ? '/api/skills' : undefined);
  const names = new Map(listing.data?.versions.map(v => [v.id, v.name]));
  const members = skillMemberViews(run, names);
  const tool = toolName(run);
  const evaluator = evaluators(run.suite).find(x => x.value === run.evaluator)?.label ?? run.evaluator;
  const fields: [string, string | undefined][] = [
    ['案例集', suiteName(state, run.suite)], ['被测方案', run.skill_mode === 'baseline' ? 'DSH 基线' : tool],
    ['检视模型', run.model], ['裁判模型', run.suite === 'ccrab' ? '不适用' : run.judge_model],
    ['检视推理参数', recordedInference(run.review_parameters)],
    ['评分方法', evaluator], ['测评目的', { quality: '检视质量', stability: '运行稳定性' }[run.evaluation?.mode ?? '']],
  ];
  if (run.reviewer_version) fields.push(['被测工具版本', run.reviewer_version]);
  if (run.reviewer === 'dsh_skill' && run.dsh_runtime_mode) {
    fields.push(['运行方式', { pod: 'POD 内执行', sandbox: '独立沙盒' }[run.dsh_runtime_mode]]);
  }
  if (run.dsh_runtime_version) fields.push(['DSH 版本', run.dsh_runtime_version]);
  if (members.length) fields.push(['Skill 版本', members.map(m => [m.name, m.version].filter(Boolean).join(' · ')).join('、')]);
  if (run.skill_combination_digest) fields.push(['组合摘要', run.skill_combination_digest]);
  return <RunPanel title="本次配置"><RunFields fields={fields} /></RunPanel>;
}

function progressStage(run: Run, jobs: Job[]) {
  if (run.status === 'scoring') return 2;
  if (run.artifacts.some(a => a.report)) return 4;
  if (run.metrics && Object.keys(run.metrics).length) return 3;
  if (run.can_resume_score) return 2;
  if (run.completed || ['running','reviewing'].includes(runStatus(run, jobs))) return 1;
  return 0;
}

function BatchProgress({ run, jobs, onTab }: { run: Run; jobs: Job[]; onTab: (tab: string) => void }) {
  const stage = progressStage(run, jobs);
  return <RunPanel title="批次进度" extra={<Status status={runStatus(run, jobs)} />}>
    <div className="run-panel-body">
      <Steps current={stage} size="small" responsive={false} items={[
        { title: '配置冻结' }, { title: '执行检视' }, { title: run.suite === 'ccrab' ? '修复与测试' : '裁判评分' }, { title: '生成报告' },
      ]} />
      <div className="run-kpis">
        <Statistic title="完整答卷" value={run.completed} suffix={'/ ' + run.total} />
        <Statistic title="已评分" value={run.scored_cases ?? '未记录'} />
        <Statistic title="可重试案例" value={run.retry_failed?.count ?? '—'} />
        <Statistic title={run.suite === 'ccrab' ? '测试通过率' : '批次 F1'}
          value={pct(run.suite === 'ccrab' ? run.metrics?.test_pass_rate : run.metrics?.f1)} />
      </div>
      {run.retry_failed && <Alert showIcon type="warning" className="section-gap"
        message={run.retry_failed.count + ' 个失败案例可重试'}
        action={<Button type="link" onClick={() => onTab('cases')}>查看案例与答卷</Button>} />}
      {run.resume_blocked_reason && <Alert showIcon type="warning" className="section-gap" message={run.resume_blocked_reason}
        action={<Button type="link" onClick={() => onTab('score')}>前往评分</Button>} />}
      {run.can_resume_score && <Alert showIcon type="warning" className="section-gap" message="评分已中断，可从已保存的进度继续。"
        action={<Button type="link" onClick={() => onTab('score')}>查看评分进度</Button>} />}
    </div>
  </RunPanel>;
}

export function RunOverview({ run, jobs, onTab, ...controls }: OperationProps & {
  jobs: Job[]; onTab: (tab: string) => void; setProfile: (profile: string) => void;
}) {
  return <>
    <div className="run-overview-layout"><BatchProgress run={run} jobs={jobs} onTab={onTab} /><Configuration run={run} /></div>
    <RunPanel title="最近活动" extra={<Button type="link" onClick={() => onTab('log')}>查看执行日志 →</Button>}>
      {jobs.length ? <ul className="run-history">{jobs.slice(0,3).map(job =>
        <li key={job.id}><time>{stamp(job.created_at)}</time><span>{actions[job.action] ?? job.action}</span>
          <strong>{job.message || job.step || labels[job.status] || job.status}</strong></li>)}</ul> :
        <div className="run-panel-body run-context">暂无执行记录。</div>}
    </RunPanel>
    {run.score_locked_reason && <Alert className="section-gap" type="info" message={run.score_locked_reason} />}
    <EvaluationSummary run={run} />
    {run.cluster_status !== 'archived' && !run.history_source && <ActionControls run={run} {...controls} />}
  </>;
}

function roundCount(reply?: TextReply) {
  if (!reply || reply.truncated) return 0;
  try {
    const count = JSON.parse(reply.text).eval_rounds;
    return Number.isSafeInteger(count) && count > 0 && count <= 100 ? Number(count) : 0;
  } catch { return 0; }
}

function Rounds({ run }: { run: Run }) {
  const config = run.artifacts.find(a => a.path === 'evaluation-config.json');
  const reply = useRemote<TextReply>(config ? query('/api/artifact', { key: run.key, path: config.path }) : undefined, 0, run.score_revision);
  const saved = new Map<number, string[]>();
  for (const { path } of run.artifacts) {
    const match = /^metrics\/metrics_ocr_[\d_]+_round_([1-9]\d*)\.json$/.exec(path);
    if (match) {
      const index = Number(match[1]);
      saved.set(index, [...(saved.get(index) ?? []), path]);
    }
  }
  const count = roundCount(reply.data);
  const rounds = new Set([...saved.keys(), ...Array.from({ length: count }, (_, i) => i+1)]);
  const rows = [...rounds].sort((a,b) => a-b).map(index => ({ index, files: saved.get(index) ?? [] }));
  if (!rows.length) return <div className="run-panel-body run-context">{reply.error || '暂无已发布的逐轮评分文件。'}</div>;
  return <Table rowKey="index" size="small" dataSource={rows} pagination={false}
    columns={[
      { title: '轮次', dataIndex: 'index', render: (i: number) => '第 ' + i + ' 轮' },
      { title: '裁判模型', render: () => run.judge_model ?? '未记录' },
      { title: '评分记录', dataIndex: 'files', render: (files: string[]) => files.length > 1 ? '多份记录，需核对' : files.length ? '已保存' : '暂无轮次文件' },
      { title: '结果文件', dataIndex: 'files', render: (files: string[]) => files.join('、') || '—' },
    ]} />;
}

function ScoreMetrics({ run }: { run: Run }) {
  const data = run.metrics;
  if (!data) return null;
  const metrics = [
    ['Precision', data.precision], ['Recall', data.recall], ['F1', data.f1],
    ['缺陷状态准确率', data.state_accuracy], ['状态转移准确率', data.transition_accuracy], ['状态覆盖率', data.state_coverage],
    ['修复后测试通过率', data.test_pass_rate],
  ] as const;
  return <div className="run-kpis">{metrics.filter(([,v]) => v != null).map(([title, val]) =>
    <Statistic key={title} title={title} value={pct(val)} />)}</div>;
}

function ScoreAttemptNotice({ status = '' }: { status?: string }) {
  return ['failed', 'cancelled', 'interrupted'].includes(status)
    ? <Alert showIcon type="warning" message="本次评分未发布。已发布的结果保持不变，可在执行日志查看原因。" /> : null;
}

export function RunScoring({ run, pending, profile, onAction }: OperationProps) {
  const { state } = useWorkbench();
  const executable = run.suite === 'ccrab', hasRounds = run.suite === 'aacr' && run.evaluator === 'original';
  const localScore = !state.cluster_mode && runStages(run).includes('eval');
  return <RunPanel title={executable ? '发布测试' : hasRounds ? '评分轮次' : '评分进度'}>
    {hasRounds && <Rounds run={run} />}
    <div className="run-panel-body run-content-gap">
      <Typography.Text type="secondary">{scoreSummary(run)}</Typography.Text>
      {run.resume_blocked_reason
        ? <Alert showIcon type="warning" message={run.resume_blocked_reason} />
        : <ScoreAttemptNotice status={run.score_attempt_status} />}
      <ScoreMetrics run={run} />
      {executable && !run.metrics && <Empty description="等待发布测试结果" />}
      {run.can_resume_score && <div><Button type="primary" disabled={pending || actionBlocked(state, run, 'resume_score')}
        onClick={() => onAction('resume_score', profile, '', false)}>续评</Button></div>}
      {state.cluster_mode && !executable && <SavedAnswerScoreControls run={run} pending={pending} onScore={(judge, separate) => onAction(separate ? 'rescore_copy' : 'rescore', judge, '', false)} />}
      {localScore && <Space><Button disabled={pending || actionBlocked(state, run, 'eval')}
        onClick={() => onAction('eval', profile, '', false)}>评分已有答卷</Button>{run.score_locked_reason}</Space>}
    </div>
  </RunPanel>;
}

function scoreSummary(run: Run) {
  if (run.suite === 'ccrab') return run.repair_executed ? '修复已执行。' : '尚无修复执行记录。';
  const count = '完整答卷 ' + run.completed + ' 份，已评分 ' + (run.scored_cases ?? '未记录') + ' / ' + run.total + '。';
  return run.score_protocol ? count + ' 判定协议：' + run.score_protocol : count;
}
