import { Alert, Button, Empty, Input, Select, Spin, Table } from 'antd';
import type { TableProps } from 'antd';
import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ErrorAlert, Heading, Status } from '../components/Common';
import { CompareResults } from '../components/RunComparison';
import { useRemote } from '../hooks/useRemote';
import { useWorkbench } from '../context';
import { actions, labels, stamp, suiteName } from '../presentation';
import type { Job } from '../types';
import { BatchTable, CreateBatchButton } from '../features/workbench/BatchTable';
import { BatchPicker } from '../features/workbench/BatchPicker';
import { batchName, chooseUrl, eligible, options, useBatchIndex } from '../features/workbench/data';
import type { Batch } from '../features/workbench/data';
import '../features/workbench/workbench.css';

type Filter = { keyword: string; suite: string; status: string };
const initial: Filter = { keyword: '', suite: '', status: '' };
const has = (search: string, parts: (string | undefined)[]) =>
  parts.join(' ').toLowerCase().includes(search.trim().toLowerCase());
function Filters({
  suites,
  statuses,
  apply,
}: {
  suites?: string[];
  statuses: string[];
  apply: (f: Filter) => void;
}) {
  const { state } = useWorkbench(),
    [draft, setDraft] = useState(initial);
  return (
    <form
      className="wb-filters"
      onSubmit={(e) => {
        e.preventDefault();
        apply(draft);
      }}
    >
      <label>
        {suites ? '搜索批次' : '搜索记录'}{' '}
        <Input
          type="search"
          allowClear
          value={draft.keyword}
          placeholder={suites ? '测评名称、编号或模型' : '批次、任务或阶段'}
          onChange={(e) => setDraft({ ...draft, keyword: e.target.value })}
        />
      </label>
      {suites && (
        <label>
          案例集{' '}
          <Select
            aria-label="案例集"
            value={draft.suite}
            onChange={(suite) => setDraft({ ...draft, suite })}
            options={[
              { value: '', label: '全部案例集' },
              ...options(suites, (s) => suiteName(state, s)),
            ]}
          />
        </label>
      )}
      <label>
        {suites ? '批次状态' : '任务状态'}{' '}
        <Select
          aria-label={suites ? '批次状态' : '任务状态'}
          value={draft.status}
          onChange={(status) => setDraft({ ...draft, status })}
          options={[{ value: '', label: '全部状态' }, ...options(statuses, (s) => labels[s] ?? s)]}
        />
      </label>
      <Button htmlType="submit">查询</Button>
      <Button
        type="link"
        onClick={() => {
          setDraft(initial);
          apply(initial);
        }}
      >
        重置
      </Button>
    </form>
  );
}
function matches(row: Batch, filter: Filter) {
  return (
    (!filter.suite || row.suite === filter.suite) &&
    (!filter.status || row.status === filter.status) &&
    has(filter.keyword, [batchName(row), row.key, row.model])
  );
}
export function Runs() {
  const query = useBatchIndex(),
    [filter, setFilter] = useState(initial),
    [selected, setSelected] = useState<string[]>([]);
  const rows = query.data?.items ?? [];
  const keys = selected.filter((key) => rows.some((r) => r.key === key && eligible(r)));
  const filtered = rows.filter((r) => matches(r, filter));
  return (
    <div className="wb-page">
      <Heading
        title="测评批次"
        description="查看各批次的执行进度、评分结果，也可以选择批次对比。"
        action={<CreateBatchButton />}
      />
      <ErrorAlert error={query.error} />
      <section className="wb-panel">
        <Filters
          suites={rows.map((r) => r.suite)}
          statuses={rows.map((r) => r.status)}
          apply={setFilter}
        />
        <header className="wb-panel-head">
          <h2>批次列表</h2>
          <span>
            共 {filtered.length} 条 · 已选 {keys.length} 个批次
          </span>
          <div className="wb-actions">
            {!!keys.length && (
              <Button type="link" onClick={() => setSelected([])}>
                清空
              </Button>
            )}
            {keys.length >= 2 ? (
              <Link className="ant-btn ant-btn-default" to={chooseUrl(keys)}>
                对比批次（{keys.length}）
              </Link>
            ) : (
              <Button disabled>对比批次</Button>
            )}
          </div>
        </header>
        <BatchTable
          key={JSON.stringify(filter)}
          rows={filtered}
          loading={!query.data && !query.error}
          selection={{ keys, change: setSelected }}
        />
      </section>
    </div>
  );
}
type TaskEntry = Job & { display_name?: string };
function matchesJob(j: TaskEntry, filter: Filter) {
  return (
    (!filter.status || j.status === filter.status) &&
    has(filter.keyword, [
      j.key,
      j.display_name,
      j.id,
      j.action,
      actions[j.action],
      j.step,
      j.message,
    ])
  );
}
export function Jobs() {
  const { state, openRun, openExperiment } = useWorkbench(),
    [filter, setFilter] = useState(initial);
  const query = useRemote<{ items: TaskEntry[] }>('/api/workbench/jobs', 12000);
  const rows = query.data?.items ?? [],
    filtered = rows.filter((j) => matchesJob(j, filter));
  const show = (j: Job) =>
    state.comparisons.some((c) => c.key === j.key) || j.action === 'comparison'
      ? openExperiment(j.key)
      : openRun(j.key, j.id, 'log');
  const columns: TableProps<TaskEntry>['columns'] = [
    {
      title: '任务 / 批次',
      key: 'task',
      render: (_, j) => (
        <div className="wb-row-title">
          <strong>{actions[j.action] ?? j.action}</strong>
          <Button type="link" onClick={() => show(j)}>
            {j.display_name || j.key}
          </Button>
        </div>
      ),
    },
    { title: '执行阶段', dataIndex: 'step', render: (v) => v || '—' },
    { title: '任务状态', dataIndex: 'status', render: (s) => <Status status={s} /> },
    { title: '最近消息', dataIndex: 'message', render: (v) => v || '—' },
    { title: '记录时间', dataIndex: 'created_at', render: stamp },
    {
      title: '操作',
      key: 'view',
      render: (_, j) => (
        <Button type="link" onClick={() => show(j)}>
          查看日志
        </Button>
      ),
    },
  ];
  return (
    <div className="wb-page">
      <Heading
        title="执行记录"
        description="按任务追踪检视、评分与报告生成，进入日志查看具体进度。"
      />
      <ErrorAlert error={query.error} />
      <section className="wb-panel">
        <Filters statuses={rows.map((j) => j.status)} apply={setFilter} />
        <header className="wb-panel-head">
          <h2>任务记录</h2>
          <span>共 {filtered.length} 条</span>
        </header>
        <Table
          key={JSON.stringify(filter)}
          className="wb-table"
          size="middle"
          rowKey="id"
          dataSource={filtered}
          columns={columns}
          loading={!query.data && !query.error}
          pagination={{ pageSize: 10, hideOnSinglePage: true, showSizeChanger: false }}
          locale={{ emptyText: '没有匹配的任务' }}
        />
      </section>
    </div>
  );
}
export function ComparePage() {
  const index = useBatchIndex(),
    [params, setParams] = useSearchParams(),
    [picking, setPicking] = useState(false);
  const keys = useMemo(() => [...new Set(params.getAll('key'))], [params]);
  const candidates = index.data?.items.filter(eligible) ?? [];
  const invalid =
    keys.length > 6 || (index.data && keys.some((k) => !candidates.some((r) => r.key === k)));
  return (
    <div className="wb-page">
      <Heading
        title="批次对比"
        description="并排查看各批次已发布的成绩，先核对案例集、评分方式和裁判。"
        action={
          <Button type="primary" disabled={!candidates.length} onClick={() => setPicking(true)}>
            选择批次
          </Button>
        }
      />
      <ErrorAlert error={index.error} />
      {invalid && <Alert type="warning" message="所选批次不存在或缺少评分结果，请重新选择。" />}
      {!index.data && !index.error && <Spin />}
      {index.data &&
        !invalid &&
        (keys.length >= 2 ? (
          <CompareResults keys={keys} />
        ) : (
          <section className="wb-panel">
            <header className="wb-panel-head">
              <h2>选择比较对象</h2>
            </header>
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={
                candidates.length < 2
                  ? '至少需要两个已有评分结果的批次。'
                  : '选择 2–6 个已有评分结果的批次，核对方案、样本与成绩。'
              }
            />
          </section>
        ))}
      {picking && (
        <BatchPicker
          groups={[candidates]}
          initial={keys.filter((k) => candidates.some((r) => r.key === k))}
          close={() => setPicking(false)}
          apply={(chosen) => {
            setParams(new URLSearchParams(chosen.map((k) => ['key', k])));
            setPicking(false);
          }}
        />
      )}
    </div>
  );
}
