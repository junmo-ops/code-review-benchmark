# T01 · 产品能力地图

2026-12-12 · 基线 `ab04c8d` · 工作台及其直接使用的服务、CLI 与调度能力。本文为静态核对。[对象矩阵](product-capability-matrix.md) · [任务与实测](user-scenarios.md) · [缺口及优先级](product-gap-report.md)

平台的决策单位是**测评批次**。一次检视方案可以涉及多份 Skill，但仍只产生一组答卷。换被测条件要另建批次。换裁判可以复用完整答卷。比较既有结果不应触发执行。当前最容易丢失信息的交接点是从旧批次发起新实验、从多批成绩提炼结论、把结论交给另一位复核者。

## 从输入到结论

1. 操作员选择案例协议与清单。清单包含案例、仓库引用和提交范围，MCR 还包含轮次。多个清单可共享仓库。内置文件、上传清单、仓库历史各有独立的保留周期。
2. 选已启用的被测工具，独立绑定检视和裁判角色、评分协议、测评目的与预算。模型目录可修改。创建时保存批次身份与配置，后续目录修改不等于修改批次。仅保存配置也产生任务和批次。
3. 一个批次先后关联多个任务。任务推进准备、检视、评分、报告等阶段。一个案例可以经历多次尝试，远程查询和工具内部恢复有各自语义。进程成功还需通过答卷校验，零意见可以是完整答卷。
4. 评分读取有效答卷并保留纳入范围、轮次和依据。已答、已评分、计划数分别核对。报告关联已发布的评分。复核从批次下钻到案例、评分记录、意见、代码差异。缺证据时保留缺失状态。
5. 批次对比读取各批已发布成绩。历史实验另有实验、组、共同评分集与证据。运行归档用于下载，删除平台记录和清理底层对象是两个动作。

## 入口清单与实现定位

路径均相对仓库。F = `frontend/src`，B = `backend/src`。路由见 [App.tsx](../../../frontend/src/App.tsx)、[导航](../../../frontend/src/components/WorkbenchNav.tsx)，HTTP 注册见 [wsgi.py](../../../backend/src/webui/wsgi.py)。表中接口省略 /api 前缀。目录和批次的类型见 [types.ts](../../../frontend/src/types.ts)。

|页面|用户可做什么，结果流向哪里|请求与关键实现|
|---|---|---|
|/、/guide|总览进入批次和对比，指南引导准备、执行及排障。会话在代理模式区分 viewer 与 operator，本机默认使用操作员身份，部署可限制写入|session、state、workbench/runs，F/pages/Home.tsx、Guide.tsx，B/application/workbench.py|
|/cases|查协议、数量、来源，分块导入、重新选文件续传、放弃断点、改上传项名称、删除或带清单新建|`uploads/*`、cases/imports、cases/manage，F/pages/Assets.tsx，B/webui/resumable_uploads.py、case_assets.py|
|/repositories|登记 Git、更新、查看当前和历史指纹、删除。新导入的纯案例包也可在执行时自动准备仓库，混合来源按清单绑定；远程 Agent 直连自行取代码|repositories/git、repositories/manage，F/pages/GitRepositoryImport.tsx，B/webui/automatic_repositories.py、repository_sources.py|
|/skills|完整 ZIP 导入、按名称或指纹查版本、看文件和下载原包、集群可删除未引用版本。DSH 创建时选基线或引用版本集合|skills、`uploads/*`，F/pages/Skills.tsx，B/webui/skill_assets.py、skill_append.py，B/reviewers/dsh_skill/selection.py|
|/models、/reviewers|配置名称、端点、模型和密钥，单独测试连接，控制新批次可选工具。停用工具不抹去旧结果|profiles、profiles/test、reviewers/&lt;key&gt;，F/pages/Models.tsx、Reviewers.tsx，B/webui/profiles.py、reviewer_catalog.py|
|/runs/new|配置预览，保存或创建并启动，提交结果不明时先查任务|jobs、state，F/components/CreateRun.tsx、createOptions.ts、F/creation.ts，B/webui/creation.py、B/application/submissions.py|
|/runs、/jobs、/jobs/recovery|查批次或执行记录、进入日志，单实例队列中断后确认旧进程停止、解除暂停，另行续跑|workbench/runs、workbench/jobs、log、recovery，F/pages/Runs.tsx、F/App.tsx，B/webui/queue.py、resume.py|
|/runs/detail|概览、案例与答卷、复核室、评分进度、中文报告、日志、原始文件。按状态提供停止、恢复、补跑、重评分、导出和有条件删除|run、run-case、jobs、stop、artifact、export，F/components/RunDetail.tsx、RunActions.tsx、RunArtifacts.tsx、ExecutionLog.tsx，B/webui/case_review.py、scoring_scope.py|
|/compare|选择 2–6 个有有效指标、已评分数大于零且未标记 simulation 的批次，展示条件警告、质量、首次完成、后续执行、耗时和 Token 覆盖|run-comparison，F/components/RunComparison.tsx，B/application/run_comparison.py|
|/experiments、/experiments/detail|浏览历史实验、分组、共同样本、单例诊断，下载 Markdown 和 JSON。创建 API 仍在，常规新建页只提交单批|experiment、comparison-case、POST comparisons，F/pages/Experiments.tsx，B/application/experiments.py、B/webui/experiment_view.py|
|/tools、/tools/repository-zip、/tools/cos|处理仓库包、下载和清理临时任务；分段扫描、筛选、导出对象清单，核对未引用项、维护与清理|`zip-tool/*`、`cos/*`，F/pages/ZipTool.tsx、CosStorage.tsx，B/webui/zip_tool.py、cos_inventory.py，B/scheduling/cos_cleanup.py|

## 测评边界

|任务|选择与限制|
|---|---|
|AACR 主测、SWE-PRBench、CodeFuse 辅测|单轮候选包括 LCR、OCR、服务端 Agent。AACR 另有 Mac Cline 单例和 DSH。新建页 AACR、SWE 可选原始或 Martian，CodeFuse 提供 Martian。不同协议分开解释。|
|MCR 多轮|直接模型或 LCR，按缺陷配对及状态变化评分，有独立 Martian 对照动作，无普通单轮预览。|
|c-CRAB|LCR、修复、发布测试，不选裁判，不按普通 F1 解读。|
|质量与稳定性|普通单轮区分目的，稳定性关闭平台自动补跑。保留首次及后续记录。DSH 基线与组合互斥，同名成员不能并用，权限、隔离、工具、版本和预算不同均限制归因。|

依据为 F/components/createOptions.ts、CreateFields.tsx、F/presentation.ts 的 runStages，B/webui/reviewer_catalog.py 的 _choices 与 _offered。实际可选范围还取决于平台、部署开关和管理员设置。网页外的 B/local.py、mcr.py、executable/ccrab.py 与 runner/cloud.py 是专项执行入口，不计为页面操作。

## 数据寿命与部署差异

- 本地由项目文件保存目录、配置、批次与日志。持久队列另存任务与进度，容器临时模式有丢失提示。DSH 新策略按尝试保留记录与原始证据，历史无台账按旧 raw 读取。LCR 会话、服务端任务回执和 DSH 尝试不能互换。见 B/runner/case_attempts.py、B/webui/worker.py。
- 集群按 scope、池、Worker 租约和任务尝试调度，MySQL 记录状态与指针，COS 保存冻结输入、可复用答卷、评分和报告等。新协议不保证保留容器完整会话或工作区。归档可按发布快照生成，历史沿用旧指针。见 B/scheduling/schema.sql、web_schema.sql、retention.py、history.py、artifacts.py。
- 集群限单轮，候选 LCR、服务端 Agent、DSH。已结束且留有准备记录的非历史 DSH 批次可补跑失败或中断案例。AACR 原始评分在留有进度等条件下可续评。另选裁判重评可成功后更新当前发布或另存评分批次。单实例队列解锁、旧实验创建和两类资源管理请求受集群拦截。见 B/scheduling/case_retry.py、rescore.py、B/webui/cluster_routes.py。
- [领域约定](../../../GLOSSARY.md)与 [执行架构](../../agents/execution-architecture.md)优先用于解释术语。ADR 0001–0003 的单版本、只读、重试及发行假设已有演进，不能据此推定当前权限或隔离。ADR 0004 的追加发布仅针对 Skill。旧[工作台说明](../../测评工作台.md)称网页不可编辑密钥，[Git 说明](../../Git仓库导入.md)称导航已移除仓库，两处与当前页面不符。


## 失败后的操作选择

|现场信号|可做的事|核对点|
|---|---|---|
|创建请求没有明确响应|按生成的编号查执行记录，再决定是否提交|F/creation.ts 会尝试回查状态，避免无条件重复创建。|
|单轮 LCR 取消或中断|确认旧进程停下，检查 Worker 就绪与批次锁，再继续未完成案例|B/webui/resume.py 的 prepare_resume 限定任务状态和工具。解除暂停本身不会启动批次。|
|本地已有原始结果，缺完整答卷|先核对执行证据，尝试按案例恢复；重跑另行确认|F/components/RunActions.tsx、RunDetail.tsx。不能把恢复已有数据与重新检视的成本等同。|
|集群服务端 Agent 超时，有可查询回执|按案例继续查询原任务|F/presentation.ts 的 clusterActionBlocked、B/scheduling/recovery.py。避免另建远程请求。|
|部分案例失败，已有评分|先比已答和已评数，检查锁定原因与补跑资格|补齐答卷不会自动扩大旧评分范围。集群对可用答卷支持另存评分。|
|裁判请求中断|核对原进度文件与可续评状态，保留原配置和成功请求|B/scheduling/rescore.py、score_updates.py。不能把续评当成任意更换裁判。|
|统计记录缺失|分别核对首次观察、最终答卷、已知用量和尝试覆盖|B/runner/evaluation.py 读取 evaluation-attempts，工具证据另见 execution-attempts。缺耗时的表现见[问题 10](product-gap-report.md)。|
