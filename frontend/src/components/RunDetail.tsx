import { Alert, App, Button, Space, Tabs, Typography } from 'antd';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, query } from '../api';
import { useWorkbench } from '../context';
import { useAction } from '../hooks/useAction';
import { useRequestScope } from '../hooks/useRequestScope';
import { useRemote } from '../hooks/useRemote';
import { actionBlocked, actionLabel, actions, active, primary, stamp, suiteName } from '../presentation';
import { ErrorAlert, Heading } from './Common';
import { RunPanel } from './RunSurface';
import { DeleteRunButton } from './RunActions';
import { Logs, RunFiles, RunReport } from './RunArtifacts';
import { RunOverview, RunScoring } from './RunProgress';
import { RunCases } from './RunCases';
import { CaseReviewRoom } from './CaseReviewRoom';
import type { Job, JobReply, Run } from '../types';

export function RunDetail({
  runKey,
  jobId,
  currentTab,
  caseId,
  onCase,
  onTab,
  close,
}: {
  runKey: string;
  jobId?: string;
  currentTab: string;
  caseId?: string;
  onCase?: (id: string) => void;
  onTab: (tab: string, job?: string, caseId?: string) => void;
  close: () => void;
}) {
  const { state, refresh, importBusy, openRun } = useWorkbench();
  const { modal } = App.useApp();
  const { run: perform, busy, error } = useAction();
  const ownRequest = useRequestScope(runKey);
  const detail = useRemote<{ run: Run | null }>(query('/api/run', { key: runKey }), 2000);
  const jobs = state.jobs.filter((j) => j.key === runKey),
    latest = jobs.find((j) => active(j.status)) ?? jobs[0];
  const { record, missing } = resolveDetail(detail.data, state.runs, runKey, latest);
  const [selectedProfile, setProfile] = useState<string>();
  const profile = selectedProfile ?? profileForRun(record, state.profiles);
  const choice = detailAction(record, latest, state.queue_mode);
  const execute = (action: string, profile: string, task: string, retry: boolean) =>
    perform(async () => {
      const current = ownRequest();
      if (!record || actionBlocked(state, record, action) || importBusy)
        throw new Error('当前批次不可执行，请检查任务和版本状态');
      if (action === 'workflow' && task)
        throw new Error('一键流程请选全部案例；单例请使用检视按钮');
      const target = { action: serverAction(action), key: runKey };
      const options = {
        profile,
        task: task || undefined,
        retry: record.suite === 'ccrab' ? false : retry,
        confirmed: action === 'resume' ? true : undefined,
      };
      const result = await api<JobReply>('/api/jobs', {
        ...target,
        ...(target.action === 'rescore' ? { judge_profile: profile, save_as_new: action === 'rescore_copy' } :
          action === 'retry_failed' ? { expected_job: record.retry_failed?.job_id } :
          action === 'resume_score' ? {} : options),
      });
      await refresh();
      if (!current()) return;
      if (action === 'rescore_copy') openRun(result.key, result.job_id, 'log');
      else onTab('log', result.job_id);
    });
  const start = (action: string, profile: string, task = '', retry = false) => {
    if (record?.case_resources_purged && ['review', 'workflow', 'resume', 'recover', 'retry_failed', 'eval', 'report'].includes(action)) {
      modal.warning({
        title: action === 'eval' ? '无法重新评分' : action === 'report' ? '无法重新生成报告' : '无法续跑检视',
        content: '这个批次依赖的案例集或仓库资源已被永久清理。历史日志、答卷、已保存评分和已生成报告仍可查看，但不能继续检视、补跑失败案例或重新评分。请重新导入对应案例集和仓库版本，并新建批次。',
        okText: '知道了',
      });
      return;
    }
    if (['review', 'eval', 'rescore', 'rescore_copy', 'resume_score', 'retry_failed', 'report', 'workflow', 'resume', 'recover', 'compare-martian'].includes(action)) {
      modal.confirm({
        title: `开始${record ? actionLabel(action, record) : actions[action]}？`,
        content: action === 'retry_failed' ? retryDescription(record?.retry_failed?.count ?? 0)
          : actionDescription(action, task, record),
        okText: '开始执行',
        cancelText: '取消',
        onOk: () => execute(action, profile, task, retry),
      });
    } else void execute(action, profile, task, retry);
  };
  const primaryClick = () => choice.action ? start(choice.action, profile) : onTab(choice.tab ?? 'overview');
  const pending = busy || importBusy;
  const stop = () => void perform(async () => {
    if (!latest || state.access_role === 'viewer') return;
    await api('/api/stop', { job: latest.id });
    await refresh();
  });
  const controls = { onAction: start, pending, profile, setProfile };
  const selectCase = (id: string) => onCase ? onCase(id) : onTab('review');
  return <div className="run-detail-page">
    <Button type="link" className="run-detail-back" onClick={close}>← 测评批次</Button>
    <Heading title={detailTitle(record, missing)} description={record
      ? [record.name, suiteName(state, record.suite), record.model, stamp(record.created)].join('　·　') : runKey}
      action={record && <RunCommands record={record} latest={latest} choice={choice} currentTab={currentTab} disabled={pending}
        onPrimary={primaryClick} onStop={stop} onDeleted={close} />} />
    <ErrorAlert error={error || detail.error} />
    {record?.compatibility_warning && <Alert type="warning" message={record.compatibility_warning} />}
    {!record && latest && <PendingRun latest={latest} busy={busy} onStop={stop} />}
    <DetailTabs run={record} missing={missing} jobs={jobs} latest={latest} jobId={jobId} caseId={caseId}
      currentTab={currentTab} onTab={onTab} selectCase={selectCase} {...controls} />
  </div>;
}

function DetailTabs({run: record, missing, jobs, latest, jobId, caseId, currentTab, onTab, selectCase, ...controls}: {
  run?: Run; missing: boolean; jobs: Job[]; latest?: Job; caseId?: string; jobId?: string; currentTab: string;
  onTab: (tab: string, job?: string, caseId?: string) => void; selectCase: (id: string) => void; pending: boolean; profile: string;
  setProfile: (value: string) => void; onAction: (action: string, profile: string, task?: string, retry?: boolean) => void;
}) {
  return <Tabs activeKey={currentTab} onChange={onTab} destroyOnHidden items={[
      { key: 'overview', label: '概览', children: record ? <RunOverview run={record} jobs={jobs} onTab={onTab} {...controls} /> : <RunPlaceholder missing={missing} /> },
      { key: 'cases', label: '案例与答卷', children: record && <RunCases run={record} latest={latest} caseId={caseId} onCase={selectCase} view={id => onTab('cases', undefined, id)} onLog={() => onTab('log')} {...controls} /> },
      { key: 'review', label: '案例复核室', children: record && <CaseReviewRoom run={record} initialCase={caseId} onCaseChange={selectCase} /> },
      { key: 'score', label: '评分进度', children: record && <RunScoring run={record} {...controls} /> },
      { key: 'report', label: '中文报告', children: record && <RunReport run={record} onScore={() => onTab('score')} /> },
      { key: 'log', label: '执行日志', children: <RunPanel title="执行日志"><div className="run-panel-body"><Logs jobs={jobs} initial={jobId} /></div></RunPanel> },
      { key: 'files', label: '原始文件', children: record && <RunFiles run={record} /> },
    ]} />;
}

function resolveDetail(detail: { run: Run | null } | undefined, runs: Run[], key: string, latest?: Job) {
  const record = detail ? detail.run ?? undefined : runs.find((run) => run.key === key);
  return { record, missing: detail?.run === null && !latest };
}

function detailTitle(record: Run | undefined, missing: boolean) {
  return record?.display_name ?? record?.name ?? (missing ? '测评批次不存在' : '正在保存测评配置');
}

function RunPlaceholder({ missing }: { missing: boolean }) {
  return missing
    ? <Alert type="warning" message="找不到这次测评，请返回列表。" />
    : <Alert type="info" message="配置正在排队保存，可在执行日志查看进度。" />;
}
function PendingRun({ latest, busy, onStop }: { latest: Job; busy: boolean; onStop: () => void }) {
  const { state } = useWorkbench();
  if (!active(latest.status)) return null;
  return (
    <Space className="section-gap">
      <Typography.Text>{latest.message}</Typography.Text>
      <Button danger loading={busy} disabled={state.access_role === 'viewer' || latest.status === 'cancelling'} onClick={onStop}>
        {latest.status === 'queued' ? '取消排队' : '停止任务'}
      </Button>
    </Space>
  );
}

function RunCommands({
  record,
  latest,
  choice,
  currentTab,
  disabled,
  onPrimary,
  onStop,
  onDeleted,
}: {
  record: Run;
  latest?: Job;
  choice: ReturnType<typeof primary>;
  currentTab: string;
  disabled: boolean;
  onPrimary: () => void;
  onStop: () => void;
  onDeleted: () => void;
}) {
  const { state } = useWorkbench();
  const navigate = useNavigate();
  return (
      <Space wrap>
        {choice.tab !== currentTab && !(currentTab === 'score' && choice.action === 'resume_score') && <Button
          type="primary"
          disabled={disabled || (!!choice.action && actionBlocked(state, record, choice.action))}
          onClick={onPrimary}
        >
          {choice.label}
        </Button>}
        {latest && active(latest.status) && (
          <Button
            danger
            disabled={state.access_role === 'viewer' || disabled || latest.status === 'cancelling'}
            onClick={onStop}
          >
            停止任务
          </Button>
        )}
        {state.access_role !== 'viewer' && record.suite !== 'ccrab' &&
          <Button onClick={() => navigate(query('/runs/new', { copy: record.key }))}>复制测评</Button>}
        <DeleteRunButton record={record} disabled={disabled} onDeleted={onDeleted} />
      </Space>

  );
}

function detailAction(record: Run | undefined, latest: Job | undefined, queueMode?: boolean) {
  if (record?.retry_failed && !(latest && active(latest.status)))
    return { action: 'retry_failed', label: actions.retry_failed + '（' + record.retry_failed.count + '）' };
  const choice = primary(record, latest, queueMode);
  if (choice.tab === 'overview' && choice.label === '查看答卷') return { ...choice, tab: 'cases' };
  return choice;
}

function profileForRun(record: Run | undefined, profiles: { id: string; review_model: string }[]) {
  return record?.profile ?? profiles.find((p) => p.review_model === record?.model)?.id ?? '';
}

function retryDescription(count: number) {
  return `将沿用原批次配置重试 ${count} 个失败案例，可能产生模型用量。已完成答卷和已发布的评分会保留。`;
}

function serverAction(action: string) { return action === 'rescore_copy' ? 'rescore' : action; }

function scoreDescription(action: string) {
  if (action === 'resume_score')
    return '使用该批次原有的裁判配置和评分进度，复用已完成的轮次和成功请求，只补发失败或未执行的裁判请求。';
  if (action === 'rescore')
    return '使用原批次已完成的答卷。新评分和报告成功后一起更新；失败或取消时保留原结果。调用裁判可能产生模型用量。';
  if (action === 'rescore_copy') return '使用这些答卷另建一个对比批次，原评分保持不变。调用裁判可能产生模型用量。';
}

function actionDescription(action: string, task: string, run?: Run) {
  const scoring = scoreDescription(action);
  if (scoring) return scoring;
  const scoreLock = run?.score_locked_reason;
  if (action === 'recover' && run?.distributed)
    return `继续查询 ${task || '所选案例'} 已保存的服务任务，不创建新任务。保留首次超时与后续查询记录。${scoreLock ?? '取得完整答卷后统一评分。'}`;
  if (action === 'resume')
    return '请确认旧扫描进程和容器已停止。将解除队列暂停，跳过完整答卷，继续未完成案例；尚未评分时完成后评分。可能产生模型用量。' + (scoreLock ?? '');
  const scope = action === 'eval' ? '所有完整答卷；未完成案例排除' : task || '全部案例 / 轮次';
  const warning = ['review', 'workflow'].includes(action) ? scoreLock ?? '' : '';
  return `执行范围：${scope}。将调用模型，可能产生 API 用量。${warning}`;
}
