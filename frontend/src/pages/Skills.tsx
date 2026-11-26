import { CatalogPanel } from '../components/CatalogPanel';
import { Alert, App, Button, Descriptions, Modal, Space, Spin, Table, Tooltip, Typography } from 'antd';
import { DownloadOutlined, FileSearchOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { api, downloadResource } from '../api';
import { useWorkbench } from '../context';
import { ErrorAlert, Heading } from '../components/Common';
import { useAction } from '../hooks/useAction';
import { useConfirmAction } from '../hooks/useConfirmAction';
import { useRemote } from '../hooks/useRemote';
import { editable } from '../presentation';
import { ResourceUpload } from './Assets';
import type { SkillFile, SkillListing, SkillVersion } from '../types';

function Hash({ value }: { value: string }) {
  return <Typography.Text code style={{ overflowWrap: 'anywhere' }}>{value}</Typography.Text>;
}

function VersionDetail({ id, close }: { id?: string; close: () => void }) {
  const { data, error } = useRemote<SkillVersion>(id ? `/api/skills/${id}` : undefined);
  const action = useAction();
  return <Modal open={!!id} title="Skill 版本详情" onCancel={close} footer={null} width={900} destroyOnHidden>
    <ErrorAlert error={error ?? action.error} />
    {!data && !error && <Spin />}
    {data && <Space direction="vertical" className="full-width">
      <Descriptions column={1} size="small" bordered items={[
        { key: 'name', label: 'Skill', children: data.name },
        { key: 'description', label: '描述', children: data.description },
        { key: 'main', label: '主说明', children: data.main },
        { key: 'content', label: '内容 SHA-256', children: <Hash value={data.content_sha256} /> },
      ]} />
      <Table<SkillFile> rowKey="path" size="small" dataSource={data.files} scroll={{ x: 600 }} columns={[
        { title: '资源', dataIndex: 'path', render: (path: string) => <span style={{ overflowWrap: 'anywhere' }}>{path}</span> },
        { title: '字节', dataIndex: 'size', width: 90 },
        { title: 'SHA-256', dataIndex: 'sha256', render: (hash: string) => <Hash value={hash} /> },
        { title: '操作', width: 65, render: (_, file) => <Tooltip title="下载资源">
          <Button aria-label={`下载 ${file.path}`} icon={<DownloadOutlined />} loading={action.busy} onClick={() => void action.run(() =>
            downloadResource(`/api/skills/${data.id}/file?path=${encodeURIComponent(file.path)}`, file.path.split('/').pop() ?? 'resource'))} />
        </Tooltip> },
      ]} />
      {data.archives.map((hash, index) => <Space direction="vertical" key={hash} className="full-width">
        <Typography.Text>原包 SHA-256：<Hash value={hash} /></Typography.Text>
        <Button icon={<DownloadOutlined aria-hidden />} loading={action.busy} onClick={() => void action.run(() =>
          downloadResource(`/api/skills/${data.id}/archive?sha256=${hash}`, `${data.name}-${hash.slice(0, 12)}.zip`))}>
          {index === 0 ? '下载原包' : '下载重复导入原包'}
        </Button>
      </Space>)}
    </Space>}
  </Modal>;
}

export function Skills() {
  const { state, importBusy, task } = useWorkbench();
  const [importOpen, setImportOpen] = useState(false);
  const { message } = App.useApp();
  const confirm = useConfirmAction();
  const [reload, setReload] = useState(0);
  const { data, error } = useRemote<SkillListing>('/api/skills', importBusy ? 0 : 60000,
    [reload, task?.id, task?.status].join(':'));
  const [selected, setSelected] = useState<string>();
  const remove = (id: string, name?: string) => confirm({
    title: name ? `删除「${name}」的版本 ${id.slice(0, 12)}？` : `删除 Skill 版本 ${id.slice(0, 12)}？`,
    content: '删除后，新建测评将无法选择该版本。已被批次引用的版本会拒绝删除。',
    action: async () => {
      const result = await api<{ message: string }>(`/api/skills/${id}`, undefined, 'DELETE');
      setSelected((value) => value === id ? undefined : value);
      setReload((value) => value + 1);
      message.success(result.message);
    },
  });
  const deleteButton = (id: string, name?: string) => data?.delete_supported &&
    <Button type="link" danger disabled={!editable(state) || importBusy} onClick={() => remove(id, name)}>删除</Button>;

  return <>
    <Heading title="Skill 资源" description="管理新建 DSH + Skill 测评时可选的内容版本。" action={
      <Button type="primary" disabled={!editable(state) || !data?.supported} onClick={() => setImportOpen(true)}>导入 Skill</Button>} />
    <ErrorAlert error={error} />
    {!data && !error && <Spin />}
    {data && <>
      {data.supported ? <Modal open={importOpen} onCancel={() => setImportOpen(false)} title="导入 Skill" footer={null} width={700}>
        <ResourceUpload kind="skill" uploadLimits={data.limits} />
        <Typography.Text type="secondary">解压上限 {data.limits.unpacked_max_bytes / 1024 ** 2} MiB · 最多 {data.limits.max_entries} 条目</Typography.Text>
      </Modal> : <Alert type="warning" showIcon message={data.message} />}
      <CatalogPanel title="Skill 版本" rows={skillRows(data)} placeholder="输入 Skill 名称或内容指纹"
        searchable={row => row.id + ' ' + row.name} category={{ label: '版本状态', value: row => row.status }}>
        {rows => <Table rowKey="id" dataSource={rows} scroll={{ x: 650 }} columns={[
          { title: 'Skill', dataIndex: 'name', render: (name: string, row) => <>{name}<div className="muted">{row.error}</div></> },
          { title: '内容指纹', dataIndex: 'id', render: (id: string) => <Typography.Text code>{id.slice(0, 12)}</Typography.Text> },
          { title: '配套文件', dataIndex: 'count' }, { title: '状态', dataIndex: 'status' },
          { title: '导入时间', dataIndex: 'date' },
          { title: '操作', render: (_, row) => <Space>{row.error
            ? <Button type="link" disabled={!editable(state) || !data.supported} onClick={() => setImportOpen(true)}>重新上传</Button>
            : <Button type="link" icon={<FileSearchOutlined />} onClick={() => setSelected(row.id)}>版本详情</Button>}
            {deleteButton(row.id, row.name)}</Space> },
        ]} />}
      </CatalogPanel>
    </>}
    <VersionDetail key={selected} id={selected} close={() => setSelected(undefined)} />
  </>;
}

function skillRows(data: SkillListing) {
  return [
    ...data.versions.map(item => ({ id: item.id, name: item.name, date: new Date(item.created_at).toLocaleString('zh-CN', { hour12: false }),
      count: item.files.length, status: '可用', error: '' })),
    ...data.unavailable.map(item => ({ id: item.id, name: '无法读取版本', date: '—', count: '—', status: '校验失败', error: item.message })),
  ];
}
