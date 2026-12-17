import { useMemo } from 'react';
import { ScoringLog } from './ScoringLog';
import './executionOutput.css';

const traceback = 'Traceback (most recent call last):';
const chained = /^(During handling of the above exception|The above exception was the direct cause)/;
const exception = /^(?:[\w.]+\.)?[A-Za-z_]\w*(?:Error|Exception|Exit|Interrupt|Warning|Timeout)(?::|$)|^(?:Exception|Error|SystemExit|KeyboardInterrupt)(?::|$)/;
const wrapper = /^subprocess\.CalledProcessError:/;
const stop = /^停止[：:]/;
const judge = /^ERROR:root:裁判模型调用失败[：:]/;
const progress = /^评估 [^|]+%\|[^|]*\|.*\] *$/;

type Failure = { detail: string; reason: string; line: number };
type Block = string | Failure;

// Stop at the first unrelated line, including a new task or an incomplete live frame.
function readTrace(lines: string[], start: number) {
  if (lines[start] !== traceback) return;
  let end = start + 1;
  while (end < lines.length && /^[ \t]/.test(lines[end])) end++;
  const reason = lines[end];
  if (reason && (exception.test(reason) || /^[\w.]+: /.test(reason))) {
    return { end: end + 1, reason };
  }
}

function skipBlank(lines: string[], index: number) {
  while (index < lines.length && !lines[index].trim()) index++;
  return index;
}

function readFailure(lines: string[], start: number) {
  let reason = stop.test(lines[start]) ? lines[start] : '';
  let end = start + Number(Boolean(reason));
  for (;;) {
    let index = skipBlank(lines, end);
    const chain = chained.test(lines[index]);
    if (chain) index = skipBlank(lines, index + 1);
    const next = readTrace(lines, index);
    if (!next || (reason && !chain && !wrapper.test(next.reason))) break;
    if (!reason || !wrapper.test(next.reason)) reason = next.reason;
    end = next.end;
  }
  if (!reason) return;
  if (reason.includes('Git 拉取失败')) {
    while (/^(?:fatal|remote|error):/i.test(lines[end])) end++;
  }
  return { reason, end };
}

// AACR can log the same exception before tqdm redraws its last progress frame.
function duplicateLine(lines: string[], start: number, reason: string) {
  const message = reason.replace(/^RuntimeError:\s*/, '');
  for (let i = start - 1; i >= 0; i--) {
    if (!lines[i].trim() || progress.test(lines[i])) continue;
    if (judge.test(lines[i]) && lines[i].replace(judge, '').trim() === message) return i;
    break;
  }
  return start;
}

function parseOutput(text: string) {
  const lines = text.replace(/\r\n?/g, '\n').replace(/\](?=ERROR:root:裁判模型调用失败)/g, ']\n').split('\n');
  const blocks: Block[] = [];
  let cursor = 0;
  for (let i = 0; i < lines.length; i++) {
    if (lines[i] !== traceback && !stop.test(lines[i])) continue;
    const failure = readFailure(lines, i);
    if (!failure) continue;
    const first = duplicateLine(lines, i, failure.reason);
    const plain = lines.slice(cursor, i).filter((_, n) => cursor + n !== first).join('\n');
    if (plain.trim()) blocks.push(plain);
    blocks.push({ line: first, reason: failure.reason, detail: lines.slice(first, failure.end).join('\n') });
    cursor = failure.end;
    i = cursor - 1;
  }
  if (cursor < lines.length) blocks.push(lines.slice(cursor).join('\n'));
  return blocks;
}

function describe(reason: string) {
  const message = reason.replace(stop, '').replace(/^(?:RuntimeError|ValueError):\s*/, '');
  const code = message.match(/HTTP\s+(425|429|432|433)\b/)?.[1];
  if (code && /裁判|模型|DSH/.test(message)) {
    const stage = message.includes('裁判') ? '裁判模型' : '检视模型';
    const where = message.match(/第\s*\d+\s*轮\s*(?:第\s*)?(?:请求\s*\d+|\d+\s*次请求)/)?.[0];
    const budget = message.match(/已达重试上限|剩余等待预算不足/)?.[0];
    return { title: stage + '触发限流（HTTP ' + code + '）',
      hint: [where, budget, message.includes('可再次评分续评') ? '进度已保存，稍后可点击「续评」。' : '请稍后重试。'].filter(Boolean).join(' · ') };
  }
  if (wrapper.test(reason)) return { title: '子进程执行失败', hint: '请查看上方输出或展开技术详情。' };
  if (message.includes('PI_AI_ERROR')) return { title: 'DSH 模型调用未完成（PI_AI_ERROR）', hint: '未生成完整答卷，请在「模型排障」中核对请求记录。' };
  if (/Git 拉取失败|git clone/i.test(message)) return { title: 'Git 拉取失败', hint: '请核对仓库地址、访问权限和网络连接。' };
  if (/TimeoutExpired|TIMEOUT|请求超时/.test(message)) return { title: '请求或任务超时', hint: '请检查服务响应时间和任务时限。' };
  if (/Skill.*(?:失败|缺少|不存在|已变化)|缺少完整 Skill/.test(message)) return { title: message, hint: '请核对 Skill 版本和加载记录。' };
  if (/DSH 最终答卷|答卷格式/.test(message)) return { title: message, hint: '请检查模型输出是否完整并符合答卷格式。' };
  return { title: message || reason, hint: '' };
}

function FailureSummary({ failure, inspect }: { failure: Failure; inspect?: () => void }) {
  const { title, hint } = describe(failure.reason);
  return <section className="execution-failure">
    <strong>{title}</strong>
    {hint && <div>{hint}</div>}
    {inspect && /模型|裁判|PI_AI_ERROR|HTTP|DSH/.test(failure.reason) &&
      <button type="button" className="log-trace-link" onClick={inspect}>查看模型请求</button>}
    <details>
      <summary>查看技术详情</summary>
      <pre>{failure.detail}</pre>
    </details>
  </section>;
}

function readableStages(text: string) {
  const stages: Record<string, string> = { prepare: '批次准备', aggregate: '评分与报告', score: '评分' };
  const statuses: Record<string, string> = {
    succeeded: '已完成', running: '运行中', failed: '失败', cancelled: '已取消', queued: '排队中',
  };
  return text.replace(/^__(prepare__|aggregate_[a-f0-9]+|score_[a-f0-9]+)：(\w+)$/gm,
    (_, stage: string, status: string) => stages[stage.split('_')[0]] + ' · ' + (statuses[status] ?? status));
}

export function ExecutionOutput({ text, inspect }: { text: string; inspect?: () => void }) {
  const blocks = useMemo(() => parseOutput(text), [text]);
  return <div className="execution-output">{blocks.map((block, index) =>
    typeof block === 'string' ? <ScoringLog key={index} text={readableStages(block)} />
      : <FailureSummary key={'error-' + block.line} failure={block} inspect={inspect} />)}</div>;
}
