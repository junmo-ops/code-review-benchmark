import type { ReactNode } from 'react';
import './runPages.css';

export function RunPanel({ title, extra, children, className = '' }: {
  title: string; extra?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={'run-panel ' + className}>
    <header><h2>{title}</h2>{extra}</header>
    {children}
  </section>;
}

export function RunFields({ fields }: { fields: [string, ReactNode][] }) {
  return <dl className="run-fields">{fields.map(([label, value]) =>
    <div key={label}><dt>{label}</dt><dd>{value ?? '未记录'}</dd></div>)}</dl>;
}
