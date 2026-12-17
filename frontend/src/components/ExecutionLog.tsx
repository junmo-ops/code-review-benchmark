import { Alert, Button, Empty, Input, Segmented, Select, Space, Spin, Typography } from 'antd';
import { useEffect, useState, type ReactNode } from 'react';
import { api, download, query } from '../api';
import { useAction } from '../hooks/useAction';
import { useRemote } from '../hooks/useRemote';
import { active } from '../presentation';
import type { Job } from '../types';
import { ErrorAlert } from './Common';
import { ExecutionOutput } from './ExecutionOutput';
import { LogNavigator } from './LogNavigator';
import { clock, displayTrace, localTime, statusName, taskName } from './logData';
import type { LogReply, LogTask } from './logData';
import './executionLog.css';

const views = [
  { value: 'execution', label: '测评输出' },
  { value: 'model-trace', label: '模型排障' },
];

function Attempts({ task, value, onChange }: { task: LogTask; value: string; onChange: (id: string) => void }) {
  const latest = task.status === 'queued' ? 0 : task.generation;
  const current = task.attempts.find(a => a.generation === (value ? Number(value) : latest));
  return <Space wrap>
    <Select aria-label="执行次数" value={value} onChange={onChange} className="log-attempt"
      options={[{ value: '', label: latest ? '最新 · 第 ' + latest + ' 次领取' : '等待领取' },
        ...task.attempts.filter(a => a.generation !== latest || String(a.generation) === value).map(a => ({
          value: String(a.generation), label: '第 ' + a.generation + ' 次领取 · ' + statusName(a.status),
        }))]} />
    {current && <Typography.Text type="secondary">
      {statusName(current.status)} · 开始 {clock(current.start)}{current.end && ' · 结束 ' + clock(current.end)}
    </Typography.Text>}
  </Space>;
}

function matchingLines(text: string, needle: string) {
  return needle ? text.split(/\r\n?|\n/).filter(line => line.toLowerCase().includes(needle)) : [];
}

function LogBody({ data, trace, search, inspect }: {
  data: LogReply; trace: boolean; search: string; inspect: (task: string, generation: number) => void;
}) {
  const tasks = new Map(data.tasks?.map(t => [t.task_id, t]));
  const blocks = data.blocks ?? [{ task: '', text: data.text, title: '', generation: 0, status: undefined, truncated: data.truncated }];
  const needle = search.trim().toLowerCase();
  const items = blocks.map(block => {
    const task = tasks.get(block.task);
    const title = task ? taskName(task) : block.title;
    const text = trace ? block.text.split('\n').map(displayTrace).join('\n') : localTime(block.text);
    const lines = matchingLines(text, needle);
    if (needle && !lines.length) return null;

    return <section key={block.task + '-' + block.generation} className="log-block">
      {title && <header>
        <strong>{title}</strong>
        {block.generation > 0 && <span>第 {block.generation} 次领取</span>}
        {task && <span>{statusName(block.status ?? task.status)}</span>}
        {block.truncated && <span>部分日志</span>}
      </header>}
      {needle ? <div className="log-matches">{lines.join('\n')}</div>
        : trace ? text : <ExecutionOutput text={text || '暂无输出。'} inspect={() => inspect(block.task, block.generation)} />}
    </section>;
  }).filter(Boolean);
  if (!items.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE}
    description={needle ? '当前日志中没有匹配行' : trace ? '暂无模型请求追踪记录。' : '暂无执行日志。'} />;
  return <>{items}</>;
}

function logPath(job: Job, view: string, task: string, attempt: string) {
  return query('/api/log', { job: job.id, run: job.key, ...(view === 'model-trace' && { view }),
    ...(task && { task }), ...(attempt && { attempt }) });
}

function SaveLog({ path, trace, data }: { path?: string; trace: boolean; data?: LogReply }) {
  const save = useAction();
  return <>
    <Button disabled={!data?.text} loading={save.busy} onClick={() => void save.run(async () => {
      if (!path) return;
      const latest = await api<LogReply>(path);
      const file = trace ? 'model-trace' : 'execution';
      download(file + (latest.truncated ? '-partial' : '') + '.log', latest.text);
    })}>{data?.truncated ? '保存已保留日志' : '保存日志'}</Button>
    <ErrorAlert error={save.error} />
  </>;
}

function useLogs(job: Job | undefined, path: string | undefined, poll: boolean) {
  const [revision, setRevision] = useState(0);
  const running = active(job?.status ?? '');
  const reply = useRemote<LogReply>(path, running && poll ? 4000 : 0, job?.status + ':' + revision);
  const [previous, setPrevious] = useState<LogTask[]>([]);
  useEffect(() => {
    if (reply.data?.tasks) setPrevious(reply.data.tasks);
  }, [reply.data]);
  return { ...reply, tasks: reply.data?.tasks ?? previous, running, refresh: () => setRevision(n => n + 1) };
}

export function ExecutionLog({ job, selector, description, error }: {
  job?: Job; selector?: ReactNode; description?: ReactNode; error?: string;
}) {
  const [view, setView] = useState('execution');
  const [task, setTask] = useState('');
  const [attempt, setAttempt] = useState('');
  const [search, setSearch] = useState('');
  const [poll, setPoll] = useState(true);
  const trace = view === 'model-trace';
  const path = job && logPath(job, view, task, attempt);
  const logs = useLogs(job, path, poll);
  const selected = logs.tasks.find(t => t.task_id === task);
  function switchView(next: string) { setView(next); setSearch(''); }
  function inspect(id: string, generation: number) {
    setTask(id);
    const current = logs.tasks.find(t => t.task_id === id);
    setAttempt(generation && (current?.generation !== generation || current.status === 'queued') ? String(generation) : '');
    switchView('model-trace');
  }
  return <>
    <Space wrap className="section-gap">
      {selector}
      <Segmented aria-label="日志类型" value={view} options={views} onChange={switchView} />
      <SaveLog path={path} data={logs.data} trace={trace} />
    </Space>
    {description && <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>}
    <ErrorAlert error={logs.error || error} />
    <div className="log-layout">
      {logs.tasks.length > 0 && <LogNavigator tasks={logs.tasks} selected={task}
        choose={id => { setTask(id); setAttempt(''); setSearch(''); }} />}
      <div className="log-main">
        <div className="log-tools">
          <Input allowClear aria-label="搜索日志" placeholder="搜索当前日志，显示匹配行" value={search}
            onChange={e => setSearch(e.target.value)} />
          <Typography.Text type="secondary">最近输出 {clock(logs.data?.updated)}</Typography.Text>
          {logs.running && <Button size="small" onClick={() => setPoll(!poll)}>{poll ? '暂停刷新' : '自动刷新'}</Button>}
          <Button size="small" onClick={logs.refresh}>刷新</Button>
        </div>
        {selected && <Attempts task={selected} value={attempt} onChange={setAttempt} />}
        {logs.data?.truncated && <Alert type="info" message="部分日志已截断，搜索和下载仅包含当前保留内容。请按案例查看。" />}
        <div className="code-view log-content" key={path}>
          <LogPane data={logs.data} trace={trace} search={search} inspect={inspect} loading={!!path && !logs.error} />
        </div>
      </div>
    </div>
  </>;
}

function LogPane({ data, trace, search, inspect, loading }: {
  data?: LogReply; trace: boolean; search: string; inspect: (id: string, generation: number) => void; loading: boolean;
}) {
  if (!data) return loading ? <Spin size="small" /> : '暂无执行日志。';
  return <LogBody data={data} trace={trace} search={search} inspect={inspect} />;
}
