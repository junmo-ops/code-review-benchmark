import { Checkbox, Empty, Modal, Select, Space } from 'antd';
import { useState } from 'react';
import { useWorkbench } from '../../context';
import { suiteName } from '../../presentation';
import { batchName, common, evaluatorName, groupKey, samples, scheme } from './data';
import type { Batch } from './data';

function selectionHint(count: number, hasMetric: boolean) {
  if (count < 2) return `已选 ${count} 个批次，再选 ${2 - count} 个即可对比。`;
  if (!hasMetric) return '所选批次没有共同评分指标，请调整选择。';
  return `已选 ${count} 个批次，最多可选 6 个。`;
}

export function BatchPicker({
  groups,
  initial,
  grouped = false,
  apply,
  close,
}: {
  groups: Batch[][];
  initial: string[];
  grouped?: boolean;
  apply: (keys: string[]) => void;
  close: () => void;
}) {
  const { state } = useWorkbench();
  const [cohort, setCohort] = useState(() => {
    const first = (groups.find((g) => g.some((r) => r.key === initial[0])) ?? groups[0])?.[0];
    return first && groupKey(first);
  });
  const [draft, setDraft] = useState(initial);
  const rows = (grouped ? groups.find(([r]) => r && groupKey(r) === cohort) : groups[0]) ?? [];
  const picked = rows.filter((r) => draft.includes(r.key));
  const hasMetric = !grouped || common(picked).length > 0;
  const valid = picked.length >= 2 && picked.length <= 6 && hasMetric;
  return (
    <Modal
      title={grouped ? '选择可比批次' : '选择比较批次'}
      open
      onCancel={close}
      okText="应用"
      cancelText="取消"
      okButtonProps={{ disabled: !valid }}
      onOk={() => apply(picked.map((r) => r.key))}
      width={640}
    >
      <Space direction="vertical" className="full-width">
        {grouped && (
          <Select
            aria-label="可比条件"
            className="full-width"
            value={cohort}
            onChange={(i) => {
              setCohort(i);
              setDraft([]);
            }}
            options={groups.map(([r]) => ({
              value: groupKey(r),
              label: [
                suiteName(state, r.suite),
                evaluatorName(r),
                r.judge_model,
                r.total + ' 例',
                (r.dataset_sha256 || r.case_set_digest)?.slice(0, 8),
              ].join(' · '),
            }))}
          />
        )}
        <span className="muted" role="status">
          {selectionHint(picked.length, hasMetric)}
        </span>
        <div className="wb-picks">
          {rows.map((r) => (
            <Checkbox
              key={r.key}
              className="wb-pick"
              checked={draft.includes(r.key)}
              disabled={!draft.includes(r.key) && picked.length >= 6}
              onChange={(e) =>
                setDraft(e.target.checked ? [...draft, r.key] : draft.filter((k) => k !== r.key))
              }
              aria-label={'选择 ' + batchName(r)}
            >
              <span>
                <strong>{batchName(r)}</strong>
                <small>
                  {scheme(r)} · {r.key}
                </small>
              </span>
              <span>{samples(r)}</span>
            </Checkbox>
          ))}
          {!rows.length && <Empty description="暂无已有评分的批次" />}
        </div>
      </Space>
    </Modal>
  );
}
