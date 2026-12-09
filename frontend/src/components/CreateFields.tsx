import { Alert, Checkbox, Collapse, Form, InputNumber, Radio } from 'antd';
import { useRemote } from '../hooks/useRemote';
import type { SkillListing } from '../types';
import { ErrorAlert } from './Common';
import type { Values } from './createOptions';

export function SkillSelection({ pod }: { pod: boolean }) {
  const form = Form.useFormInstance<Values>();
  const selected: string[] = Form.useWatch('skill_versions', form) ?? [];
  const { data, error } = useRemote<SkillListing>('/api/skills');
  function update(ids: string[]) {
    form.setFieldsValue({ skill_mode: ids.length ? 'skill' : 'baseline', skill_versions: ids });
  }
  return <div className="run-form-wide">
    <Form.Item name="skill_mode" hidden preserve={false} initialValue="baseline"><input type="hidden" /></Form.Item>
    <Form.Item name="skill_versions" hidden preserve={false} initialValue={[]} />
    <Form.Item label="Skill 版本" extra={pod
      ? '请使用来源可信的 Skill。测评工具可能读取同一容器中的其他文件，也可能访问网络。'
      : undefined}>
      <div className="run-skills" role="group" aria-label="Skill 版本">
        <Checkbox checked={!selected.length} onChange={() => update([])}>基线（不加载 Skill）</Checkbox>
        {data?.versions.map(version => <Checkbox key={version.id} checked={selected.includes(version.id)}
          disabled={!data.supported} onChange={e => update(e.target.checked
            ? [...selected, version.id] : selected.filter(id => id !== version.id))}>
          {version.name} · {version.id.slice(0, 12)}</Checkbox>)}
      </div>
    </Form.Item>
    {selected.length > 0 && <small className="run-context">{selected.length === 1 ? '单 Skill：' : 'Skill 组合（' + selected.length + ' 个成员）：'}
      {selected.map(id => data?.versions.find(v => v.id === id)?.name ?? id).join('、')}</small>}
    {data && !data.supported && <Alert type="warning" message={data.message} />}
    <ErrorAlert error={error} />
  </div>;
}

export function EvaluationMode({ suite }: { suite: string }) {
  const form = Form.useFormInstance<Values>();
  const unsupported = ['mcr', 'ccrab'].includes(suite);
  return <Form.Item className="run-form-wide" name="evaluation_mode" label="测评目的" rules={[{ required: true }]}>
    <Radio.Group className="run-purpose" onChange={e => form.setFieldValue('max_case_retries', e.target.value === 'stability' ? 0 : 1)}>
      <Radio value="quality"><strong>检视质量</strong><small>评估检视结果，可配置失败补跑。</small></Radio>
      <Radio value="stability" disabled={unsupported}><strong>运行稳定性</strong><small>{unsupported
        ? '当前案例集暂未支持稳定性测评。' : '观察首次执行结果，平台关闭自动补跑。'}</small></Radio>
    </Radio.Group>
  </Form.Item>;
}
export function Advanced({ suite, reviewer }: { suite: string; reviewer: string }) {
  const form = Form.useFormInstance<Values>();
  const stability = Form.useWatch('evaluation_mode', form) === 'stability';
  if (suite === 'ccrab') return null;
  return (
    <Collapse
      items={[
        {
          key: 'advanced',
          label: '高级参数',
          forceRender: true,
          children: (
            <>
              {!['mcr', 'ccrab'].includes(suite) && (
                <Form.Item
                  name="timeout_minutes"
                  label={
                    reviewer === 'lcr'
                      ? 'LCR 每文件任务时限（分钟）'
                      : '每案例执行或等待时限（分钟）'
                  }
                  rules={[{ required: true }]}
                >
                  <InputNumber min={1} max={120} className="full-width" />
                </Form.Item>
              )}
              {reviewer === 'lcr' && !['mcr', 'ccrab'].includes(suite) && (
                <Form.Item
                  name="max_case_retries"
                  label="失败案例自动重试次数"
                  extra="可能增加模型调用和耗时。"
                >
                  <InputNumber min={0} max={2} precision={0} className="full-width" disabled={stability} />
                </Form.Item>
              )}
              {suite === 'mcr' && (
                <Form.Item name="max_tokens" label="直接模型输出上限">
                  <InputNumber min={1} max={131072} className="full-width" />
                </Form.Item>
              )}
              {reviewer === 'dsh_skill' && (
                <Form.Item name="dsh_max_output_tokens" label="DSH 单次输出上限（tokens）"
                  initialValue={8192} preserve={false} rules={[{ required: true }]}>
                  <InputNumber min={1} max={65536} precision={0} step={1024} className="full-width" />
                </Form.Item>
              )}
            </>
          ),
        },
      ]}
    />
  );
}
