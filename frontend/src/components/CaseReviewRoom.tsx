import { Alert, Button, Empty, Select, Space, Spin, Tag } from 'antd';
import { useState, type ReactNode } from 'react';
import { query } from '../api';
import { useRemote } from '../hooks/useRemote';
import type { Case, Run } from '../types';
import { Status } from './Common';
import './case-review-room.css';

type Opinion = { text: string; path?: string; line?: number; side?: string };
type Decision = { kind: string; reference?: Opinion; answer?: Opinion; reason?: string };
type Evidence = {
  scores: { id: string; title: string }[];
  score?: string;
  judged: boolean;
  opinions: Decision[];
  patch: string;
  patch_truncated: boolean;
};
const verdicts: Record<string, string> = {
  TP: 'TP · 命中',
  FP: 'FP · 误报',
  FN: 'FN · 漏报',
  answer: '模型意见',
  reference: '标准意见',
};

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="cr-room-panel">
      <h3>{title}</h3>
      {children}
    </section>
  );
}

type DiffLine = { before?: number; after?: number; mark: string; code: string };

function hunkLines(hunk: string): DiffLine[] {
  const [header, ...body] = hunk.split('\n');
  const range = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(header);
  if (!range) return [];
  let before = Number(range[1]),
    after = Number(range[2]);
  return body
    .filter((line) => ['+', '-', ' '].includes(line[0]))
    .map((line) => ({
      before: line[0] === '+' ? undefined : before++,
      after: line[0] === '-' ? undefined : after++,
      mark: line[0],
      code: line.slice(1),
    }));
}

function excerpt(patch: string, opinion?: Opinion): DiffLine[] {
  if (!opinion?.path || !opinion.line) return [];
  const left = opinion.side?.toLowerCase() === 'left';
  const header = left ? '--- a/' : '+++ b/';
  for (const file of patch.split(/(?=^diff --git )/m)) {
    const [headers, ...hunks] = file.split(/(?=^@@ )/m);
    if (!headers.split('\n').includes(header + opinion.path)) continue;
    for (const hunk of hunks) {
      const lines = hunkLines(hunk);
      const target = lines.findIndex(
        (line) => (left ? line.before : line.after) === Number(opinion.line),
      );
      if (target >= 0) return lines.slice(Math.max(0, target - 4), target + 5);
    }
  }
  return [];
}

function Source({ data, decision }: { data: Evidence; decision: Decision }) {
  const opinion = decision.reference?.path ? decision.reference : decision.answer;
  const lines = excerpt(data.patch, opinion);
  return (
    <Panel title="代码差异">
      {opinion?.path && (
        <div className="cr-room-file">
          {opinion.path}
          {opinion.line ? ' · L' + opinion.line : ''}
        </div>
      )}
      {lines.length ? (
        <div className="cr-room-lines">
          {lines.map((line, index) => {
            const selected =
              Number(opinion?.line) ===
              (opinion?.side?.toLowerCase() === 'left' ? line.before : line.after);
            return (
              <div
                key={index}
                className={
                  'cr-room-line ' +
                  (line.mark === '+' ? 'added' : line.mark === '-' ? 'removed' : '')
                }
                data-selected={selected || undefined}
              >
                <span>{line.before}</span>
                <span>{line.after}</span>
                <span>{line.mark}</span>
                <code>{line.code}</code>
              </div>
            );
          })}
        </div>
      ) : (
        <p className="cr-room-hint">
          {!data.patch
            ? '此案例未保存代码差异。'
            : data.patch_truncated
              ? '当前预览范围内没有对应行。'
              : '已保存的差异中没有对应行。'}
        </p>
      )}
    </Panel>
  );
}

function OpinionPair({ decision }: { decision: Decision }) {
  return (
    <div className="cr-room-pair">
      {(
        [
          ['标准意见', decision.reference],
          ['模型意见', decision.answer],
        ] as const
      ).map(([title, note]) => (
        <section key={title}>
          <h4>{title}</h4>
          {note?.path && (
            <small>
              {note.path}
              {note.line ? ' · L' + note.line : ''}
            </small>
          )}
          <p>{note?.text || '无已记录的配对意见'}</p>
        </section>
      ))}
    </div>
  );
}

function Decisions({ data }: { data: Evidence }) {
  const [index, setIndex] = useState(0);
  const decision = data.opinions[index] ?? data.opinions[0];
  if (!decision)
    return (
      <div className="cr-room-wide">
        <Empty description={data.judged ? '该案例没有逐条意见' : '尚无可复核的意见'} />
      </div>
    );
  const counted = ['TP', 'FP', 'FN'].includes(decision.kind);
  return (
    <>
      <div className="cr-room-main">
        <Source data={data} decision={decision} />
        <Panel title="意见对照">
          <div className="cr-room-refs" aria-label="选择意见">
            {data.opinions.map((_, i) => (
              <button key={i} aria-pressed={i === index} onClick={() => setIndex(i)}>
                意见 {String(i + 1).padStart(2, '0')}
              </button>
            ))}
          </div>
          <OpinionPair decision={decision} />
        </Panel>
      </div>
      <Panel title="评分判定">
        <div className="cr-room-verdict">
          <Tag color={decision.kind === 'TP' ? 'success' : counted ? 'warning' : undefined}>
            {verdicts[decision.kind]}
          </Tag>
          <h4>匹配依据</h4>
          <p>
            {decision.reason ||
              (data.judged ? '评分记录未附逐条判定理由。' : '尚无已发布的逐条判定。')}
          </p>
          {counted && (
            <>
              <h4>本条意见的计数贡献</h4>
              {(['TP', 'FP', 'FN'] as const).map((kind) => (
                <div className="cr-room-count" key={kind}>
                  <span>{verdicts[kind]}</span>
                  <b>{decision.kind === kind ? '+1' : '0'}</b>
                </div>
              ))}
            </>
          )}
        </div>
      </Panel>
    </>
  );
}

function CaseEvidence({ runKey, selected }: { runKey: string; selected: Case }) {
  const [score, setScore] = useState('');
  const path = query('/api/run-case', {
    key: runKey,
    case: selected.id,
    ...(score ? { score } : {}),
  });
  const [refresh, setRefresh] = useState(0);
  const { data, error } = useRemote<Evidence>(path + '&refresh=' + refresh);
  if (error)
    return (
      <Alert
        className="cr-room-wide"
        type="error"
        message={error}
        action={
          <Button size="small" onClick={() => setRefresh((n) => n + 1)}>
            重试
          </Button>
        }
      />
    );
  if (!data)
    return (
      <div className="cr-room-wide">
        <Spin tip="读取案例证据">
          <div style={{ height: 110 }} />
        </Spin>
      </div>
    );
  return (
    <div className="cr-room-content">
      <div className="cr-room-context">
        <b>{selected.id}</b>
        <Space>
          <Status status={selected.status} />
          {data.scores.length > 0 && (
            <Select
              aria-label="选择评分记录"
              value={data.score}
              onChange={setScore}
              options={data.scores.map((s) => ({ value: s.id, label: s.title }))}
            />
          )}
        </Space>
      </div>
      <div className="cr-room-cols">
        <Decisions key={data.score || ''} data={data} />
      </div>
    </div>
  );
}

export function CaseReviewRoom({
  run,
  initialCase,
  onCaseChange,
}: {
  run: Run;
  initialCase?: string;
  onCaseChange?: (id: string) => void;
}) {
  const [chosen, setChosen] = useState(initialCase);
  const cases = run.cases || [];
  const index = Math.max(
    0,
    cases.findIndex((c) => c.id === (onCaseChange ? initialCase : chosen)),
  );
  const selected = cases[index];
  if (!selected) return <Empty description="本批次暂无案例" />;
  const start = Math.floor(index / 10) * 10;
  const jump = (i: number) => (onCaseChange ?? setChosen)(cases[i].id);
  return (
    <section className="cr-room" aria-label="案例复核室">
      <header>
        <div>
          <h2>案例复核室</h2>
          <small>
            {selected.repo} · 第 {index + 1} / {cases.length} 个案例
          </small>
        </div>
        <Space>
          <Button disabled={!index} onClick={() => jump(index - 1)}>
            上一案例
          </Button>
          <Button disabled={index + 1 >= cases.length} onClick={() => jump(index + 1)}>
            下一案例
          </Button>
        </Space>
      </header>
      <div className="cr-room-grid">
        <Panel title={'案例索引 · ' + cases.length}>
          <div className="cr-room-index">
            {cases.slice(start, start + 10).map((c, i) => (
              <button
                key={c.id}
                aria-current={start + i === index || undefined}
                onClick={() => jump(start + i)}
              >
                <small>{String(start + i + 1).padStart(3, '0')}</small>
                <div>
                  <b>{c.repo?.split('/').pop() || c.id}</b>
                  <small>{c.id}</small>
                </div>
              </button>
            ))}
          </div>
          <div className="cr-room-pager">
            <Button size="small" disabled={start === 0} onClick={() => jump(start - 10)}>
              上一页
            </Button>
            <Button
              size="small"
              disabled={start + 10 >= cases.length}
              onClick={() => jump(start + 10)}
            >
              下一页
            </Button>
          </div>
        </Panel>
        <CaseEvidence key={run.key + '/' + selected.id} runKey={run.key} selected={selected} />
      </div>
    </section>
  );
}
