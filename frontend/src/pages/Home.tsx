import { useMemo, useState } from 'react';
import dayjs from 'dayjs';
import 'dayjs/locale/zh-cn';
import { Link } from 'react-router-dom';
import { App, Button, DatePicker, Descriptions, Empty, Modal, Segmented, Select, Spin } from 'antd';
import {
  AppstoreOutlined,
  CheckOutlined,
  FileTextOutlined,
  PlayCircleOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import { useWorkbench } from '../context';
import { useAppearance } from '../theme';
import { ErrorAlert } from '../components/Common';
import { labels, suiteName } from '../presentation';
import { BatchTable, CreateBatchButton } from '../features/workbench/BatchTable';
import { BatchPicker } from '../features/workbench/BatchPicker';
import {
  actionable,
  batchName,
  chooseGroup,
  common,
  evaluatorName,
  groupsOf,
  metricNames,
  metricValue,
  options,
  running,
  samples,
  scheme,
  toolName,
  useBatchIndex,
} from '../features/workbench/data';
import type { Batch, Metric } from '../features/workbench/data';
import '../features/workbench/workbench.css';

function day(date: Date) {
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, '0'),
    String(date.getDate()).padStart(2, '0'),
  ].join('-');
}
function lastWeek() {
  const end = new Date(),
    start = new Date(end);
  start.setDate(start.getDate() - 6);
  return { from: day(start), to: day(end) };
}
function ScopeHeader({ range }: { range: ReturnType<typeof lastWeek> }) {
  return (
    <header className="wb-hero">
      <div>
        <h1>测评总览</h1>
        <p>
          {range.from.replaceAll('-', '.')} — {range.to.replaceAll('-', '.')} · 按批次创建日期统计
        </p>
      </div>
      <div className="wb-illustration" aria-hidden="true">
        <i />
        <div>
          <span />
          <section>
            <b />
            <b />
            <b />
            <b />
          </section>
        </div>
        <CheckOutlined />
      </div>
    </header>
  );
}
function DateScope({
  range,
  apply,
}: {
  range: ReturnType<typeof lastWeek>;
  apply: (v: ReturnType<typeof lastWeek>) => void;
}) {
  const [draft, setDraft] = useState(range);
  return (
    <form
      className="wb-date wb-panel"
      onSubmit={(e) => {
        e.preventDefault();
        apply(draft);
      }}
    >
      <strong>统计范围</strong>
      <DatePicker.RangePicker
        aria-label="统计范围"
        format="YYYY/MM/DD"
        allowClear={false}
        value={[dayjs(draft.from).locale('zh-cn'), dayjs(draft.to).locale('zh-cn')]}
        placeholder={['开始日期', '结束日期']}
        onChange={(dates) => {
          if (dates?.[0] && dates[1])
            setDraft({ from: dates[0].format('YYYY-MM-DD'), to: dates[1].format('YYYY-MM-DD') });
        }}
      />
      <Button htmlType="submit" type="primary">
        查询
      </Button>
      <Button
        type="link"
        onClick={() => {
          const r = lastWeek();
          setDraft(r);
          apply(r);
        }}
      >
        重置
      </Button>
    </form>
  );
}
function Counts({ rows, ready }: { rows: Batch[]; ready: boolean }) {
  const metrics = [
    { name: '测评批次', value: rows.length, icon: <FileTextOutlined /> },
    {
      name: '被测工具',
      value: new Set(rows.map((r) => r.reviewer)).size,
      icon: <AppstoreOutlined />,
    },
    { name: '运行中批次', value: rows.filter(running).length, icon: <PlayCircleOutlined /> },
    { name: '待处理批次', value: rows.filter(actionable).length, icon: <WarningOutlined /> },
  ];
  return (
    <div className="wb-stats wb-panel" aria-label="测评概况">
      {metrics.map((m, i) => (
        <div key={m.name}>
          {m.icon}
          {i === 3 ? (
            <button
              onClick={() =>
                document.getElementById('wb-inbox')?.scrollIntoView({ block: 'center' })
              }
            >
              {m.name}
            </button>
          ) : (
            <span>{m.name}</span>
          )}
          <strong>{ready ? m.value : '—'}</strong>
        </div>
      ))}
    </div>
  );
}
function Chart({
  rows,
  metric,
  change,
  conditions,
}: {
  rows: Batch[];
  metric: Metric;
  change: (k: Metric) => void;
  conditions: () => void;
}) {
  const { state, openRun } = useWorkbench();
  const keys = common(rows),
    key = keys.includes(metric) ? metric : keys[0];
  if (rows.length < 2 || !key)
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description="当前日期内没有两份可核对案例范围、评分方法和裁判的批次成绩。"
      />
    );
  return (
    <div className="wb-chart">
      <div className="wb-chart-scope">
        <span>
          {suiteName(state, rows[0].suite)} · {evaluatorName(rows[0])}
        </span>
        <Segmented
          value={key}
          size="small"
          onChange={change}
          options={keys.map((k) => ({ value: k, label: metricNames[k] }))}
        />
      </div>
      <div className="wb-chart-row wb-axis">
        <span>批次 / 被测方案</span>
        <span>
          0 <i>1</i>
        </span>
        <span>得分</span>
        <span>已评 / 计划</span>
      </div>
      {rows.map((r) => (
        <div key={r.key} className="wb-chart-row">
          <div className="wb-row-title">
            <Button type="link" title={r.key} onClick={() => openRun(r.key)}>
              {batchName(r) || r.key}
            </Button>
            <small title={scheme(r)}>{scheme(r)}</small>
          </div>
          <div className="wb-rail">
            <i style={{ width: Math.min(100, Math.max(0, metricValue(r, key)! * 100)) + '%' }} />
          </div>
          <b>{metricValue(r, key)!.toFixed(2)}</b>
          <span className={r.scored_cases === r.total ? 'wb-sample' : 'wb-sample wb-partial'}>
            {samples(r)}
          </span>
        </div>
      ))}
      <footer>
        分数按各批次已评分案例计算，样本可能不同。
        <Button type="link" onClick={conditions}>
          对比条件 →
        </Button>
      </footer>
    </div>
  );
}
function ChartPanel({ rows }: { rows: Batch[] }) {
  const { state } = useWorkbench();
  const { message } = App.useApp();
  const groups = useMemo(() => groupsOf(rows), [rows]);
  const [manual, setManual] = useState<string[]>([]),
    [metric, setMetric] = useState<Metric>('f1');
  const [popup, setPopup] = useState<'' | 'choose' | 'conditions'>('');
  const chosen =
    groups
      .map((group) => group.filter((r) => manual.includes(r.key)))
      .find((matches) => matches.length === manual.length) ?? [];
  const list =
    chosen.length === manual.length && chosen.length >= 2 && common(chosen).length
      ? chosen
      : chooseGroup(groups);
  const head = list[0];
  return (
    <article className="wb-panel">
      <header className="wb-panel-head">
        <h2>方案效果对比</h2>
        <Button className="wb-choose" disabled={!groups.length} onClick={() => setPopup('choose')}>
          选择批次{list.length > 0 && <span>{list.length}</span>}
        </Button>
      </header>
      <Chart
        rows={list}
        metric={metric}
        change={setMetric}
        conditions={() => setPopup('conditions')}
      />
      {popup === 'choose' && (
        <BatchPicker
          grouped
          groups={groups}
          initial={list.map((r) => r.key)}
          apply={(keys) => {
            const same = keys.length === list.length && list.every((row) => keys.includes(row.key));
            setManual(keys);
            setPopup('');
            if (same) message.info(`首页已在对比所选的 ${keys.length} 个批次`);
            else message.success(`对比图已更新，当前显示 ${keys.length} 个批次`);
          }}
          close={() => setPopup('')}
        />
      )}
      {popup === 'conditions' && head && (
        <Modal
          open
          title="对比条件"
          onCancel={() => setPopup('')}
          footer={<Button onClick={() => setPopup('')}>关闭</Button>}
        >
          <Descriptions
            size="small"
            column={1}
            items={[
              { key: 'suite', label: '案例集', children: suiteName(state, head.suite) },
              { key: 'evaluator', label: '评分方法', children: evaluatorName(head) },
              { key: 'judge', label: '裁判', children: head.judge_model },
              {
                key: 'scope',
                label: '计划案例集合',
                children: head.total + ' 个 · ' + head.case_set_digest?.slice(0, 12),
              },
              {
                key: 'dataset',
                label: '冻结案例集校验值',
                children: head.dataset_sha256 || '历史批次未记录，仅核对计划案例编号集合',
              },
              ...list.map((r) => ({
                key: r.key,
                label: batchName(r),
                children: scheme(r) + ' · ' + (r.model || '未记录') + ' · 已评 ' + samples(r),
              })),
            ]}
          />
          <p className="muted">案例范围、检视模型及工具配置可能不同。</p>
        </Modal>
      )}
    </article>
  );
}
function Inbox({ rows }: { rows: Batch[] }) {
  const todo = rows.filter(actionable);
  return (
    <article id="wb-inbox" className="wb-panel">
      <header className="wb-panel-head">
        <h2>待处理批次</h2>
        <span>{todo.length} 个批次</span>
      </header>
      <div className="wb-inbox">
        {todo.map((r) => (
          <div key={r.key} className="wb-todo">
            <div>
              <span className={r.retry_failed ? 'wb-failed' : 'wb-interrupted'}>
                {r.retry_failed ? '执行失败' : '评分中断'}
              </span>
              <b>{scheme(r)}</b>
              <small>{r.key}</small>
            </div>
            <p>
              {[
                r.retry_failed && r.retry_failed.count + ' 个案例执行失败，可重试',
                r.can_resume_score && '评分中断，可从已保存的进度继续',
              ]
                .filter(Boolean)
                .join('；')}
            </p>
            <Link
              to={
                '/runs/detail?' +
                new URLSearchParams({
                  run: r.key,
                  tab: r.retry_failed ? 'cases' : 'score',
                  ...(r.retry_failed && { filter: 'failed' }),
                }).toString()
              }
            >
              {r.retry_failed ? '查看失败案例' : '查看评分进度'} →
            </Link>
          </div>
        ))}
        {!todo.length && (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="当前范围内没有可重试或续评的批次。"
          />
        )}
      </div>
    </article>
  );
}
function RecentRuns({ rows }: { rows: Batch[] }) {
  const [tool, setTool] = useState(''),
    [status, setStatus] = useState('');
  const data = rows.filter(
    (r) => (!tool || toolName(r) === tool) && (!status || r.status === status),
  );
  return (
    <article className="wb-panel">
      <header className="wb-panel-head">
        <h2>测评批次</h2>
        <span>共 {data.length} 条</span>
        <div className="wb-actions">
          <Link to="/runs">全部批次 →</Link>
          <CreateBatchButton />
        </div>
      </header>
      <div className="wb-filters">
        <label>
          被测工具{' '}
          <Select
            aria-label="被测工具"
            value={tool}
            onChange={setTool}
            options={[{ value: '', label: '全部工具' }, ...options(rows.map(toolName))]}
          />
        </label>
        <label>
          执行状态{' '}
          <Select
            aria-label="执行状态"
            value={status}
            onChange={setStatus}
            options={[
              { value: '', label: '全部状态' },
              ...options(
                rows.map((r) => r.status),
                (s) => labels[s] ?? s,
              ),
            ]}
          />
        </label>
        <Button
          type="link"
          disabled={!tool && !status}
          onClick={() => {
            setTool('');
            setStatus('');
          }}
        >
          重置
        </Button>
      </div>
      <BatchTable rows={data} />
    </article>
  );
}
export function Home() {
  const { dark } = useAppearance();
  const query = useBatchIndex(),
    [range, setRange] = useState(lastWeek);
  const rows = useMemo(
    () =>
      (query.data?.items ?? []).filter((r) => {
        if (!r.created) return false;
        const d = day(new Date(r.created));
        return d >= range.from && d <= range.to;
      }),
    [range, query.data],
  );
  const rangeKey = range.from + '/' + range.to;
  return (
    <div className={dark ? 'wb-home wb-dark' : 'wb-home'}>
      <ScopeHeader range={range} />
      <DateScope range={range} apply={setRange} />
      <ErrorAlert error={query.error} />
      <Counts rows={rows} ready={!!query.data} />
      {query.data ? (
        <>
          <div className="wb-panels">
            <ChartPanel key={rangeKey} rows={rows} />
            <Inbox rows={rows} />
          </div>
          <RecentRuns key={rangeKey} rows={rows} />
        </>
      ) : (
        !query.error && (
          <div className="wb-busy">
            <Spin />
          </div>
        )
      )}
    </div>
  );
}
