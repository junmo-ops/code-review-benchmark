# T01 · 用户任务、覆盖与验证记录

2026-12-12 · ab04c8d。读法为“用户怎样才算完成 → 当前路径和观察 → 尚需人工介入的地方”。**实测**指本机 Chrome 与隔离服务；**响应模拟**指浏览器额外替换指定接口；**静态**为页面、服务和领域约束核对。编号见[缺口报告](product-gap-report.md)，部署差异见[地图](product-capability-map.md)。

## 工作路径

|场景与成功标准|操作及当前结果|覆盖与证据|
|---|---|---|
|S1 首次接手，能准备第一份配置|指南→模型配置→新增、编辑、刷新、删除；工具页确认套件准入，再选检视和裁判。连接试验与保存分开。|部分。实测 theme-and-navigation、model-crud。服务已预置模拟模型，未验证空白部署或真实连通；旧指引见 9。|
|S2 准备可重复的数据|仓库页登记本地 Git，导入两例清单，上传中刷新、重选原包，继续导入并改名。缺失来源映射得到错误，换页后不残留。|实测 repository-refresh、case-crud、error-isolation-and-delete-feedback。建批前逐例查提交仍需原清单，见 5。|
|S3 日常跑一批 AACR|新建→创建并启动→查看进度和日志→刷新查看中文报告。成功模型两例均完成。另走仅保存→选 demo-ok 检视→评分已有答卷，范围只含该例。|实测 full-workflow、save-config-single-case-score-download。模拟返回空意见，完整答卷仍有效。|
|S4 重复实验，控制单一变量|保留旧批次，另建同清单、同工具、同预算的新批。稳定性模式关闭平台自动补跑。修改目录配置后排队批次继续使用原模型。|部分。冻结实测 queued-model-config-snapshot。复建与目的选择依据 CreateRun.tsx、CreateFields.tsx、webui/creation.py，见 3。|
|S5 对比工具、模型或 Skill|批次列表选择合格批次，检查计划、已评分、裁判、首次完成与已记录用量；历史实验另按共同集查看。|部分。专项 A、B，见 1、2、7。历史组钻取仅静态，Experiments.tsx。|
|S6 部分失败，决定是否付费重跑|从案例列表和日志分辨失败与空答卷。模拟一例持续失败，另一例评分；504 首次失败后重试两例完成。补齐失败例后旧评分范围仍锁定，拒绝覆盖。|实测 partial-failure-scoring、504-retry、repair-failed-case-score-lock-feedback。补齐答卷不等于更新已发布分数。|
|S7 停止、排队与恢复|慢任务执行时取消后继任务，仍可导入。首例落盘后中断 Worker，确认后续跑，原文件字节不变。主动停止再继续也跳过完整答卷。|实测 queue-cancel-and-import-during-run、worker-interruption-resume、user-stop-continue-same-batch。集群租约接管和服务端原任务查询仅静态。|
|S8 历史追溯与结果分享|查找分页批次、进入报告、下钻案例。保存日志和完整 Markdown，查看摘要与明细。复核室按评分记录和意见切换。|部分。实测 run-list-pagination-and-search、historical-report-browser-back、report-summary-and-details、单例下载。复核定位见专项 C；对比留档见 7。|
|S9 清理资源又保留可读结果|有可用清单引用时删除仓库被拒；运行中删除受阻，允许更新版本。任务结束后删除模拟清单及仓库，再打开旧报告。|实测 error-isolation-and-delete-feedback、running-resource-delete-and-version-update、resource-deletion-history。未实测删除后重新执行，影响按静态分支判断，见 4、8。|
|S10 维护 Skill 版本|上传完整包→查看配套文件→下载核对 SHA-256；改变内容新增版本，重复原包不增加版本，含不安全路径的包被拒。|实测 skill-version-import。未执行包内脚本或真实 DSH，组合身份见专项 B。|
|S11 换裁判或恢复未完评分|集群在评分进度选继续原评分、更新发布或另存新批次。只要需要保留旧结果作为独立对照，就选另存。|静态。RunActions.tsx、RunDetail.tsx 的 scoreDescription、scheduling/rescore.py。按可用证据与阻断原因判断，不能套用到本地单实例。|
|S12 专项测评与只读交接|MCR 看多轮状态，c-CRAB 看发布测试。只读访问查看已有记录，写入受服务端角色限制。|静态。presentation.ts、RunProgress.tsx、webui/wsgi.py。未在真实身份网关测试，未执行修复任务。|
|S13 管理运行空间|仓库 ZIP 处理后及时下载。集群进入维护→等在途任务结束→预览→确认清理→主动退出。|静态。ZipTool.tsx、features/cos 下清理组件及 scheduling/cos_cleanup.py。预览有效期 15 分钟，每次最多 1000 项，保留近期 24 小时对象；未操作真实桶。|

## 四组补充观察

**A · 浏览器与本地 API。** 从 /api/workbench/runs 按已发布评分数选择批次，以两个 key 打开 /compare 并展开条件。探索数据中编号末尾 3a6730dc 和 11c998b9 均有两份答卷，已评分分别为 2/2 和 1/2，后者补跑后保持旧评分范围。两侧 F1 均为模拟值 1.00。提示纳入范围不同，页面未列出差集或共同集成绩。早一次按完成数临时选取的链接出现“所选批次不存在或缺少评分结果”，未确定当时的发布状态，未列为独立问题。

**B · 响应模拟与函数复现。** 只读浏览器拦截 workbench/runs 和 run-comparison，给两批各 3 个计划、2 个已评，已评为 x/y 和 x/z，组合为 a+b 和 a+c，均无单一 Skill 名称。表中两列均为 DSH + Skill、2/3、F1 0.50，展开后能看到注入的范围告警，无成员差异和交集列表。此处只验证展示，独立调用后端条件函数的结果见问题 1。另只替换 state 的 cluster_mode 为真，操作员上传清单行删除按钮仍可用，未点击删除，集群拒绝行为仅据守卫代码。

**C · 响应模拟。** 使用常规回归批次末尾 130016a0，打开 /runs/detail 的 review 页签、demo-ok 案例，仅将 run-case 响应替换为两轮各三条可辨识意见。选择第二轮、意见 03，确认显示 two-opinion-3，刷新后显示 one-opinion-1、意见 01。前后 URL 均仅含 run、tab、case。该观察验证前端定位，不验证裁判计算或持久化丢失。

**D · 统计函数与临时记录。** 先模拟仅有运行中标记、无最终耗时，再模拟一次失败一次成功但用量记录不全。前者在汇总中为 0 秒，后者单例覆盖 1/1 与尝试覆盖 1/2 并存。具体输入和结果见问题 10。没有中断真实模型或改动项目批次。

## 可重复验证与边界

- 本机 Node 24、Python 3.13、Chrome 158.0.8127.109。使用 [run.mjs](../../../scripts/e2e/run.mjs) 构建独立前端，[server.py](../../../scripts/e2e/server.py) 启动回环 HTTP、临时数据目录、Git 与持久队列 Worker。[stage.py](../../../scripts/e2e/stage.py) 替换 LCR 和裁判、禁止模型阶段的套接字连接。未使用真实模型、真实 COS 或生产数据。
- `E2E_BROWSER_CHANNEL=chrome npm run e2e` 通过 14 项，场景计时合计 149.458 秒。含首块请求暂停后刷新、固定案例失败、首尝试抛 504、写 interrupt-worker 标记。对应场景分别耗时约 10.6、12.3、17.4、26.6 秒。计时含交互与等待，不代表故障持续时间。结果在本地 output/playwright/2026-12-12T12-09-12-008Z/results.json。
- `E2E_BROWSER_CHANNEL=chrome E2E_SOAK_SECONDS=20 npm run e2e:explore` 通过 35 项，含重复准备步骤，场景计时合计 539.138 秒。与常规回归分别使用隔离目录，部分时段并行。结果在本地 output/playwright/2026-12-12T12-09-30-782Z/results.json，同目录有 soak.json、scaled-queue.json 和 skill-recovery.json。以下时间包含准备与恢复。
  - [探索脚本](../../../scripts/e2e/exploration.mjs) 拦截请求，返回 HTML 503、错误结构的 200，或暂时延迟、丢弃响应；写入损坏或过期的浏览器上传记录。列表轮询失败后恢复场景 61.2 秒。Skill 分块和完成请求分别在服务端落盘后模拟连接重置，恢复各用 9.463 和 3.925 秒，各只发送一次。
  - 模拟慢模型首例完成后强制终止本地服务和运行子进程，复用目录与端口重启，检查无自动重放，再手工续跑并比对旧答卷，场景 39.7 秒。与常规回归的 Worker 标记中断不同。
  - [队列脚本](../../../scripts/e2e/scaled-queue.mjs) 用微型仓库、每批案例并发 2，两批各 50 例串行完成并取消第三批，场景 95.4 秒。导航测试排入四个两例任务，场景共 66.6 秒。20 秒预算从建批前起算，实际只有 2 次导航循环，未达到每 25 次刷新的条件，不能推断长时稳定性。
- 专项 A–C 是独立只读浏览器操作，D 使用临时数据，未计入套件总数。运行产物由脚本生成在忽略目录，不随四份文档提交。并发、耗时和用量不用于推算生产容量或模型效果。未验收 Windows、镜像、MySQL 多 Worker、真实远端、长时运行、COS 恢复与计费。
