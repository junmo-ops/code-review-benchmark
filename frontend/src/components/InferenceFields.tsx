import { Alert, Button, Collapse, Form, InputNumber, Select, Typography } from 'antd';
import type { Inference } from '../types';

export const recordedInference = (values?: Inference) => inferenceText(values) || '未记录';

export const tunable = (tool: string) => ['dsh_skill', 'llm_direct'].includes(tool);

export function inferenceText(values?: Inference) {
  if (!values) return '';
  const fields = [
    ['Temperature', values.temperature], ['Top P', values.top_p], ['Top K', values.top_k],
    ['最大输出', values.max_tokens], ['深度思考', values.enable_thinking == null ? undefined : values.enable_thinking ? '开' : '关'],
    ['推理强度', values.reasoning_effort],
  ];
  return fields.filter(([,v]) => v != null).map(([key,v]) => key + ' ' + v).join(' · ');
}

type Props = { value?: Inference; onChange?: (value: Inference) => void; direct: boolean; model: string };

function Sampling({ value = {}, onChange, model, direct }: Props) {
  const update = (patch: Inference) => onChange?.({ ...value, ...patch });
  const limit = model.toLowerCase().includes('glm-130b') ? 1 : 1.9999;
  return <div className="run-form-grid">
    <Form.Item label="Temperature" extra="与 Top P 二选一">
      <InputNumber aria-label="Temperature" className="full-width" placeholder="默认" min={0} max={limit}
        step={0.1} value={value.temperature ?? null} disabled={value.top_p != null}
        onChange={n => update({ temperature: n ?? undefined })} />
    </Form.Item>
    <Form.Item label="Top P" extra="大于 0 且小于 1">
      <InputNumber aria-label="Top P" className="full-width" placeholder="默认" min={0.0001} max={0.9999}
        step={0.05} value={value.top_p ?? null} disabled={value.temperature != null}
        onChange={n => update({ top_p: n ?? undefined })} />
    </Form.Item>
    <Form.Item label="Top K" extra="正整数，-1 表示考虑所有词">
      <InputNumber aria-label="Top K" className="full-width" placeholder="默认" min={-1} precision={0}
        value={value.top_k ?? null} onChange={n => update({ top_k: n ?? undefined })} />
    </Form.Item>
    {direct && <Form.Item label="检视单次输出上限（tokens）">
      <InputNumber aria-label="检视单次输出上限" className="full-width" placeholder="沿用 MCR 默认输出上限" min={1} max={131072} precision={0}
        value={value.max_tokens ?? null} onChange={n => update({ max_tokens: n ?? undefined })} />
    </Form.Item>}
    <Form.Item label="深度思考">
      <Select aria-label="深度思考" value={value.enable_thinking == null ? 'default' : String(value.enable_thinking)}
        options={[{ label: '默认', value: 'default' }, { label: '开启', value: 'true' }, { label: '关闭', value: 'false' }]}
        onChange={v => update({ enable_thinking: v === 'default' ? undefined : v === 'true', reasoning_effort: undefined })} />
    </Form.Item>
    {value.enable_thinking && <Form.Item label="推理强度" extra="仅部分模型支持，请核对模型说明">
      <Select aria-label="推理强度" allowClear placeholder="默认" value={value.reasoning_effort}
        options={['low','high','max'].map(v => ({ label: v, value: v }))}
        onChange={v => update({ reasoning_effort: v })} />
    </Form.Item>}
  </div>;
}

export function InferenceFields({ tool, model }: { tool: string; model: string }) {
  const form = Form.useFormInstance();
  const params = Form.useWatch('review_parameters', form);
  const dsh = tool === 'dsh_skill';
  if (!tunable(tool)) return null;
  const summary = inferenceText(params);
  return <div className="run-form-wide">
    <Collapse size="small" items={[{ key: 'params', forceRender: true,
      label: <span>模型推理参数 <Typography.Text type="secondary">{summary || '使用默认值'}</Typography.Text></span>,
      extra: <Button type="link" size="small" onClick={event => {
        event.stopPropagation();
        form.setFieldValue('review_parameters', {});
      }}>恢复默认</Button>,
      children: <>
        <Alert type="info" showIcon message="仅调整被测模型。留空沿用工具默认值，具体支持范围取决于模型和接入服务。" />
        <Form.Item name="review_parameters" preserve={false} className="section-gap"
          rules={[{ validator: (_, v) => v?.top_k === 0 ? Promise.reject(new Error('Top K 请填写正整数或 -1')) : Promise.resolve() }]}>
          <Sampling direct={!dsh} model={model} />
        </Form.Item>
      </> }]} />
  </div>;
}
