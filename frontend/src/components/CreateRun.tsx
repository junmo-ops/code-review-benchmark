import { Alert, Button, Form, Input, Select, Typography } from 'antd';
import { useEffect, useRef } from 'react';
import { submitCreation } from '../creation';
import { useWorkbench } from '../context';
import { availableProfiles, judgeChoices } from '../presentation';
import { useAction } from '../hooks/useAction';
import { useRemote } from '../hooks/useRemote';
import { useRequestScope } from '../hooks/useRequestScope';
import { ErrorAlert, Heading } from './Common';
import type { Dataset, Snapshot } from '../types';
import { RunFields, RunPanel } from './RunSurface';
import { defaults, evaluators, ready, reviewers, skillMode, type Values } from './createOptions';
import { Advanced, EvaluationMode, SkillSelection } from './CreateFields';

import { query } from '../api';
import { InferenceFields, inferenceText, tunable } from './InferenceFields';

type Draft = { source: string; values: Partial<Values> };
type Props = { selection?: { suite?: string; dataset?: string }; close: () => void };
export function CreateRun({ copyFrom, ...props }: Props & { copyFrom?: string }) {
  const draft = useRemote<Draft>(copyFrom ? query('/api/run-copy', { key: copyFrom }) : undefined);
  if (copyFrom && !draft.data) return <div className="run-create-page">
    <Button onClick={props.close}>返回批次列表</Button>
    {draft.error ? <ErrorAlert error={draft.error} /> : '正在读取原批次配置…'}
  </div>;
  return <CreateForm {...props} draft={draft.data} />;
}

function modelFor(state: Snapshot, profile?: string) {
  return state.profiles.find(p => p.id === profile)?.review_model ?? '';
}

function CreateForm({
  draft,
  selection = {},
  close,
}: {
  draft?: Draft;
  selection?: { suite?: string; dataset?: string };
  close: () => void;
}) {
  const { state, refresh, openRun, importBusy } = useWorkbench();
  const [form] = Form.useForm<Values>();
  const values = Form.useWatch([], form) ?? {};
  const { run, busy, error, clear } = useAction();
  const initialized = useRef<string | undefined>(undefined);
  const { suite: suiteId, dataset: datasetId } = selection;
  const selectionKey = JSON.stringify([suiteId, datasetId]);
  const ownRequest = useRequestScope(selectionKey);
  useEffect(() => {
    if (initialized.current === selectionKey) return;
    initialized.current = selectionKey;
    form.resetFields();
    const source = draft?.values;
    form.setFieldsValue({ ...defaults(state, source?.suite ?? suiteId, datasetId), ...source });
    clear();
  }, [selectionKey, suiteId, datasetId, form, state, clear, draft]);
  const suite = state.catalog.find((s) => s.id === values.suite),
    dataset = suite?.datasets.find((d) => d.id === values.dataset);
  const submit = (start: boolean) =>
    run(async () => {
      const current = ownRequest();
      const data = await form.validateFields();
      const key = ['mcr', 'ccrab'].includes(data.suite) ? data.suite + '/' + data.name : data.name;
      const result = await submitCreation('/api/jobs', {
        ...data,
        action: 'create',
        review_parameters: tunable(data.reviewer) ? data.review_parameters : undefined,
        start_after_create: start,
        max_case_retries: data.reviewer === 'lcr' && data.evaluation_mode !== 'stability' ? data.max_case_retries : 0,
        skill_mode: skillMode(data),
        // 统一发成员列表（新契约）；基线不发空数组（后端 creation 拒绝空列表，仅按 skill_mode 判别）。
        skill_versions: data.reviewer === 'dsh_skill' && (data.skill_versions?.length ?? 0)
          ? data.skill_versions : undefined,
        ...(data.suite === 'ccrab' ? { judge_profile: undefined } : {}),
      }, key, 'create');
      await refresh();
      if (!current()) return;
      openRun(result.key, result.job_id, 'overview');
    });
  const changeSuite = (id: string) => {
    const initial = defaults(state, id);
    form.setFieldValue('review_parameters', {});
    form.setFieldsValue({
      suite: id,
      evaluation_mode: 'quality',
      max_case_retries: initial.max_case_retries,
      dataset: initial.dataset,
      name: initial.name,
      reviewer: initial.reviewer,
      timeout_minutes: initial.timeout_minutes,
      evaluator: initial.evaluator,
      skill_mode: initial.reviewer === 'dsh_skill' ? 'baseline' : undefined,
      skill_versions: initial.reviewer === 'dsh_skill' ? [] : undefined,
    });
  };
  const maintenance = useRemote<{ active: boolean }>(
    state.cluster_mode && state.access_role === 'operator' ? '/api/cos/maintenance' : undefined, 15000);
  const warning = creationWarning(state, values, dataset, importBusy, maintenance.data?.active);
  const enabled = !warning;
  return <div className="run-create-page">
    <Heading title="新建测评" description="选择案例、工具和评分方法，生成一个可独立查看的测评批次。"
      action={<Button onClick={close}>返回批次列表</Button>} />
    {draft && <Alert showIcon type="info" message={'已复制「' + draft.source + '」的配置，将创建新批次。请核对案例、模型和 Skill，未能唯一匹配的项需重新选择。'} />}
    {warning && <Alert showIcon type="warning" message={warning} />}
    <ErrorAlert error={error} />
    <Form form={form} layout="vertical">
      <Form.Item name="name" hidden><input type="hidden" /></Form.Item>
      <div className="run-create-layout">
        <div>
          <RunPanel title="批次配置"><div className="run-form-grid">
            <Form.Item className="run-form-wide" name="display_name" label="测评名称（选填）">
              <Input maxLength={80} placeholder="例如：检视规则增强复测" />
            </Form.Item>
            <Form.Item name="suite" label="案例集" rules={[{ required: true }]}>
              <Select options={state.catalog.map(s => ({ value: s.id, label: s.name }))} onChange={changeSuite} />
            </Form.Item>
            <Form.Item name="dataset" label="案例范围" rules={[{ required: true }]}>
              <Select options={suite?.datasets.map(d => ({ value: d.id, label: d.name ?? d.id }))} />
            </Form.Item>
            <EvaluationMode suite={values.suite ?? ''} />
          </div></RunPanel>
          <RunPanel title="工具与评分"><div className="run-form-grid">
            <Form.Item name="reviewer" label="被测工具" rules={[{ required: true }]}>
              <Select options={reviewers(state, values.suite)} onChange={reviewer => {
                form.setFieldValue('review_parameters', {});
                form.setFieldsValue({
                timeout_minutes: reviewer === 'server_agent' ? 60 : 10,
                skill_mode: reviewer === 'dsh_skill' ? 'baseline' : undefined,
                skill_versions: reviewer === 'dsh_skill' ? [] : undefined,
                });
              }} />
            </Form.Item>
            <Form.Item name="review_profile" label="被测模型" rules={[{ required: true }]}>
              <Select options={availableProfiles(state).map(p => ({
                value: p.id, label: p.label + ' · ' + p.review_model,
              }))} />
            </Form.Item>
            <InferenceFields tool={values.reviewer} model={modelFor(state, values.review_profile)} />
            {values.reviewer === 'dsh_skill' && <SkillSelection pod={state.dsh_runtime_mode === 'pod'} />}
            <Form.Item name="evaluator" label="评分方法">
              <Select options={evaluators(values.suite)} />
            </Form.Item>
            {values.suite !== 'ccrab' && <Form.Item name="judge_profile" label="裁判模型" rules={[{ required: true }]}>
              <Select options={judgeChoices(state)} />
            </Form.Item>}
          </div></RunPanel>
          <Advanced suite={values.suite} reviewer={values.reviewer} />
        </div>
        <RunPanel title="配置预览" className="run-create-preview">
          <CreationPreview state={state} values={values} dataset={dataset} />
          <div className="run-create-actions">
            <Button type="primary" disabled={!enabled} loading={busy} onClick={() => void submit(true)}>创建并启动</Button>
            <Button disabled={!enabled || busy} onClick={() => void submit(false)}>仅保存配置</Button>
          </div>
        </RunPanel>
      </div>
    </Form>
  </div>;
}

function creationWarning(state: Snapshot, values: Values, dataset: Dataset | undefined, importing: boolean, maintenance?: boolean) {
  if (state.access_role === 'viewer') return '当前账号只有查看权限。';
  if (maintenance) return 'COS 正在维护，退出维护后可创建测评。';
  if (state.cluster_mode && ['mcr', 'ccrab'].includes(values.suite)) return '当前集群支持单轮测评，多轮和修复任务可在单实例部署中执行。';
  if (!reviewers(state, values.suite).some(tool => tool.value === values.reviewer)) return '请选择已启用的测评工具，可在资源管理中查看。';
  if (importing) return '案例资源正在导入，完成后可创建测评。';
  if (!dataset || state.case_assets?.ready === false) return '请先准备一个可用的案例范围。';
  if (!state.queue_mode && state.active) return '请等待当前任务完成后再创建测评。';
  return ready(state, values) ? '' : '请先配置可用的被测模型和裁判模型。';
}

function plannedCases(suite: string, dataset?: Dataset) {
  if (!dataset) return '待选择';
  if (suite === 'ccrab') return '1 例';
  if (dataset.rounds) return dataset.count + ' PR / ' + dataset.rounds + ' 轮';
  return dataset.count + ' 例';
}

function previewParameters(v: Values): [string, string][] {
  if (!tunable(v.reviewer)) return [];
  return [['检视推理参数', inferenceText(v.review_parameters) || '使用默认值']];
}

function CreationPreview({ state, values, dataset }: { state: Snapshot; values: Values; dataset?: Dataset }) {
  const reviewer = reviewers(state, values.suite).find(r => r.value === values.reviewer)?.label;
  const method = evaluators(values.suite).find(e => e.value === values.evaluator)?.label;
  const model = state.profiles.find(p => p.id === values.review_profile)?.review_model;
  const judge = judgeChoices(state).find(p => p.value === values.judge_profile)?.model;
  return <RunFields fields={[
    ['测评编号', values.name && <Typography.Text code copyable>{values.name}</Typography.Text>],
    ['案例范围', dataset ? (dataset.name || dataset.id) : '待选择'],
    ['计划执行', <strong>{plannedCases(values.suite, dataset)}</strong>],
    ['测评目的', values.evaluation_mode === 'stability' ? '运行稳定性' : '检视质量'],
    ['被测工具', reviewer],
    ['被测模型', model ?? '待选择'],
    ...previewParameters(values),
    ['评分方法', method],
    ...(values.suite === 'ccrab' ? [] : [['裁判模型', judge ?? '待选择'] as [string,string]]),
  ]} />;
}
