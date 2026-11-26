import { MoonOutlined, SunOutlined } from '@ant-design/icons';
import { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { useAppearance } from '../theme';

const sections = [
  { label: '测评总览', pages: [['/', '测评总览']] },
  { label: '测评工作台', pages: [['/runs', '测评批次'], ['/jobs', '执行记录'], ['/compare', '批次对比'], ['/experiments', '历史实验与报告']] },
  { label: '资源管理', pages: [['/cases', '案例集'], ['/repositories', '仓库'], ['/skills', 'Skill 资源'], ['/models', '模型配置'], ['/reviewers', '测评工具']] },
  { label: '工具箱', pages: [['/tools', '工具箱'], ['/tools/cos', 'COS 空间整理'], ['/tools/repository-zip', '仓库 ZIP 工具']] },
  { label: '使用指南', pages: [['/guide', '使用指南']] },
];
function sectionPage(path: string) {
  if (path === '/jobs/recovery') return '/jobs';
  if (path.startsWith('/runs/')) return '/runs';
  if (path.startsWith('/experiments/')) return '/experiments';
  return path;
}

export function WorkbenchNav({ path, viewer }: { path: string; viewer: boolean }) {
  const current = sectionPage(path);
  const section = sections.find((item) => item.pages.some(([url]) => url === current));
  useEffect(() => {
    const detail: Record<string, string> = { '/jobs/recovery': '队列恢复', '/runs/new': '新建测评', '/runs/detail': '批次详情', '/experiments/detail': '实验报告' };
    const label = detail[path] ?? section?.pages.find(([url]) => url === current)?.[1] ?? '工作台';
    document.title = label + ' · 代码检视测评';
  }, [current, path, section]);
  const { dark, setDark } = useAppearance();
  return <>
    <header className="bench-header">
      <Link className="bench-brand" to="/"><span aria-hidden="true" className="bench-logo" />代码检视测评</Link>
      <nav aria-label="主导航">{sections.map((item) => <Link key={item.label} to={item.pages[0][0]} aria-current={section === item ? 'location' : undefined}>{item.label}</Link>)}</nav>
      <div className="bench-controls">{viewer && <span>只读访问</span>}
        <button type="button" aria-label={dark ? '切换浅色皮肤' : '切换深色皮肤'} onClick={() => setDark(!dark)}>{dark ? <SunOutlined /> : <MoonOutlined />}{dark ? '浅色皮肤' : '深色皮肤'}</button>
      </div>
    </header>
    {section && section.pages.length > 1 && <nav className="bench-subnav" aria-label="分区页面">{section.pages.map(([url,label]) => <Link key={url} to={url} aria-current={current === url ? 'page' : undefined}>{label}</Link>)}</nav>}
  </>;
}
