import { Card, Col, Row, Space, Typography } from 'antd';
import { DatabaseOutlined, FileZipOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { Heading } from '../components/Common';

const tools = [
  { path: '/tools/cos', name: 'COS 空间整理', description: '盘点对象容量，筛选大文件，查看整理建议并导出清单。', icon: <DatabaseOutlined /> },
  {
    path: '/tools/repository-zip',
    name: '仓库 ZIP 工具',
    description: '上传仓库 ZIP，整理为最多两个分支，保留原提交，并按实际项目名生成可下载的 ZIP。',
    icon: <FileZipOutlined />,
  },
];

export function Tools() {
  return <>
    <Heading title="工具箱" description="管理测评产物占用的空间，或为仓库导入准备 ZIP 文件。" />
    <Row gutter={[16, 16]}>
      {tools.map((tool) => <Col span={12} key={tool.path}>
        <Card title={<Space>{tool.icon}{tool.name}</Space>}>
          <Typography.Paragraph>{tool.description}</Typography.Paragraph>
          <Link to={tool.path}>打开工具 →</Link>
        </Card>
      </Col>)}
    </Row>
  </>;
}
