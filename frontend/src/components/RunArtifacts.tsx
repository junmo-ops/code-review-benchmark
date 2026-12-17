import { Alert, Button, Empty, Modal, Select, Space, Table } from 'antd';
import { useEffect, useState } from 'react';
import { ReportView } from './ReportView';
import { ExecutionLog } from './ExecutionLog';
import { ErrorAlert } from './Common';
import { RunPanel } from './RunSurface';
import { api, download, downloadExport, query } from '../api';
import { useAction } from '../hooks/useAction';
import { useRemote } from '../hooks/useRemote';
import { actions, labels, stamp } from '../presentation';
import type { Artifact, Job, Run, TextReply } from '../types';

export function Logs({ jobs, initial }: { jobs: Job[]; initial?: string }) {
  const [choice, setChoice] = useState(initial);
  useEffect(() => setChoice(initial), [initial]);
  const job = jobs.find((j) => j.id === choice) ?? jobs[0];
  return (
    <ExecutionLog
      key={job?.id}
      job={job}
      description={job && [job.message, job.step].filter(Boolean).join(' · ')}
      selector={
        <Select
          className="file-select"
          value={job?.id}
          options={jobs.map((j) => ({
            value: j.id,
            label: `${stamp(j.created_at)} · ${actions[j.action] ?? j.action} · ${labels[j.status] ?? j.status}`,
          }))}
          onChange={setChoice}
        />
      }
    />
  );
}

export function RunReport({ run, onScore }: { run: Run; onScore: () => void }) {
  const reports = run.artifacts.filter(a => a.report)
    .sort((a, b) => Number(b.path === 'report.zh-CN.md') - Number(a.path === 'report.zh-CN.md'));
  const [selected, select] = useState('');
  const path = reports.some(a => a.path === selected) ? selected : reports[0]?.path;
  const reply = useRemote<TextReply>(path ? query('/api/artifact', { key: run.key, path }) : undefined, 0, run.score_revision);
  return <RunPanel title="中文报告"><div className="run-panel-body">
    {reports.length > 1 && <Select className="file-select" aria-label="选择报告" value={path}
      onChange={select} options={reports.map(a => ({ value: a.path, label: a.path }))} />}
    <ErrorAlert error={reply.error} />
    {path && !reply.data && !reply.error && '正在读取报告…'}
    {path && path !== 'report.zh-CN.md' && reply.data && <Button disabled={reply.data.truncated}
      onClick={() => download(path.split('/').pop() || path, reply.data!.text)}>下载完整报告</Button>}
    {reply.data && <ReportView key={path} run={run} reply={reply.data} path={path} />}
    {!path && <Empty description="尚未生成评分报告"><Button onClick={onScore}>查看评分进度</Button></Empty>}
  </div></RunPanel>;
}

function fileSize(bytes: number) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KiB';
  return (bytes / 1024 / 1024).toFixed(1) + ' MiB';
}

function fileKind(file: Artifact) {
  if (file.report) return '报告';
  if (file.path.startsWith('metrics/')) return '评分指标';
  if (file.path.startsWith('results/')) return '案例答卷';
  return '运行文件';
}

export function RunFiles({ run }: { run: Run }) {
  const [path, setPath] = useState('');
  const action = useAction();
  const reply = useRemote<TextReply>(path ? query('/api/artifact', { key: run.key, path }) : undefined, 0, run.score_revision);
  function saveFile(file: Artifact) {
    return action.run(async () => {
      const data = await api<TextReply>(query('/api/artifact', { key: run.key, path: file.path }));
      if (data.truncated) throw new Error('文件超过读取上限，请下载结果归档获取完整文件。');
      download(file.path.split('/').pop() ?? file.path, data.text);
    });
  }
  return <RunPanel title="已保存的文件" extra={run.suite !== 'ccrab' &&
    <Button loading={action.busy} onClick={() => void action.run(() => downloadExport(run.key))}>下载结果归档</Button>}>
    <ErrorAlert error={action.error} />
    <Table rowKey="path" size="small" dataSource={run.artifacts} pagination={{ pageSize: 15, showSizeChanger: false }}
      columns={[
        { title: '文件名称', dataIndex: 'path', ellipsis: true },
        { title: '用途', width: 125, render: (_: unknown, file: Artifact) => fileKind(file) },
        { title: '大小', dataIndex: 'size', width: 110, render: fileSize },
        { title: '操作', width: 150, render: (_: unknown, file: Artifact) => <Space>
          <Button type="link" size="small" onClick={() => setPath(file.path)}>预览</Button>
          <Button type="link" size="small" disabled={action.busy} onClick={() => void saveFile(file)}>下载</Button>
        </Space> },
      ]} />
    <Modal title={path} open={!!path} onCancel={() => setPath('')} footer={null} width={900}>
      <ErrorAlert error={reply.error} />
      {reply.data?.truncated && <Alert type="info" message="仅预览部分内容，完整文件可通过结果归档下载。" />}
      <pre className="code-view">{reply.data?.text ?? (reply.error ? '' : '正在读取文件…')}</pre>
    </Modal>
  </RunPanel>;
}
