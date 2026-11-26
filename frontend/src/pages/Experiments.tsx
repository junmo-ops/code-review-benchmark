import { Markdown } from '../components/Markdown';
import { CatalogPanel } from '../components/CatalogPanel';
import {
  Alert,
  Button,
  Card,
  Form,
  Modal,
  Progress,
  Select,
  Space,
  Table,
  Typography,
} from 'antd';
import { useState } from 'react';
import { download, query } from '../api';
import { useWorkbench } from '../context';
import { useRemote } from '../hooks/useRemote';
import { active, caseLabel, pct } from '../presentation';
import { ErrorAlert, Heading, Status } from '../components/Common';
import type { Case, Comparison, ExperimentSummary, Evidence, TextReply } from '../types';
export function Experiments() {
  const { state, openExperiment } = useWorkbench();
  return <>
    <Heading title="历史实验与报告" description="在同一实验的共同评分案例上比较质量、耗时和已记录用量。" />
    <CatalogPanel rows={state.comparisons} title="历史实验" placeholder="输入实验名称或编号"
      searchable={row => [row.name, row.display_name, row.key].join(' ')}>
      {rows => <Table
        rowKey="key"
        dataSource={rows}
        columns={[
          {
            title: '实验',
            key: 'name',
            render: (_: unknown, c: ExperimentSummary) => (
              <Button type="link" onClick={() => openExperiment(c.key)}>
                {c.display_name ?? c.name}
              </Button>
            ),
          },
          { title: '状态', dataIndex: 'status', render: (s: string) => <Status status={s} /> },
          {
            title: '评分完成',
            key: 'progress',
            render: (_: unknown, c: ExperimentSummary) =>
              c.report ? `${c.report.groups.reduce((n, g) => n + g.scored, 0)} / ${c.report.case_count * c.report.groups.length}` : '打开报告查看',
          },
          {
            title: '共同案例',
            key: 'common',
            render: (_: unknown, c: ExperimentSummary) =>
              c.report ? `${c.report.common_cases.length}/${c.report.case_count}` : '打开报告查看',
          },
        ]}
      />}
    </CatalogPanel>
  </>;
}
function GroupTable({ comparison }: { comparison: Comparison }) {
  const { openRun } = useWorkbench();
  const columns = [
    {
      title: '模型',
      key: 'model',
      render: (_: unknown, g: Comparison['report']['groups'][number]) => (
        <>
          <Button type="link" onClick={() => openRun(g.key)}>
            {g.label}
          </Button>
          <div className="muted">{g.model}</div>
        </>
      ),
    },
    {
      title: '检视 / 评分',
      key: 'progress',
      render: (_: unknown, g: Comparison['report']['groups'][number]) =>
        `${g.completed} / ${g.scored}（共 ${comparison.report.case_count} 例）`,
    },
    { title: '超时', dataIndex: 'timeouts' },
  ];
  const quality = [
    {
      title: '共同案例 F1',
      key: 'f1',
      render: (_: unknown, g: Comparison['report']['groups'][number]) => pct(g.common_quality?.f1),
    },
    {
      title: 'P / R',
      key: 'quality',
      render: (_: unknown, g: Comparison['report']['groups'][number]) =>
        `${pct(g.common_quality?.precision)} / ${pct(g.common_quality?.recall)}`,
    },
    { title: '平均检视秒数', dataIndex: 'mean_seconds' },
    {
      title: '已记录 Token / 覆盖',
      key: 'tokens',
      render: (_: unknown, g: Comparison['report']['groups'][number]) =>
        `${g.review_tokens.total_tokens ?? '—'} / ${g.token_coverage} 例`,
    },
  ];
  return (
    <Table
      rowKey="key"
      dataSource={comparison.report.groups}
      columns={[...columns, ...quality]}
      pagination={false}
      scroll={{ x: 950 }}
    />
  );
}
export function ExperimentDetail({
  experimentKey,
  group,
  caseId,
  showEvidence,
  closeEvidence,
  close,
}: {
  experimentKey: string;
  group?: string;
  caseId?: string;
  showEvidence: (group: string, caseId: string) => void;
  closeEvidence: () => void;
  close: () => void;
}) {
  const { state } = useWorkbench();
  const liveInterval = active(state.comparisons.find(item => item.key === experimentKey)?.status ?? '') ? 4000 : 0;
  const detail = useRemote<{ experiment: Comparison }>(query('/api/experiment', { key: experimentKey }), liveInterval);
  const comparison = detail.data?.experiment;
  const report = useRemote<TextReply>(query('/api/artifact', { key: experimentKey, path: 'report.zh-CN.md' }), liveInterval);
  if (!comparison)
    return (
      <section>
        <Button type="link" onClick={close}>返回历史实验与报告</Button>
        <ErrorAlert error={detail.error} />
        {!detail.error && <Alert type="info" message="正在读取实验配置…" />}
      </section>
    );
  const live = active(comparison.status),
    done = comparison.report.groups.reduce((n, g) => n + g.scored, 0),
    total = comparison.report.case_count * comparison.report.groups.length;
  const cases = comparison.report.groups.flatMap((g) =>
    g.cases.map((c) => ({ ...c, groupKey: g.key, model: g.label, rowKey: g.key + '/' + c.id })),
  );
  const columns = [
    {
      title: '案例 / 模型',
      key: 'name',
      render: (_: unknown, c: (typeof cases)[number]) => (
        <>
          {c.id}
          <div className="muted">{c.model}</div>
        </>
      ),
    },
    { title: '状态', key: 'status', render: (_: unknown, c: Case) => caseLabel(c.status, live) },
    { title: '检视秒数', dataIndex: 'elapsed_seconds' },
    { title: '本例 F1', key: 'f1', render: (_: unknown, c: Case) => pct(c.metrics?.f1) },
    {
      title: '依据',
      key: 'evidence',
      render: (_: unknown, c: (typeof cases)[number]) => (
        <Button type="link" onClick={() => showEvidence(c.groupKey, c.id)}>
          查看状态与证据
        </Button>
      ),
    },
  ];
  return (
    <section>
      <Heading title={comparison.display_name ?? comparison.name} description="实验报告" action={<Button onClick={close}>返回历史实验与报告</Button>} />
      <ErrorAlert error={detail.error} />
      <Space className="section-gap">
        <Status status={comparison.status} />
        <Button disabled={!report.data || report.data.truncated} onClick={() => report.data && download('模型对比报告.md', report.data.text)}>下载报告</Button>
        <Button onClick={() => download('模型对比明细.json', JSON.stringify(comparison.report, null, 2))}>下载明细 JSON</Button>
      </Space>
      <Progress percent={Math.round((done / (total || 1)) * 100)} />
      <Typography.Paragraph>
        评分完成 {done}/{total} 次；共同评分案例 {comparison.report.common_cases.length}/
        {comparison.report.case_count} 个。
      </Typography.Paragraph>
      <Alert
          className="section-gap"
          type="info"
          message="P/R/F1 仅覆盖共同评分案例；请同时看完成率。Token 是已记录用量，包含缓存用量，覆盖范围不同不能直接比较费用。"
        />
      <GroupTable comparison={comparison} />
      <Table rowKey="rowKey" dataSource={cases} columns={columns} scroll={{ x: 900 }} />
      <ErrorAlert error={report.error} /><Markdown text={report.data?.text ?? '报告尚未生成。'} />
      {group && caseId && (
        <EvidenceDetail
          experimentKey={experimentKey}
          group={group}
          caseId={caseId}
          live={live}
          close={closeEvidence}
        />
      )}
    </section>
  );
}
function EvidenceDetail({
  experimentKey,
  group,
  caseId,
  live,
  close,
}: {
  experimentKey: string;
  group: string;
  caseId: string;
  live: boolean;
  close: () => void;
}) {
  const reply = useRemote<Evidence>(
    query('/api/comparison-case', { key: experimentKey, group, case: caseId }),
  );
  const [file, setFile] = useState('');
  const text = useRemote<TextReply>(
    file ? query('/api/artifact', { key: group, path: file }) : undefined,
  );
  const data = reply.data;
  return (
    <Modal open title={`${caseId} · 案例与评分依据`} width={1000} onCancel={close} footer={null}>
      <ErrorAlert error={reply.error} />
      {data ? (
        <>
          <Alert
            type="info"
            message={caseLabel(data.status.status, live)}
            description="以下读取已有意见与裁判记录，不重新评分。未匹配不等于误报。"
          />
          {data.diagnostic && (
            <Card title="诊断摘要">
              <p>
                已结束调用 {data.diagnostic.ended_calls} 次；实际重试 {data.diagnostic.retries} 次。
              </p>
              <pre className="code-view">{JSON.stringify(data.diagnostic, null, 2)}</pre>
            </Card>
          )}
          <EvidenceScore data={data} />
          <Form.Item label="原始证据文件">
            <Select
              className="full-width"
              value={file || undefined}
              options={data.artifacts.map((path) => ({ value: path, label: path }))}
              onChange={setFile}
            />
          </Form.Item>
          <ErrorAlert error={text.error} />
          <pre className="code-view">{text.data?.text ?? '选择文件查看。'}</pre>
        </>
      ) : (
        '正在读取证据…'
      )}
    </Modal>
  );
}
function EvidenceScore({ data }: { data: Evidence }) {
  if (data.score.status !== 'complete')
    return (
      <Alert
        className="section-gap"
        type="warning"
        message="尚无完整评分，不展示质量分数。已有答卷和文件仍可查看。"
      />
    );
  const pairs = data.score.metrics?.pairs ?? [],
    usedG = new Set(pairs.map((p) => p[0])),
    usedC = new Set(pairs.map((p) => p[1]));
  return (
    <>
      <Typography.Title level={4}>最终匹配 {pairs.length} 对</Typography.Title>
      {pairs.map(([gi, ci]) => (
        <Card
          key={`${gi}-${ci}`}
          title={`参考 G${gi + 1} ↔ 模型意见 C${ci + 1}`}
          className="section-gap"
        >
          <pre className="evidence-text">{data.references[gi]?.comment}</pre>
          <pre className="evidence-text">{data.comments[ci]?.content}</pre>
          <pre className="evidence-text">
            {data.score.decisions.find((d) => d.golden === gi && d.candidate === ci)?.reasoning ??
              '未记录裁判理由'}
          </pre>
        </Card>
      ))}
      <Typography.Title level={4}>未匹配模型意见</Typography.Title>
      {data.comments.map(
        (comment, i) =>
          !usedC.has(i) && (
            <Card
              key={i}
              title={`C${i + 1} · ${comment.path}:${comment.start_line}`}
              className="section-gap"
            >
              <pre className="evidence-text">{comment.content}</pre>
            </Card>
          ),
      )}
      <Typography.Title level={4}>未匹配参考意见</Typography.Title>
      {data.references.map(
        (reference, i) =>
          !usedG.has(i) && (
            <pre key={i} className="evidence-text">
              G{i + 1}：{reference.comment}
            </pre>
          ),
      )}
      <Typography.Title level={4}>全部意见对裁判判断</Typography.Title>
      <Table
        rowKey={(d) => `${d.golden}-${d.candidate}`}
        dataSource={data.score.decisions}
        columns={[
          {
            title: '意见对',
            key: 'pair',
            render: (_: unknown, d: Evidence['score']['decisions'][number]) =>
              `G${d.golden + 1} ↔ C${d.candidate + 1}`,
          },
          {
            title: '语义匹配',
            dataIndex: 'match',
            render: (match: boolean) => (match ? '匹配' : '不匹配'),
          },
          {
            title: '计入最终匹配',
            key: 'used',
            render: (_: unknown, d: Evidence['score']['decisions'][number]) =>
              pairs.some((p) => p[0] === d.golden && p[1] === d.candidate) ? '是' : '否',
          },
          { title: '裁判理由', dataIndex: 'reasoning' },
        ]}
      />
    </>
  );
}
