import { Alert, Button, Segmented, Space, Typography } from 'antd';
import { useState, type ReactNode } from 'react';
import { api, download, query } from '../api';
import { useAction } from '../hooks/useAction';
import { useRemote } from '../hooks/useRemote';
import type { TextReply } from '../types';
import { ErrorAlert } from './Common';

const views = [
  { value: 'execution', label: '测评输出' },
  { value: 'model-trace', label: '模型排障' },
];

export function ExecutionLog({ jobId, selector, description, error }: {
  jobId?: string;
  selector?: ReactNode;
  description?: ReactNode;
  error?: string;
}) {
  const [view, setView] = useState('execution');
  const trace = view === 'model-trace';
  const path = jobId ? query('/api/log', trace ? { job: jobId, view } : { job: jobId }) : undefined;
  const reply = useRemote<TextReply>(path, 2000);
  const save = useAction();
  const empty = trace ? '暂无模型请求追踪记录。' : '暂无执行日志。';

  return (
    <>
      <Space wrap className="section-gap">
        {selector}
        <Segmented aria-label="日志类型" value={view} options={views} onChange={setView} />
        <Button
          disabled={!reply.data?.text}
          loading={save.busy}
          onClick={() => void save.run(async () => {
            if (!path) return;
            const latest = await api<TextReply>(path);
            download(trace ? 'model-trace.log' : 'execution.log', latest.text);
          })}
        >
          保存日志
        </Button>
      </Space>
      {description && <Typography.Paragraph type="secondary">{description}</Typography.Paragraph>}
      <ErrorAlert error={reply.error || save.error || error} />
      {reply.data?.truncated && <Alert type="info" message="仅展示最近部分日志。" />}
      <pre className="code-view">{reply.data?.text || (path && !reply.data && !reply.error ? '正在读取日志…' : empty)}</pre>
    </>
  );
}
