import { Alert, Button, Spin, Table } from 'antd';
import type { ReactNode } from 'react';
import { useRemote } from '../hooks/useRemote';
import { useWorkbench } from '../context';
import { suiteName } from '../presentation';
import { ErrorAlert } from './Common';
import { metricNames, metricValue, scheme, evaluatorName } from '../features/workbench/data';
import type { Batch, Metric } from '../features/workbench/data';
import { inferenceText } from './InferenceFields';
import type { Run } from '../types';

interface Item {
  run: Run;
  usage: {
    seconds: number | null;
    tokens: number | null;
    seconds_coverage: number;
    tokens_coverage: number;
  };
}
interface Reply {
  items: Item[];
  warnings: string[];
}
type Row = { label: string; value: (item: Item) => ReactNode };
const fmt = (n: number | null) =>
  n === null ? '未记录' : n.toLocaleString('zh-CN', { maximumFractionDigits: 1 });
const asBatch = (run: Run): Batch => ({ ...run, scored_cases: run.scored_cases ?? null });
function scoreCount(run: Run) {
  if (run.scored_cases != null) return run.scored_cases;
  if (run.suite === 'ccrab' && run.metrics?.test_pass_rate != null) return 1;
  return '未知';
}
function Matrix({ name, items, rows }: { name: string; items: Item[]; rows: Row[] }) {
  return (
    <section className="wb-panel wb-matrix">
      <header className="wb-panel-head">
        <h2>{name}</h2>
      </header>
      <Table
        rowKey="label"
        size="small"
        pagination={false}
        dataSource={rows}
        scroll={{ x: 170 + items.length * 210 }}
        columns={[
          { title: '比较项', dataIndex: 'label', width: 170, fixed: 'left' },
          ...items.map((i) => ({
            title: i.run.display_name || i.run.name,
            key: i.run.key,
            render: (_: unknown, r: Row) => r.value(i),
          })),
        ]}
      />
    </section>
  );
}
function Conditions({ items }: { items: Item[] }) {
  const { state, openRun } = useWorkbench();
  return (
    <Matrix
      name="方案和样本"
      items={items}
      rows={[
        {
          label: '批次编号',
          value: ({ run }) => (
            <Button type="link" onClick={() => openRun(run.key, undefined, 'report')}>
              {run.key}
            </Button>
          ),
        },
        { label: '被测方案', value: ({ run }) => scheme(asBatch(run)) },
        {
          label: '案例集 / 评分方式',
          value: ({ run }) => suiteName(state, run.suite) + ' / ' + evaluatorName(asBatch(run)),
        },
        { label: '裁判', value: ({ run }) => run.judge_model || '未记录' },
        { label: '检视推理参数', value: ({ run }) => inferenceText(run.review_parameters) || '未记录' },
        { label: 'AACR 原始判定协议', value: ({ run }) => run.score_protocol || '—' },
        { label: '已评分 / 计划', value: ({ run }) => scoreCount(run) + ' / ' + run.total },
      ]}
    />
  );
}
const usageRows: Row[] = [
  { label: '检视模型', value: ({ run }) => run.model },
  {
    label: '测评目的',
    value: ({ run }) =>
      (({ quality: '检视质量', stability: '运行稳定性' }) as Record<string, string>)[
        run.evaluation?.mode ?? ''
      ] ?? '历史未记录',
  },
  {
    label: '首次完整答卷 / 已观察',
    value: ({ run }) =>
      run.evaluation
        ? run.evaluation.first_succeeded + ' / ' + run.evaluation.first_observed
        : '未记录',
  },
  { label: '后续执行 / 查询', value: ({ run }) => run.evaluation?.platform_followups ?? '未记录' },
  {
    label: '累计检视耗时（秒）',
    value: ({ run, usage }) =>
      fmt(usage.seconds) + ' · 覆盖 ' + usage.seconds_coverage + '/' + run.total,
  },
  {
    label: '已记录的检视 Token',
    value: ({ run, usage }) =>
      fmt(usage.tokens) + ' · 覆盖 ' + usage.tokens_coverage + '/' + run.total,
  },
];
export function CompareResults({ keys }: { keys: string[] }) {
  const params = new URLSearchParams(keys.map((key) => ['key', key]));
  const query = useRemote<Reply>('/api/run-comparison?' + params.toString());
  if (!query.data) return query.error ? <ErrorAlert error={query.error} /> : <Spin />;
  const { items, warnings } = query.data;
  const metrics = (Object.keys(metricNames) as Metric[]).filter((k) =>
    items.some(({ run }) => Number.isFinite(metricValue(run, k))),
  );
  return (
    <div className="wb-comparison">
      <Alert
        type={warnings.length > 1 ? 'warning' : 'info'}
        showIcon
        message="各批次使用各自已评分的样本，已评数量相同也可能对应不同案例。"
        description={
          warnings.length > 0 && (
            <details>
              <summary>查看对比条件</summary>
              {warnings.map((w) => (
                <div key={w}>{w}</div>
              ))}
            </details>
          )
        }
      />
      <Conditions items={items} />
      <Matrix
        name="成绩"
        items={items}
        rows={metrics.map((k) => ({
          label: metricNames[k],
          value: ({ run }) => <strong>{metricValue(run, k)?.toFixed(2) ?? '未记录'}</strong>,
        }))}
      />
      <Matrix name="执行与用量" items={items} rows={usageRows} />
      <p className="muted">
        耗时为已记录案例之和。请同时核对覆盖数量，历史批次可能缺少部分请求用量。
      </p>
    </div>
  );
}
