import { Alert, App as AntApp, Button, Spin, Typography } from 'antd';
import { lazy, Suspense } from 'react';
import { Link, Route, Routes, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { WorkbenchNav } from './components/WorkbenchNav';
import { WorkbenchContext, useWorkbench } from './context';
import { useDashboard } from './hooks/useDashboard';
import { useAction } from './hooks/useAction';
import { api } from './api';
import { ErrorAlert, Heading, Status } from './components/Common';
import type { Snapshot } from './types';
const CosStorage = lazy(() => import('./pages/CosStorage').then((module) => ({ default: module.CosStorage })));
const Reviewers = lazy(() => import('./pages/Reviewers').then(m => ({ default: m.Reviewers })));
const Tools = lazy(() => import('./pages/Tools').then((module) => ({ default: module.Tools })));
const ZipTool = lazy(() => import('./pages/ZipTool').then((module) => ({ default: module.ZipTool })));
const Assets = lazy(() => import('./pages/Assets').then((module) => ({ default: module.Assets })));
const Skills = lazy(() => import('./pages/Skills').then((module) => ({ default: module.Skills })));
const Models = lazy(() => import('./pages/Models').then((module) => ({ default: module.Models })));
const Runs = lazy(() => import('./pages/Runs').then((module) => ({ default: module.Runs })));
const Jobs = lazy(() => import('./pages/Runs').then((module) => ({ default: module.Jobs })));
const Experiments = lazy(() =>
  import('./pages/Experiments').then((module) => ({ default: module.Experiments })),
);
const ExperimentDetail = lazy(() =>
  import('./pages/Experiments').then((module) => ({ default: module.ExperimentDetail })),
);
const Guide = lazy(() => import('./pages/Guide').then((module) => ({ default: module.Guide })));
const CreateRun = lazy(() =>
  import('./components/CreateRun').then((module) => ({ default: module.CreateRun })),
);
const RunDetail = lazy(() =>
  import('./components/RunDetail').then((module) => ({ default: module.RunDetail })),
);
const Home = lazy(() => import('./pages/Home').then(module => ({ default: module.Home })));
const ComparePage = lazy(() => import('./pages/Runs').then(module => ({ default: module.ComparePage })));
function RuntimeNote({ state }: { state: Snapshot }) {
  if (state.cluster_mode)
    return <Alert type="info" message="集群模式 · 案例由多个 Worker 分担，完成后统一评分。实例中断后按租约接手；结果发布前保存到 COS。" />;
  if (!state.queue_mode)
    return (
      <Typography.Text type="secondary">本地运行 · 数据与日志保存在当前项目。</Typography.Text>
    );
  if (state.storage_mode === 'ephemeral')
    return <Alert type="warning" message="试运行 · 容器重建后数据丢失，请及时导出。" />;
  const storage = state.run_storage;
  if (storage?.status === 'error')
    return <Alert type="error" message={storage.message ?? 'COS 同步异常，请勿重建容器。'} />;
  if (storage?.status === 'warning')
    return <Alert type="warning" message={storage.message ?? '部分会话检查点未备份，请查看服务日志。'} />;
  if (storage?.status === 'pending')
    return <Alert type="warning" message="等待保存到 COS，请暂缓更新服务。" />;
  return <Typography.Text type="secondary">运行数据最近同步时间为 {storage?.last_sync_at ? new Date(storage.last_sync_at).toLocaleString('zh-CN', { hour12: false }) : '尚无成功记录'}。</Typography.Text>;
}
function QueueNotice({ state }: { state: Snapshot }) {
  const { pathname } = useLocation();
  if (!state.queue_mode || state.worker_ready || pathname === '/jobs/recovery') return null;
  return <Alert className="section-gap" showIcon type="warning"
    message={state.recovery_required ? 'Worker 曾中断，执行队列已暂停。' : 'Worker 尚未就绪，任务保留在队列中。'}
    action={<Link to="/jobs/recovery">查看执行队列</Link>} />;
}

function QueueRecovery() {
  const { state, refresh, openRun } = useWorkbench();
  const action = useAction();
  const { modal } = AntApp.useApp();
  const recover = () => modal.confirm({
    title: '旧任务已经停止？', content: '解除暂停后队列可以接收新任务。要继续已有批次，请在原批次选择续跑。',
    okText: '确认解除暂停', cancelText: '取消', onOk: () => action.run(async () => {
      await api('/api/recovery', { confirmed: true });
      await refresh();
    }),
  });
  return <>
    <Heading title="队列恢复" description="Worker 中断后，可在这里核对队列状态。" action={<Link to="/jobs">执行记录</Link>} />
    <section className="catalog-panel"><h2>执行队列</h2><div className="queue-body">
      <ErrorAlert error={action.error} />
      <Alert showIcon type={state.worker_ready ? 'success' : 'warning'} message={queueStatus(state)} />
      {state.recovery_required && <Button type="primary" loading={action.busy} disabled={state.access_role === 'viewer'} onClick={recover}>解除队列暂停</Button>}
      {state.jobs.filter(job => job.status === 'interrupted').map(job => <div key={job.id}>
        <Status status={job.status} /><Button type="link" onClick={() => openRun(job.key)}>{job.key}</Button>
      </div>)}
    </div></section>
  </>;
}

function queueStatus(state: Snapshot) {
  if (state.recovery_required) return '队列已暂停。请先确认旧任务已停止。';
  if (!state.queue_mode) return '本地运行模式';
  return state.worker_ready ? 'Worker 已就绪' : '等待 Worker 接收任务';
}
function DetailPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const key = params.get('run');
  if (!key) return <MissingRecord />;
  const select = (tab: string, job?: string, caseId?: string) => {
    const next = new URLSearchParams({ run: key, tab });
    if (job) next.set('job', job);
    if (caseId) next.set('case', caseId);
    setParams(next);
  };
  return <RunDetail key={key} runKey={key} jobId={params.get('job') ?? undefined}
    currentTab={params.get('tab') ?? 'overview'} caseId={params.get('case') ?? undefined}
    onCase={(caseId: string) => select('review', undefined, caseId)} onTab={select}
    close={() => navigate('/runs')} />;
}

function CreatePage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  return <CreateRun key={params.toString()} copyFrom={params.get('copy') ?? undefined} selection={{ suite: params.get('suite') ?? undefined, dataset: params.get('dataset') ?? undefined }}
    close={() => navigate('/runs')} />;
}

function ExperimentPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const key = params.get('experiment');
  if (!key) return <MissingRecord />;
  return <ExperimentDetail key={key} experimentKey={key}
    group={params.get('group') ?? undefined} caseId={params.get('case') ?? undefined}
    showEvidence={(group, caseId) => setParams({ experiment: key, group, case: caseId })}
    closeEvidence={() => setParams({ experiment: key })} close={() => navigate('/experiments')} />;
}

function MissingRecord() {
  return <Alert message="链接缺少记录或页面不存在" action={<Link to="/runs">返回测评批次</Link>} />;
}

function WorkbenchRoutes({ state }: { state: Snapshot }) {
  return <Routes>
    <Route path="/" element={<Home />} />
    <Route path="/runs" element={<Runs />} />
    <Route path="/runs/new" element={<CreatePage />} />
    <Route path="/runs/detail" element={<DetailPage />} />
    <Route path="/compare" element={<ComparePage />} />
    <Route path="/jobs" element={<><Jobs /><RuntimeNote state={state} /></>} />
    <Route path="/jobs/recovery" element={<QueueRecovery />} />
    <Route path="/cases" element={<Assets key="cases" />} />
    <Route path="/repositories" element={<Assets key="repositories" repository />} />
    <Route path="/skills" element={<Skills />} />
    <Route path="/reviewers" element={<Reviewers />} />
    <Route path="/models" element={<Models />} />
    <Route path="/tools" element={<Tools />} />
    <Route path="/tools/cos" element={<CosStorage />} />
    <Route path="/tools/repository-zip" element={<ZipTool />} />
    <Route path="/experiments" element={<Experiments />} />
    <Route path="/experiments/detail" element={<ExperimentPage />} />
    <Route path="/guide" element={<Guide />} />
    <Route path="*" element={<MissingRecord />} />
  </Routes>;
}

export default function App() {
  const dashboard = useDashboard();
  const { state, error, refresh } = dashboard;
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const visit = (path: string, params: Record<string, string>) =>
    navigate({ pathname: path, search: new URLSearchParams(params).toString() });
  return <>
    <WorkbenchNav path={pathname} viewer={state?.access_role === 'viewer'} />
    <main className="workspace">
      <ErrorAlert error={error} />
      {error && <Button onClick={() => void refresh()}>重新连接</Button>}
      {state ? <WorkbenchContext.Provider value={{ ...dashboard, state,
        newRun: (suite, dataset) => visit('/runs/new', { ...(suite && { suite }), ...(dataset && { dataset }) }),
        openRun: (run, job, tab, caseId) => visit('/runs/detail', { run, tab: tab ?? (job ? 'log' : 'overview'), ...(job && { job }), ...(caseId && { case: caseId }) }),
        openExperiment: (experiment) => visit('/experiments/detail', { experiment }),
      }}>
        <QueueNotice state={state} />
        <Suspense fallback={<div className="loading"><Spin /></div>}><WorkbenchRoutes state={state} /></Suspense>
      </WorkbenchContext.Provider> : !error && <div className="loading"><Spin aria-label="正在读取工作台" size="large" /></div>}
    </main>
  </>;
}
