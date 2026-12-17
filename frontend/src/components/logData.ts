import type { TextReply } from '../types';

export type Attempt = { generation: number; status: string; start?: string; end?: string };
export interface LogTask {
  task_id: string;
  case_id: string;
  stage: string;
  status: string;
  generation: number;
  attempts: Attempt[];
}
export type LogBlock = {
  task: string; generation: number; status?: string; title: string; text: string; updated?: string; truncated: boolean;
};
export interface LogReply extends TextReply {
  tasks?: LogTask[];
  blocks?: LogBlock[];
  updated?: string;
}
const stages: Record<string, string> = { prepare: '批次准备', aggregate: '评分与报告', rescore: '重新评分' };
const states: Record<string, string> = {
  running: '运行中', succeeded: '已完成', failed: '失败', queued: '排队中', cancelling: '停止中',
  cancelled: '已停止', expired: '执行中断', interrupted: '执行中断',
};
export const statusName = (state: string) => states[state] ?? state;
export const taskName = (task: LogTask) => stages[task.stage] ?? task.case_id;
export const tone = (status: string) => {
  if (['failed', 'expired', 'interrupted'].includes(status)) return 'error';
  if (status === 'succeeded') return 'success';
  if (status === 'running') return 'processing';
  return 'default';
};
export const clock = (value?: string) => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—';

export function localTime(text: string) {
  return text.replace(/^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\]/gm,
    (_, stamp: string) => '[' + new Date(stamp).toLocaleTimeString('zh-CN', { hour12: false }) + ']');
}

export function displayTrace(line: string) {
  if (!line.startsWith('[model-trace] ')) return line;
  try {
    const event = JSON.parse(line.slice('[model-trace] '.length));
    const ids = [event.trace_id && 'TraceID ' + event.trace_id, event.request_id && 'RequestID ' + event.request_id];
    const error = event.error_kind === 'stream' ? '模型流返回异常'
      : event.http_status ? 'HTTP ' + event.http_status : event.error_kind || '工具输出';
    return [clock(event.timestamp), stages[event.stage] ?? (event.stage === 'case' ? '代码检视' : ''),
      event.case, error, ...ids, !ids.some(Boolean) && '未获取请求标识'].filter(Boolean).join('  ·  ');
  } catch {
    return line;
  }
}
