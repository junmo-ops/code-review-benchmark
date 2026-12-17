# Code Review Benchmark

工作台默认免登录，打开地址即可使用。容器默认 `BENCH_AUTH_MODE=none`，旧 `basic` 配置也按免登录处理；显式配置的 `proxy` 网关认证仍保留。

代码检视测评工作台。前端使用 React、TypeScript 和 Ant Design；Python 后端提供页面、API、测评任务执行、评分及 COS 存储。生产环境由同一个 Python Web 服务提供页面和 API。

普通单轮测评可选择“检视质量”或“运行稳定性”，后者关闭平台自动补跑并独立保留首次执行结果。适用范围、已知用量口径及线上配置边界见[测评模式](docs/测评模式.md)。

## 项目结构

```text
code-review-benchmark/
├── frontend/                  React 页面与 Vite 开发配置
│   ├── src/                   页面、组件、hooks、接口类型
│   └── package.json           前端依赖与构建命令
├── backend/
│   ├── src/
│   │   ├── application/       提交校验、执行计划、任务执行与分页查询
│   │   ├── webui/             API、任务队列、模型与资源管理
│   │   ├── runner/            进程、Git、存储和公共运行契约
│   │   ├── reviewers/         LCR、服务端 Agent 等检视工具适配
│   │   ├── suites/            案例集加载与原始评分适配
│   │   ├── scoring/           评分扩展与版本校验
│   │   ├── evaluators/        通用裁判适配
│   │   ├── comparison/        多模型对比
│   │   ├── multiround/        MCR 多轮执行
│   │   ├── executable/        c-CRAB 执行验证
│   │   ├── framework/         案例导入与协议
│   │   ├── benchmark/         测评记录与分析
│   │   └── deployment/        服务启动和 COS 恢复/备份
│   ├── pyproject.toml         Python 包、版本及命令入口
│   ├── requirements.txt       统一后端依赖
│   └── Dockerfile             后端镜像（构建 React 并由 Python 提供页面）
├── scripts/                   跨平台安装、启动与停止
├── tools/                     案例打包、导入、诊断和项目校验
├── data/                      案例配置、官方标注和来源说明
├── vendor/                    固定版本的第三方基准源码
├── deployment/                行内部署配置与说明
├── docs/                      操作指南与技术文档
├── examples/                  示例输入和报告样例
├── runtime/                   本地运行数据（自动创建，排除出 Git）
└── package.json               项目级命令
```

没有旧运行数据的工作区，批次、案例资源、日志和缓存默认写入 `runtime/`，模型配置写入 `runtime/models/`。仓库根目录的 `agent.json` 是随代码发布的服务配置。容器仍按部署配置中的 `BENCH_DATA_ROOT` 和 `BENCH_CONFIG_ROOT` 读取数据。安装环境（如 `.venv/`、`lcr/` 和 `runtimes/`）各自保留独立目录。

含旧运行目录或案例登记表的工作区在迁移前仍使用原数据目录。迁移时先停止工作台、Worker 和 CLI 测评，执行以下命令。Windows 使用 `.venv\Scripts\python.exe` 替换 Python 路径。

```bash
.venv/bin/python tools/migrate_local_runtime.py
.venv/bin/python tools/migrate_local_runtime.py --apply
```

第一条命令预览移动清单，第二条在本地重命名目录。遇到同名目标或关联 Git 工作树时停止，先处理冲突再执行。批次文件内容和模型配置原样保留。历史批次保留已冻结的设置，原来指向项目根目录 `repos/` 的引用会定位到迁移后的目录。

安装资源校验清单集中在 `deployment/assets/`，旧 DSH 传输包说明及恢复入口在 `deployment/legacy-transfer/`，已提交的报告样例在 `examples/reports/`。增量包的删除清单随 ZIP 交付。


## 首次准备

推荐 Node 22.22、Python 3.12 和 Git。开发环境的 Python 范围为 3.12–3.14，生产镜像固定 3.12；包元数据和项目检查使用同一范围。在项目根目录执行：

```bash
npm run setup
```

此命令创建 `.venv`，安装后端 Python 包及前端锁定依赖。它使用当前电脑配置的 Python/npm 包源，不调用模型。行内请先配置公司包源。LCR 与案例仓库资源按 [操作文档](docs/README.md) 准备。

### 内外网依赖源

前端共用一份锁文件，不需要进出公司时改文件或升级依赖。锁文件中的 `registry.npmjs.org` 是 npm 的标准源标记，实际下载使用安装时配置的 registry，见 [npm 官方说明](https://docs.npmjs.com/cli/v11/using-npm/registry/)。安装保留完整性校验，不会在公司镜像失败后自动回退公网。

先用 `npm config get registry` 确认当前源。已有正确配置时，直接执行 `npm run setup`；也可以只为本次安装指定源（Linux/macOS）：

```bash
# 公司外环境
NPM_CONFIG_REGISTRY=https://registry.npmjs.org/ npm run setup

# 公司内环境，只通过公司镜像安装 npm 依赖
NPM_CONFIG_REGISTRY=http://central.jaf.cmbchina.cn/artifactory/api/npm/group-npm/ npm run setup
```

PowerShell 使用 `$env:NPM_CONFIG_REGISTRY = '源地址'` 后执行 `npm run setup`。Python 的 pip 源独立配置，行内需同时配置公司 Python 镜像；npm 配置不会改变 pip 源。Dockerfile 原有公司镜像配置保持不变。

依赖更新时仍须保留标准 npm 下载地址、完整版本和 integrity，不能把本机镜像地址写回共享锁文件。`setup` 和 `check` 会拒绝缺版本的占位条目或固定到特定镜像的地址。遇到 `EINTEGRITY` 应核对镜像包和可信源，不要关闭校验或临时改版本绕过。

如果系统默认 Python 不是 3.12，首次创建环境时可用 `BENCH_PYTHON=python3.12 npm run setup`。已有 `.venv` 不会自动替换；虚拟环境必须是本机创建的目录，不能复制其他机器的绝对路径链接。

`npm run verify` 包含真实 `npm ci` 的本地镜像回归，验证普通路径、公司 Artifactory 路径和完整性失败阻断；测试不访问真实公司镜像，不能代替行内网络和镜像构建验收。

## 启动

开发模式：

```bash
npm run dev
```

本机工作台默认使用单实例和本地存储，无需 MySQL、COS 或单独启动 Worker。项目根目录存在 `cluster.local.json` 时按该文件连接集群，配置错误会停止启动。行内部署继续使用 `deployment/cluster.json`。

同时启动 Python API 和 Vite，浏览器打开 `http://127.0.0.1:5173`。前端修改自动更新；后端修改后重启。可用 `BENCH_API_PORT`、`BENCH_FRONTEND_PORT` 修改默认端口，启动器自动同步代理地址。Ctrl+C 停止本次前后端及 API 所管理的任务。

使用编译后的页面：

```bash
npm run build
npm start
```

浏览器打开 `http://127.0.0.1:4173`。Python 本地工作台同时提供编译后的 React 页面和 API。Windows 和 Mac 使用同一组命令；根目录双击脚本也调用 `npm start`。

## 测评工具管理

在「资源管理 → 测评工具」启用或停用工具。新建测评只列出已启用且适用于所选案例集的工具。开关用于新批次，已有批次保留原工具身份。集群按 scope 在 MySQL 保存开关，本地保存在运行数据目录。

本地单实例支持阿里 OpenCodeReview CLI v1.12.9。安装命令为 `npm install -g @alibaba-group/open-code-review@1.12.9`，已安装的机器可以直接选择该工具。使用独立原生程序时可用 `BENCH_OCR_BINARY` 指定其路径。检视使用页面选择的模型配置。行内服务和集群不提供此工具，也无需安装该包。

## 常用命令

| 命令 | 用途 |
| --- | --- |
| `npm run setup` | 安装前后端依赖 |
| `npm run dev` | 同时启动开发前端和 API |
| `npm start` | 启动 Python 工作台，提供编译后的前端和 API |
| `npm run backend -- --port 8765` | 单独启动本地 API |
| `npm run frontend` | 单独启动开发前端，后端需另行启动 |
| `npm run build` | 前端类型检查和生产构建 |
| `npm run check` | Python 语法、目录和函数复杂度，前端与脚本 lint，TypeScript 类型检查 |
| `npm run verify` | check、前端生产构建、现有 Node 离线回归和 Git 差异检查（不含已删除的后端单测） |
| `npm run e2e` | 本地浏览器业务回归，使用模拟执行器，不调用真实模型或 COS |
| `npm run e2e:explore` | 上传、队列、异常恢复与持续交互的故障探索 |
| `npm run cli -- --timeout-seconds 900 status --run-id 批次编号` | 调用原测评命令行 |

安装后的后端还提供 `bench-api`、`bench-cli`、`bench-cloud`、`bench-mcr`、`bench-ccrab` 命令，使用前需激活 `.venv`。后端包依赖仓库内的 `data/` 和 `vendor/`，生产镜像包含这些资源。

## 部署

**要部署 DSH + Skill，请从 [DSH 部署操作单](deployment/DSH部署操作单.md) 开始。** 它列出当前缺项、依赖准备、流水线填写值和发布成功标准。只更新源码并不会自动启用 DSH。

- 镜像：`backend/Dockerfile`，构建上下文为项目根目录。
- 镜像构建阶段使用 Node 22 编译 React；运行阶段由 Python 同时提供页面和 `/api`。
- 平台只需一个 Web 服务单元，现有访问域名直接指向后端服务。
- 模型、认证、COS 和任务执行配置继续由后端管理。

详见 [单服务部署](deployment/单服务部署.md)。从旧项目更新时，根目录 Python 入口及 Dockerfile 已迁移，需要同步移除行内仓库的旧文件，并把流水线 Dockerfile 路径改为 `backend/Dockerfile`。

历史批次的运行记录与日志保留。适配器源文件位置调整后，旧批次可能触发既有版本一致性保护；新测评使用新目录冻结版本，不自动放宽旧批次评分校验。

本地与生产共用 `webui/wsgi.py` 的 Flask 路由，本地入口只负责回环 HTTP 传输和会话校验。`application/` 分别管理提交校验、命令计划、执行过程和查询；Dashboard 保留兼容入口，评分仍由原案例集和裁判适配器负责。队列恢复在同一 SQLite 事务中标记中断任务并设置恢复屏障，领取任务也在事务内检查屏障。

页面轮询使用 `/api/state?view=summary`；批次列表使用 `/api/runs?page=1&page_size=10&suite=&search=`，详情使用 `/api/run?key=批次标识`。列表先用轻量元数据索引完成过滤和分页，每页最多 100 条，只有当前页读取案例和评分摘要。元数据按配置文件时间戳与大小更新，仍需枚举批次配置文件；不扫描其他页的案例结果。摘要缓存最多 4096 条、最长 30 秒，文件或任务状态变化会使缓存失效；慢速文件读取不占用摘要缓存锁。历史实验在精简状态中只返回基本信息，打开详情后通过 `/api/experiment?key=实验标识` 读取该实验的完整报告。缓存仅用于列表展示，详情和执行前的版本检查仍读取当前数据。旧 `/api/state` 完整响应继续兼容脚本。

多模型对比的代码指纹已修正为包含 `backend/src/comparison/` 的真实实现。旧实验仍可查看报告；冻结指纹不匹配的实验不能继续执行，应新建实验，不将历史实验自动迁移到新协议实现。

开发校验和 ZIP 交付统一流程见 [开发校验与交付](docs/开发校验与交付.md)：改动后运行 `npm run check`，发布前运行 `npm run verify`，未提交改动包使用 `npm run package:changes`。
