import { Collapse } from 'antd';
import { Link } from 'react-router-dom';
import { Heading } from '../components/Common';

const questions = [
  {
    key: 'upload', label: '上传时刷新了页面，怎么办？',
    children: '回到案例集管理，重新选择原来的 ZIP，可从已保存的分块继续上传。文件全部上传后，后台才开始导入；等页面提示导入完成后再创建测评。',
  },
  {
    key: 'close', label: '关闭页面会停止测评吗？',
    children: '不会。已启动的后台任务会继续执行。需要停止时，在测评批次中打开对应任务并执行停止；重新打开页面可以查看进度和日志。',
  },
  {
    key: 'failure', label: '部分案例失败了，应该怎么做？',
    children: '先打开批次的“执行日志”查看失败原因。完整答卷会保留，评分只覆盖有效答卷，失败案例不当作零分。恢复已有答卷不重新检视；服务端 Agent 的恢复是查询原任务。补跑可能再次调用模型，是否支持补跑以批次页面提示为准。',
  },
  {
    key: 'compare', label: '怎么对比两个模型或 Agent？',
    children: '分别创建测评，尽量使用相同案例、测评目的、裁判和执行条件。完成后，在“测评批次”勾选 2–6 个批次，点击“对比结果”。对比读取已有结果，不重新调用模型；条件不一致时会提示。',
  },
  {
    key: 'purpose', label: '“检视质量”和“运行稳定性”怎么选？',
    children: '想比较能否准确找出问题，选“检视质量”，允许按配置重试。想看一次执行能否完成，选“运行稳定性”，关闭平台自动补跑。两种模式都保留首次结果和后续执行记录，创建后不能切换；稳定性模式也需要核对是否与实际线上运行条件一致。',
  },
  {
    key: 'resources', label: '换案例集，需要重新上传所有仓库吗？',
    children: '不需要。案例集使用行内组织/项目名；开始测评时平台自动 clone，已有提交复用，缺少提交时 fetch。远端必须保留案例提交。',
  },
  {
    key: 'special', label: 'MCR 和 c-CRAB 与普通测评有什么不同？',
    children: 'MCR 按多轮代码变化检查缺陷状态；c-CRAB 会检视代码、尝试修复并运行测试，主要看测试通过率，不使用 F1。这两类目前不支持新的“运行稳定性”模式，先使用普通单轮案例熟悉流程即可。',
  },
];

const steps = [
  ['/cases', '准备案例', '导入案例集，核对案例数量和仓库引用。'],
  ['/models', '选择模型', '配置检视和裁判所用的模型，检查连接。'],
  ['/runs/new', '新建测评', '选择案例范围、工具和评分方式，核对后开始。'],
  ['/runs', '查看结果', '查看批次进度、失败案例、评分依据与报告。'],
];

export function Guide() {
  return <>
    <Heading title="使用指南" description="从一次测评开始，按需查看失败处理和评分说明。" />
    <div className="guide-steps">{steps.map(([path, title, desc], i) =>
      <Link to={path} key={path}><small>第 {i + 1} 步</small><h2>{title}<span>→</span></h2><p>{desc}</p></Link>)}</div>
    <section className="catalog-panel"><h2>常见问题</h2><Collapse ghost items={questions} /></section>
  </>;
}
