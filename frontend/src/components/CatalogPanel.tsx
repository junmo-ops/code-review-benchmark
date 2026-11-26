import { Input, Select, Typography } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import type { ReactNode } from 'react';
import { useState } from 'react';

interface CatalogProps<T> {
  title: string;
  rows: T[];
  placeholder: string;
  searchable: (row: T) => string;
  category?: { label: string; value: (row: T) => string };
  children: (visible: T[]) => ReactNode;
}
export function CatalogPanel<T>({ title, rows, placeholder, searchable, category, children }: CatalogProps<T>) {
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<string>();
  const needle = query.trim().toLowerCase();
  const values = category ? Array.from(new Set(rows.map(category.value))).filter(Boolean) : [];
  const filtered = rows.filter(row => searchable(row).toLowerCase().includes(needle) &&
    (!selected || category?.value(row) === selected));
  return <section className="catalog-panel">
    <h2>{title}</h2>
    <div className="catalog-toolbar">
      <Input allowClear prefix={<SearchOutlined />} aria-label={placeholder} placeholder={placeholder} value={query} onChange={event => setQuery(event.target.value)} />
      {category && <Select allowClear placeholder={category.label} aria-label={category.label} value={selected}
        onChange={setSelected} options={values.map(value => ({ value, label: value }))} />}
      <Typography.Text type="secondary">共 {filtered.length} 条</Typography.Text>
    </div>
    {children(filtered)}
  </section>;
}
