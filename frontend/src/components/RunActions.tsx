import { Alert, App, Button, Collapse, Form, Select, Space, Switch } from 'antd';
import { useId, useState } from 'react';
import { useWorkbench } from '../context';
import { actionBlocked, actionLabel, judgeChoices, labels, runStages } from '../presentation';
import { api } from '../api';
import { useConfirmAction } from '../hooks/useConfirmAction';
import { useRequestScope } from '../hooks/useRequestScope';
import type { Run } from '../types';

export function ActionControls({
  run,
  onAction,
  pending,
  profile,
  setProfile,
}: {
  run: Run;
  onAction: (action: string, profile: string, task: string, retry: boolean) => void;
  pending: boolean;
  profile: string;
  setProfile: (value: string) => void;
}) {
  const { state } = useWorkbench();
  const controlId = useId();
  const [task, setTask] = useState(''),
    [retry, setRetry] = useState(false);
  const profiles = state.profiles.filter((p) => !p.internal || p.id === profile);
  return (
    <Collapse
      className="section-gap"
      items={[
        {
          key: 'actions',
          label: '分步执行、恢复与导出',
          children: (
            <>
              <Form layout="vertical">
                <Form.Item label="运行配置（需与批次模型一致）" htmlFor={controlId + "-profile"}>
                  <Select
                    id={controlId + "-profile"}
                    value={profile}
                    onChange={setProfile}
                    disabled={state.profiles.find((p) => p.id === profile)?.internal}
                    options={profiles.map((p) => ({
                      value: p.id,
                      label: `${p.label} · ${p.review_model}`,
                    }))}
                  />
                </Form.Item>
                {run.suite !== 'ccrab' && (
                  <>
                    <Form.Item label="执行范围" htmlFor={controlId + "-scope"}>
                      <Select
                        id={controlId + "-scope"}
                        value={task}
                        onChange={setTask}
                        options={[
                          { value: '', label: '全部案例 / 轮次' },
                          ...run.cases.map((c) => ({
                            value: c.id,
                            label: `${c.id} · ${labels[c.status] ?? c.status}`,
                          })),
                        ]}
                      />
                    </Form.Item>
                    {!['server_agent', 'dsh_skill'].includes(run.reviewer) && (
                      <Form.Item label="允许重跑所选未完成案例（可能产生费用）" htmlFor={controlId + "-retry"}>
                        <Switch id={controlId + "-retry"} checked={retry} onChange={setRetry} />
                      </Form.Item>
                    )}
                  </>
                )}
              </Form>
              <Space wrap>
                {runStages(run).map((action) => (
                  <Button
                    key={action}
                    disabled={pending || actionBlocked(state, run, action) || (run.distributed && action === 'recover' && !task)}
                    onClick={() => onAction(action, profile, run.distributed && action !== 'recover' ? '' : task, retry)}
                  >
                    {actionLabel(action, run)}
                  </Button>
                ))}
              </Space>
            </>
          ),
        },
      ]}
    />
  );
}
export function SavedAnswerScoreControls({ run, pending, onScore }: {
  run: Run;
  pending: boolean;
  onScore: (judge: string, separate: boolean) => void;
}) {
  const { state } = useWorkbench();
  const controlId = useId();
  const [selected, setSelected] = useState<string>();
  const choices = judgeChoices(state);
  const judge = selected ?? choices.find((choice) => choice.model === run.judge_model)?.value;
  if (run.rescore_blocked_reason) return <Alert type="info" message={run.rescore_blocked_reason} />;
  if (!choices.length) return <Alert type="info" message="请先在模型配置中添加可用的裁判模型。" />;
  return (
    <Space wrap className="section-gap">
      <label htmlFor={controlId}>裁判模型</label>
      <Select id={controlId} options={choices} value={judge} onChange={setSelected}
        placeholder="选择裁判模型" style={{ minWidth: 240 }} />
      <Button type="primary" loading={pending} disabled={!judge || actionBlocked(state, run, 'rescore')}
        onClick={() => { if (judge) onScore(judge, false); }}>
        {actionLabel('rescore', run)}
      </Button>
      <Button disabled={pending || !judge || actionBlocked(state, run, 'rescore')}
        onClick={() => { if (judge) onScore(judge, true); }}>另存为对比批次</Button>
    </Space>
  );
}

export function DeleteRunButton({ record, disabled, onDeleted }: { record: Run; disabled: boolean; onDeleted: () => void }) {
  const { state, refresh } = useWorkbench();
  const { message } = App.useApp();
  const confirm = useConfirmAction();
  const requestScope = useRequestScope(record.key);
  const revision = record.delete_revision;
  if (state.access_role !== 'operator' || !revision) return null;
  const remove = () => confirm({
    title: `删除「${record.display_name || record.name}」？`,
    content: record.cluster_status === 'archived'
      ? '删除后，这条历史测评的报告和答卷将无法从平台查看。原有单实例备份会继续保留。'
      : '删除后，这次测评的答卷、报告和执行记录将无法从平台查看。符合条件的文件可以通过工具箱的 COS 空间整理清理。',
    action: async () => {
      const current = requestScope();
      await api('/api/run', { key: record.key, revision, confirmed: true }, 'DELETE');
      if (current()) onDeleted();
      void refresh();
      void message.success('测评已删除');
    },
  });
  return <Button danger disabled={disabled} onClick={remove}>删除测评</Button>;
}

