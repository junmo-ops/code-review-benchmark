import { Checkbox, Empty, Modal, Select, Space } from 'antd';
import { useState } from 'react';
import { useWorkbench } from '../../context';
import { suiteName } from '../../presentation';
import { batchName, common, evaluatorName, groupKey, samples, scheme } from './data';
import type { Batch } from './data';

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
  const [cohort, setCohort] = useState(
    Math.max(
      0,
      groups.findIndex((g) => g.some((r) => r.key === initial[0])),
    ),
  );
  const [draft, setDraft] = useState(initial);
  const rows = groups[cohort] ?? [];
  const picked = rows.filter((r) => draft.includes(r.key));
  const valid = picked.length >= 2 && picked.length <= 6 && (!grouped || common(picked).length > 0);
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
            options={groups.map(([r], i) => ({
              value: i,
              key: groupKey(r),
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
        <span className="muted">
          选择 2–6 个有成绩的批次{grouped ? '，各批次须有共同指标' : ''}。
        </span>
        <div className="wb-picks">
          {rows.map((r) => (
            <Checkbox
              key={r.key}
              className="wb-pick"
              checked={draft.includes(r.key)}
              disabled={!draft.includes(r.key) && draft.length >= 6}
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
