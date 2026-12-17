import { useState } from 'react';
import { Empty, Input, Segmented } from 'antd';
import { taskName, statusName, tone } from './logData';
import type { LogTask } from './logData';

type Props = { tasks: LogTask[]; selected: string; choose: (id: string) => void };

export function LogNavigator({ tasks, selected, choose }: Props) {
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const cases = tasks.filter(t => t.stage === 'case');
  const failures = cases.filter(t => tone(t.status) === 'error').length;
  const running = cases.filter(t => t.status === 'running').length;
  const visible = tasks.filter(t => (filter === 'all' || (t.stage === 'case' && tone(t.status) === filter)) &&
    taskName(t).toLowerCase().includes(query.trim().toLowerCase()));
  return <aside className="log-navigator" aria-label="案例日志导航">
    <Input allowClear aria-label="查找案例" placeholder="查找案例或阶段" value={query} onChange={e => setQuery(e.target.value)} />
    <Segmented size="small" block value={filter} onChange={setFilter} options={[
      { label: '全部 ' + cases.length, value: 'all' },
      { label: '运行中 ' + running, value: 'processing' },
      { label: '失败 ' + failures, value: 'error' },
    ]} />
    <button type="button" aria-pressed={!selected} onClick={() => choose('')}>全部执行日志</button>
    <div className="log-task-list">
      {visible.map(t => <button type="button" key={t.task_id} aria-pressed={selected === t.task_id}
        title={taskName(t)} onClick={() => choose(t.task_id)}>
        <span>{taskName(t)}</span>
        <small className={'bench-status bench-status-' + tone(t.status)}>{statusName(t.status)}</small>
      </button>)}
      {!visible.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="没有匹配的案例" />}
    </div>
  </aside>;
}
