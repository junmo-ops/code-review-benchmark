import { CatalogPanel } from '../components/CatalogPanel';
import {
  Alert,
  App,
  Button,
  Table,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Tag,
} from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { useRef, useState } from 'react';
import { api } from '../api';
import { modelEndpointRule } from '../modelEndpoint';
import { useWorkbench } from '../context';
import { availableProfiles, editable } from '../presentation';
import { ErrorAlert, Heading, TestResults } from '../components/Common';
import { useAction } from '../hooks/useAction';
import { useConfirmAction } from '../hooks/useConfirmAction';
import type { Connection, ModelValues, Profile } from '../types';
export function Models() {
  const { state, refresh } = useWorkbench();
  const { message } = App.useApp();
  const confirm = useConfirmAction();
  const [editing, setEditing] = useState<Profile | null | undefined>();
  const [form] = Form.useForm<ModelValues>();
  const save = useAction(),
    test = useAction();
  const [results, setResults] = useState<Record<string, Connection>>({});
  const [draftResult, setDraftResult] = useState<Connection>();
  const generation = useRef(0);
  const invalidate = () => {
    generation.current++;
    test.clear();
    save.clear();
    setDraftResult(undefined);
  };
  const open = (profile: Profile | null) => {
    invalidate();
    save.clear();
    test.clear();
    setEditing(profile);
    form.resetFields();
    form.setFieldsValue({
      provider: profile?.provider ?? 'deepseek',
      name: profile?.label,
      model: profile?.review_model,
      base_url: profile?.base_url,
      stream: profile?.stream_enabled ?? false,
      api_key: '',
    });
  };
  const modelData = (values: ModelValues) => ({ ...values, stream: String(values.stream) });
  const testProfile = (id: string) =>
    test.run(async () => {
      const result = await api<Connection>('/api/profiles/test', { profile_id: id });
      setResults((old) => ({ ...old, [id]: result }));
    });
  const testDraft = () =>
    test.run(async () => {
      const values = await form.validateFields(),
        version = generation.current;
      const result = await api<Connection>('/api/profiles/test', {
        ...modelData(values),
        ...(editing ? { profile_id: editing.id } : {}),
      });
      if (version === generation.current) setDraftResult(result);
    });
  const submit = (values: ModelValues) =>
    save.run(async () => {
      const version = generation.current;
      await api(
        editing ? '/api/profiles/' + encodeURIComponent(editing.id) : '/api/profiles',
        modelData(values),
        editing ? 'PUT' : 'POST',
      );
      if (version === generation.current) {
        invalidate();
        setEditing(undefined);
      }
      await refresh();
      message.success('配置已保存，未调用模型；已有批次保留原配置。');
    });
  const remove = (profile: Profile) =>
    confirm({
      title: `删除“${profile.label}”？`,
      content: '已有批次保留创建时的配置快照。',
      okText: '删除',
      action: async () => {
        await api('/api/profiles/' + encodeURIComponent(profile.id), undefined, 'DELETE');
        await refresh();
        message.success('模型配置已删除');
      },
    });
  const profiles = availableProfiles(state);
  return (
    <>
      <Heading
        title="模型配置"
        description="维护检视模型和裁判模型的接口、响应方式与连接状态。"
        action={
          <Button
            type="primary"
            icon={<PlusOutlined />}
            disabled={!editable(state)}
            onClick={() => open(null)}
          >
            新增模型
          </Button>
        }
      />
      <ErrorAlert error={test.error} />
      <CatalogPanel title="可用配置" rows={profiles} placeholder="输入配置名称或模型 ID" searchable={row => [row.label, row.review_model, row.judge_model].join(' ')}
        category={{ label: '模型厂商', value: row => row.provider ?? '未指定' }}>
        {rows => <Table<Profile> rowKey="id" dataSource={rows} columns={[
          { title: '配置名称', dataIndex: 'label' }, { title: '模型 ID', dataIndex: 'review_model' },
          { title: '接口地址', dataIndex: 'base_url', render: value => value || '—' },
          { title: '响应方式', render: (_, row) => <Tag>{row.stream_enabled ? '流式' : '非流式'}</Tag> },
          { title: '连通性', render: (_, row) => results[row.id] ? <TestResults results={results[row.id].results} /> : '未测试' },
          { title: '操作', render: (_, row) => <Space>
            <Button type="link" disabled={!editable(state) || test.busy} onClick={() => void testProfile(row.id)}>测试连通性</Button>
            <Button type="link" disabled={!editable(state)} onClick={() => open(row)}>编辑</Button>
            <Button type="link" danger disabled={!editable(state)} onClick={() => remove(row)}>删除</Button>
          </Space> },
        ]} />}
      </CatalogPanel>
      <Modal
        open={editing !== undefined}
        title={editing ? '编辑模型配置' : '新增模型配置'}
        onCancel={() => {
          invalidate();
          setEditing(undefined);
        }}
        destroyOnHidden
        footer={
          <Space>
            <Button
              onClick={() => {
                invalidate();
                setEditing(undefined);
              }}
            >
              取消
            </Button>
            <Button loading={test.busy} disabled={save.busy} onClick={() => void testDraft()}>
              测试连通性
            </Button>
            <Button
              type="primary"
              loading={save.busy}
              disabled={test.busy}
              onClick={() => form.submit()}
            >
              保存配置
            </Button>
          </Space>
        }
      >
        <Form
          form={form}
          layout="vertical"
          onValuesChange={invalidate}
          onFinish={(values) => void submit(values)}
        >
          <Form.Item name="provider" label="模型厂商" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'deepseek', label: 'DeepSeek' },
                { value: 'qwen', label: 'Qwen' },
              ]}
            />
          </Form.Item>
          <Form.Item
            name="name"
            label="显示名称"
            rules={[{ required: true, whitespace: true, max: 60 }]}
          >
            <Input maxLength={60} />
          </Form.Item>
          <Form.Item name="model" label="模型 ID" rules={[{ required: true, whitespace: true }]}>
            <Input />
          </Form.Item>
          <Form.Item
            name="base_url"
            label="接口根地址（Base URL）"
            rules={[{ required: true }, modelEndpointRule]}
            extra="不包含 /chat/completions"
          >
            <Input />
          </Form.Item>
          <Form.Item
            name="api_key"
            label="API Key"
            rules={[{ required: !editing }]}
            extra={editing ? '留空保留原密钥' : '保存后不回显'}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Form.Item name="stream" label="使用流式响应" valuePropName="checked">
            <Switch />
          </Form.Item>
          {draftResult && <TestResults results={draftResult.results} />}
          <Alert type="info" message="测试会发送一次小请求，可能产生少量 API 用量。" />
          <ErrorAlert error={save.error} />
          <ErrorAlert error={test.error} />
        </Form>
      </Modal>
    </>
  );
}
