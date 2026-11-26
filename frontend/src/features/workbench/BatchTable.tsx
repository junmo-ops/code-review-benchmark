import { Button, Table } from 'antd';
import dayjs from 'dayjs';
import type { TableProps } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { useWorkbench } from '../../context';
import { canSubmit, suiteName } from '../../presentation';
import { Status } from '../../components/Common';
import { batchName, eligible, evaluatorName, samples, scheme, unit } from './data';
import type { Batch } from './data';

export function CreateBatchButton() {
  const { state, importBusy, newRun } = useWorkbench();
  return (
    <Button
      type="primary"
      icon={<PlusOutlined />}
      disabled={!canSubmit(state) || importBusy}
      onClick={() => newRun()}
    >
      新建测评
    </Button>
  );
}

function RowTitle({ main, sub }: { main: string; sub?: string }) {
  return (
    <div className="wb-row-title">
      <span>{main}</span>
      {sub && <small title={sub}>{sub}</small>}
    </div>
  );
}

function result(row: Batch) {
  const m = row.metrics;
  if (Number.isFinite(m?.test_pass_rate))
    return (m!.test_pass_rate! * 100).toFixed(0) + '% 测试通过率';
  if (Number.isFinite(m?.f1)) return m!.f1!.toFixed(2) + ' F1';
  if (Number.isFinite(m?.state_accuracy)) return m!.state_accuracy!.toFixed(2) + ' 状态准确率';
  return '—';
}

export function BatchTable({
  rows,
  loading,
  selection,
}: {
  rows: Batch[];
  loading?: boolean;
  selection?: { keys: string[]; change: (keys: string[]) => void };
}) {
  const { state, openRun } = useWorkbench();
  const columns: TableProps<Batch>['columns'] = [
    {
      title: selection ? '测评名称 / 编号' : '批次名称',
      key: 'name',
      render: (_, r) =>
        selection ? (
          <div className="wb-row-title">
            <Button type="link" onClick={() => openRun(r.key)}>
              {batchName(r)}
            </Button>
            <small>{r.key}</small>
          </div>
        ) : (
          <span title={batchName(r)}>{batchName(r)}</span>
        ),
    },
    ...(!selection ? [{ title: '批次编号', dataIndex: 'key', className: 'wb-id' }] : []),
    {
      title: '被测方案',
      key: 'tool',
      render: (_, r) => <RowTitle main={scheme(r)} sub={selection ? r.model : undefined} />,
    },
    {
      title: '案例集 / 评分方法',
      key: 'suite',
      render: (_, r) =>
        selection ? (
          <RowTitle main={suiteName(state, r.suite)} sub={evaluatorName(r)} />
        ) : (
          suiteName(state, r.suite) + ' / ' + evaluatorName(r)
        ),
    },
    { title: '已评 / 计划', key: 'sample', render: (_, r) => samples(r) + ' ' + unit(r) },
    ...(selection
      ? [{ title: '结果', key: 'result', render: (_: unknown, r: Batch) => result(r) }]
      : []),
    { title: '状态', dataIndex: 'status', render: (s: string) => <Status status={s} /> },
    {
      title: '创建日期',
      dataIndex: 'created',
      render: (d?: string) => (d ? dayjs(d).format('YYYY-MM-DD') : '—'),
    },
    {
      title: '操作',
      key: 'view',
      render: (_, r) => (
        <Button type="link" onClick={() => openRun(r.key)}>
          查看
        </Button>
      ),
    },
  ];
  const rowSelection: TableProps<Batch>['rowSelection'] = selection && {
    selectedRowKeys: selection.keys,
    onChange: (keys) => selection.change(keys.map(String)),
    preserveSelectedRowKeys: true,
    hideSelectAll: true,
    getCheckboxProps: (row) => ({
      disabled: !eligible(row) || (!selection.keys.includes(row.key) && selection.keys.length >= 6),
      'aria-label': '选择 ' + batchName(row),
    }),
  };
  return (
    <Table
      rowKey="key"
      size="middle"
      className="wb-table"
      rowSelection={rowSelection}
      dataSource={rows}
      columns={
        selection
          ? columns
          : columns.map((column, i) => ({
              ...column,
              ellipsis: true,
              width: ['14%', '13%', '16%', '20%', '10%', '11%', '10%', '6%'][i],
            }))
      }
      loading={loading}
      scroll={{ x: 980 }}
      locale={{ emptyText: '没有匹配的批次' }}
      pagination={{
        pageSize: 10,
        hideOnSinglePage: true,
        showSizeChanger: false,
        showTotal: (t) => '共 ' + t + ' 条',
      }}
    />
  );
}
