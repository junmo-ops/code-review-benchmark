import { Switch, Table, Tag } from 'antd';
import { api } from '../api';
import { ErrorAlert, Heading } from '../components/Common';
import { useWorkbench } from '../context';
import { useAction } from '../hooks/useAction';

export function Reviewers() {
  const { state, refresh } = useWorkbench();
  const { busy, error, run } = useAction();
  const suites = new Map(state.catalog.map(suite => [suite.id, suite.name]));
  return <>
    <Heading title="测评工具" description="启用的工具可在新建测评时选择。停用后，已有批次仍可查看和评分。" />
    <ErrorAlert error={error} />
    <Table rowKey="id" dataSource={state.reviewer_tools} pagination={false} columns={[
      { title: '被测工具', dataIndex: 'label' },
      { title: '适用案例集', render: (_, row) => row.suites.map(id => <Tag key={id}>{suites.get(id) ?? id}</Tag>) },
      { title: '新建测评可用', width: 160, render: (_, row) => <Switch
        aria-label={row.label} checkedChildren="启用" unCheckedChildren="停用" checked={row.enabled}
        disabled={busy || state.access_role === 'viewer'} onChange={enabled => void run(async () => {
          await api('/api/reviewers/' + row.id, { enabled }, 'PUT');
          await refresh();
        })} /> },
    ]} />
  </>;
}
