import { useMemo } from 'react';
import './scoringLog.css';

// tqdm rewrites one terminal line. Snapshots may retain CR, translate it
// to LF, or concatenate frames. Only consume complete evaluation frames.
const frame = /评估[ \t]+([^\r\n:：|]{1,80})[:：][ \t]*\d{1,3}%\|[^|\r\n]*\|[ \t]*(\d+)\/(\d+)[ \t]*\[(\d[\d:]*)<([\d:?]+),[^\]\r\n]*\]/g;
type Progress = { name: string; done: number; total: number; elapsed: string; eta: string };

function parseLog(text: string) {
  const parts: (string | Progress)[] = [];
  let offset = 0;
  for (const match of text.matchAll(frame)) {
    const [raw, name, done, total, elapsed, eta] = match;
    const next = { name, done: Number(done), total: Number(total), elapsed, eta };
    const gap = text.slice(offset, match.index);
    const last = parts.at(-1);
    if (last && typeof last !== 'string' && last.name === name && last.total === next.total &&
        next.done >= last.done && !gap.trim()) {
      parts[parts.length - 1] = next;
    } else {
      if (gap) parts.push(gap);
      parts.push(next);
    }
    offset = match.index + raw.length;
  }
  parts.push(text.slice(offset));
  return parts;
}

function ProgressLine({ progress }: { progress: Progress }) {
  const { name, done, total, elapsed, eta } = progress;
  const percent = total ? Math.min(100, Math.floor(done * 100 / total)) : 0;
  return <span className="scoring-log-line">
    <span>评估 {name}</span>
    <span className="scoring-log-track" role="progressbar" aria-label={'评估 ' + name}
      aria-valuenow={done} aria-valuemin={0} aria-valuemax={total}>
      <span style={{ width: percent + '%' }} />
    </span>
    <strong>{percent}%</strong>
    <span>{done} / {total} 例</span>
    <span>已用 {elapsed}</span>
    {percent < 100 && eta !== '?' && <span>预计剩余 {eta}</span>}
  </span>;
}

export function ScoringLog({ text }: { text: string }) {
  const parts = useMemo(() => parseLog(text), [text]);
  return parts.map((part, i) => {
    if (typeof part !== 'string') return <ProgressLine key={i} progress={part} />;
    // The block-level progress line already provides its own line breaks.
    let plain = part.replace(/\r\n?/g, '\n');
    if (i > 0) plain = plain.replace(/^[ \t]*\n*/, '');
    if (i < parts.length - 1) plain = plain.replace(/\n+$/, '');
    return plain;
  });
}
