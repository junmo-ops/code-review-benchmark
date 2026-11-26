import { Alert, Button, Collapse, Input, Segmented, Space, Table, Typography } from 'antd';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useWorkbench } from '../context';
import { actionBlocked, caseStatus } from '../presentation';
import type { Case, Job, Run } from '../types';
import { Status } from './Common';
import { RunFields, RunPanel } from './RunSurface';

const failures = new Set(['failed','review_failed','setup_failed','timed_out','remote_wait_timeout',
  'invalid_answer','unsupported','answer_with_item_failures','interrupted']);
function groupOf(item: Case) {
  if (item.scored === true) return 'scored';
  if (failures.has(item.status)) return 'failed';
  if (item.status === 'complete' && item.scored === false) return 'answered';
  return 'other';
}

function CoverageDetails({ item }: { item: Case }) {
  const details = item.review_details ?? [];
  if (!details.length) return item.error || '—';
  return <Collapse size="small" items={[{ key: 'coverage', label: details.length + ' 项明细',
    children: <Space direction="vertical">{details.map((row, index) =>
      <div key={index}><Typography.Text strong>{row.kind} · {row.file ?? '未提供文件'}</Typography.Text>
        <div>{row.message}</div></div>)}</Space> }]} />;
}

export function RunCases({ run, latest, onCase, pending, profile, onAction, caseId, view, onLog }: {
  caseId?: string; view: (id?: string) => void; onLog: () => void;
  run: Run; latest?: Job; onCase: (id: string) => void; pending: boolean; profile: string;
  onAction: (action: string, profile: string, task: string, retry: boolean) => void;
}) {
  const { state } = useWorkbench();
  const [params, setParams] = useSearchParams();
  const group = params.get('filter') || 'all';
  const [search, setSearch] = useState('');
  const changeGroup = (value: string) => {
    const next = new URLSearchParams(params);
    if (value === 'all') next.delete('filter');
    else next.set('filter', value);
    setParams(next);
    setPage(1);
  };
  const [page, setPage] = useState(1);
  const q = search.trim().toLowerCase();
  const items = run.cases.filter(item => (group === 'all' || groupOf(item) === group) &&
    [item.id, item.repo].join(' ').toLowerCase().includes(q));
  const categories = [['all', '全部'], ['failed', '执行失败'], ['scored', '已评分'], ['answered', '待评分']];
  const options = categories.map(([value, label]) => ({ value, label: label + ' ' +
    (value === 'all' ? run.cases.length : run.cases.filter(row => groupOf(row) === value).length) }));
  if (caseId) return <CaseDetail run={run} caseId={caseId} pending={pending}
    back={() => view()} review={onCase} onLog={onLog} recover={id => onAction('recover', profile, id, false)} />;
  return <RunPanel title={run.suite === 'mcr' ? '轮次与答卷' : '案例与答卷'}>
    <div className="run-toolbar">
      <Segmented options={options} value={group} onChange={changeGroup} />
      <Input.Search allowClear aria-label="案例或仓库" placeholder="案例名称或仓库" enterButton="查询"
        onSearch={value => { setSearch(value); setPage(1); }} />
    </div>
    <Table rowKey="id" size="small" dataSource={items} scroll={{ x: 900 }} pagination={{
      current: Math.min(page, Math.ceil(items.length / 10) || 1), onChange: setPage,
      pageSize: 10, showSizeChanger: false, showTotal: n => '共 ' + n + ' 条',
    }} columns={[
      { title: '案例 / 轮次', dataIndex: 'id', ellipsis: true },
      { title: '仓库', dataIndex: 'repo', ellipsis: true },
      { title: '状态', width: 160, render: (_: unknown, item: Case) => <Status status={caseStatus(item.status, latest, item.id)} /> },
      { title: '检视覆盖', dataIndex: 'review_coverage', render: (v?: string) => v ?? '未提供' },
      { title: '失败 / 跳过原因', render: (_: unknown, item: Case) => <CoverageDetails item={item} /> },
      ...(run.distributed ? [
        { title: '执行实例', dataIndex: 'worker', ellipsis: true, render: (v?: string) => v ?? '—' },
        { title: '执行尝试', dataIndex: 'attempts', width: 78 },
      ] : []),
      { title: '操作', width: 130, render: (_: unknown, item: Case) => <Space direction="vertical" size={2}>
        <Button size="small" type="link" onClick={() => view(item.id)}>查看详情</Button>
        {item.can_query_remote && <Button size="small" type="link" disabled={pending || actionBlocked(state, run, 'recover')}
          onClick={() => onAction('recover', profile, item.id, false)}>继续查询原任务</Button>}
      </Space> },
    ]} />
  </RunPanel>;
}

function CaseDetail({ run, caseId, pending, back, review, onLog, recover }: {
  run: Run; caseId: string; pending: boolean; back: () => void; review: (id: string) => void;
  onLog: () => void; recover: (id: string) => void;
}) {
  const { state } = useWorkbench();
  const item = run.cases.find(c => c.id === caseId);
  return <RunPanel title={item?.id ?? '找不到这个案例'} extra={<Button type="link" onClick={back}>← 返回案例列表</Button>}>
    {item && <div className="run-panel-body run-content-gap">
      <div><Status status={item.status} /></div>
      <RunFields fields={[
        ['仓库', item.repo], ['检视覆盖', item.review_coverage], ['评分', scoreStatus(item)],
        ['执行实例', item.worker], ['执行尝试', item.attempts], ['已记录耗时（秒）', item.elapsed_seconds],
      ]} />
      {item.error && <Alert type="warning" message={item.error} />}
      {!!item.review_details?.length && <CoverageDetails item={item} />}
      <Space>
        <Button type="primary" onClick={() => review(item.id)}>进入案例复核室</Button>
        {item.can_query_remote && <Button disabled={pending || actionBlocked(state, run, 'recover')}
          onClick={() => recover(item.id)}>继续查询原任务</Button>}
        <Button onClick={onLog}>查看执行日志</Button>
      </Space>
    </div>}
  </RunPanel>;
}

function scoreStatus(item: Case) {
  if (item.scored == null) return '未记录';
  return item.scored ? '已计入批次评分' : '未计入批次评分';
}
