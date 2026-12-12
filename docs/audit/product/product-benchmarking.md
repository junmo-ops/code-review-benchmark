# T01+ · 外部产品调研与能力对标

调研日期 2026-12-12，仓库基线 `a353c80`。本轮重新检查[原矩阵](product-capability-matrix.md)的判断，保留 T01 原文。[建设建议](product-opportunity-report.md)按 O 编号列出任务、成本和验证条件。T01 编号均指[既有问题](product-gap-report.md)。

**最值得带回平台的做法是区分用户整理信息的动作和改变测评条件的动作。** 批次改名、分组、隐藏可以只改变目录；取一组失败案例再运行会改变样本，必须另建批次；重复试验、失败重试、续查同一远程任务在统计上是三种不同事件。按这三个界限判断外部功能，能避免把管理便利变成历史数据变更。

## 调研口径

逐项阅读官方操作说明、界面示例与开源实现。下列点击路径来自官方材料，未登录外部租户或亲自执行外部评测。源码链接指向调研时的公开分支或官方生成源码，后续可能移动。文档中的功能不保证在所有版本、套餐和自托管环境可用。未核到的能力不记作竞品缺失。

本地核查覆盖当前页面、请求入口和读写模型。与 T01 的 ab04c8d 相比，本次基线只增加了 T01 四份文档。沿用[场景证据](user-scenarios.md)，未重跑浏览器或采集生产使用记录。场景通过只能证明路径可走，不能说明使用频率。

## 四款产品怎样完成任务

### MLflow · 用稳定标识串联运行、数据和版本

- **M1 查找。** 在 [Search Runs](https://mlflow.org/docs/latest/ml/search/search-runs/) 中用参数、指标、标签、数据集摘要等条件定位运行，API 还支持排序。一个 Experiment 可容纳多次 Run。映射到平台时，Run 接近单个批次，Experiment 更接近组织容器。按同名案例集查找与按同一内容查找应分开。
- **M2 生命周期。** [客户端源码 update_run](https://github.com/mlflow/mlflow/blob/master/mlflow/tracking/client.py#L2464-L2506) 以 run_id 定位，可更新名称。[官方生成源码 delete_run 与 restore_run](https://www.mlflow.org/docs/latest/api_reference/_modules/mlflow/tracking/client.html#MlflowClient.restore_run) 展示生命周期标记及恢复。这里借鉴可逆性，不把其删除语义等同于平台资源清理，也不引入人工覆盖执行状态。
- **M3 版本。** [Model Registry 工作流](https://mlflow.org/docs/latest/ml/model-registry/workflow/) 在版本表维护别名与标签，详情可追到来源运行。被注册的模型制品更接近平台的不可变 Skill 版本。平台模型配置只代表访问方式和模型标识，不能证明远端权重固定。
- **M4 回流。** [评测数据集](https://mlflow.org/docs/latest/genai/datasets/) 支持从 Traces 勾选记录，导入新建或已有评测集。适合借鉴候选样本收集，原始检视意见仍需人工判定才能成为参考意见。

### Langfuse · 将样本变化、实验结果和人工判断分开管理

- **L1 数据。** [Datasets](https://langfuse.com/docs/evaluation/experiments/datasets) 的 Items 页可切换版本。增改、删除和归档条目形成时间版本，模式定义不随条目版本化。可从观察列表批量加入样本。[数据集路由 duplicateDataset](https://github.com/langfuse/langfuse/blob/main/web/src/features/datasets/server/dataset-router.ts#L1439-L1499) 另建有独立名称的数据集。平台已有清单摘要，派生时还须固定提交、协议和来源，时间戳不够。
- **L2 运行与对比。** [界面实验](https://langfuse.com/docs/evaluation/experiments/experiments-via-ui) 从数据集选择版本、提示词和模型；未指定数据版本时采用最新。[实验对比](https://langfuse.com/docs/evaluation/experiments/compare-experiments) 选择基准运行，按阈值缩小范围，再并排查看单例输出与解释。平台可借鉴逐例找退步，不能用动态最新版重放旧实验。
- **L3 复核。** [Annotation Queues](https://langfuse.com/docs/evaluation/evaluation-methods/annotation-queues) 可指定复核人，将 trace、observation 或 session 加入队列，完成当前项后进入下一项。适合分离复核任务和评分证据。不能据此推定支持本平台的意见级争议裁定。
- **L4 版本选择。** [Prompt Version Control](https://langfuse.com/docs/prompt-management/features/prompt-version-control) 将版本 ID 与环境或实验标签分开。Skill 包包含资源文件，标签只宜用于选择，运行依据仍是完整包身份。

### Promptfoo · 将重复试验写成可复用输入

- **P1 日常操作。** [Web Viewer](https://www.promptfoo.dev/docs/usage/web-ui/) 的评测菜单区分改名、复制、编辑后重跑和配置下载。结果页可按失败、错误、差异、标记过滤，筛选状态进入 URL，单元格可高亮或分享。人工改分动作不适合直接移植到冻结评分。
- **P2 运行控制。** [CLI](https://www.promptfoo.dev/docs/usage/command-line/) 区分重复、恢复、重试错误；恢复沿用原运行选项并跳过已完成项。[eval 命令源码](https://github.com/promptfoo/promptfoo/blob/main/src/commands/eval.ts#L112-L128) 把断言失败和运行错误分成两种筛选条件，也支持固定抽样种子。平台判定须保留失败、未评分、完整零意见的区别。
- **P3 复用。** [配置参考](https://www.promptfoo.dev/docs/configuration/reference/) 将 providers、测试、默认测试属性等放在同一配置；[Scenarios](https://www.promptfoo.dev/docs/configuration/scenarios/) 组合参数与共用断言。平台可以复用非敏感选项，但每组收费执行仍需要独立批次身份与明确授权。

### Weights & Biases · 在大量运行中保留组织上下文

- **W1 命名。** [运行标识](https://docs.coreweave.com/products/wandb/runs/run-identifiers) 说明从 Workspace 或 Runs 的行菜单编辑显示名。[SDK 的 name 属性](https://github.com/wandb/wandb/blob/main/wandb/sdk/wandb_run.py#L725-L740) 说明名称不保证唯一，写入还有运行状态限制。不能由网页动作推断 SDK 对结束运行的权限。
- **W2 整理。** [组织运行](https://docs.coreweave.com/products/wandb/runs/grouping) 支持按组和任务类型查看；[标签](https://docs.coreweave.com/products/wandb/runs/tags) 可在表格多选后统一增删；[过滤器](https://docs.coreweave.com/products/wandb/runs/filter-runs) 可组合条件。用户可以跨组整理试验，不必移动结果文件。
- **W3 参照与停止。** [固定与比较](https://docs.coreweave.com/products/wandb/runs/compare-runs) 区分置顶和基准角色；[停止运行](https://docs.coreweave.com/products/wandb/runs/stop-runs) 在指定运行的概览执行。平台的无待测 Skill 基线是一种执行条件，用户置顶的参考批次不自动获得这种身份。

## 对照当前工作台

每行先列可借鉴的操作，再给本地实现锚点。O 为本轮独立候选。已有问题仅列 T01 编号。

|用户目标|外部参照|当前证据与适配边界|去向|
|---|---|---|---|
|跨周组织实验、修正名称|M1、M2、W1、W2、P1|[本地提交](../../../backend/src/webui/experiment_view.py#L13-L30)在创建时写显示名，[集群列表](../../../backend/src/scheduling/workbench.py#L48-L69)从任务取名称。[批次表](../../../frontend/src/features/workbench/BatchTable.tsx)并列名称与 key，选择服务于对比。|O01–04|
|新建相近配置、批量变体|P1–3、L2|[新建页](../../../frontend/src/components/CreateRun.tsx)提交一个批次。[旧实验服务](../../../backend/src/comparison/service.py#L15-L56)有单轮 LCR 多模型分组，[集群守卫](../../../backend/src/webui/cluster_routes.py)限制旧入口。不能把旧接口视作全工具实验编排。|T01-03，O08–09|
|管理案例与日常小样本|L1、M4、P2|[案例管理](../../../frontend/src/pages/Assets.tsx#L262-L323)按清单管理，[批内列表](../../../frontend/src/components/RunCases.tsx)查案例，[分步执行](../../../frontend/src/components/RunActions.tsx)选全部或单项。选择一例不改变批次计划。|T01-04、05，O10–12|
|选择模型、工具、Skill|M3、L4、P3|[模型](../../../frontend/src/pages/Models.tsx)、[工具](../../../frontend/src/pages/Reviewers.tsx)、[Skill](../../../frontend/src/pages/Skills.tsx)分别以编辑删除、启停、内容版本为主。[创建字段](../../../frontend/src/components/CreateFields.tsx)逐项展示 Skill。|T01-01、08，O05–07|
|追踪执行、处理积压|P2、W3|[批次操作](../../../frontend/src/components/RunDetail.tsx)、[队列恢复](../../../frontend/src/App.tsx)、[续跑条件](../../../backend/src/webui/resume.py)区分停止、续跑、查询；[用量观察](../../../backend/src/runner/evaluation.py)另记尝试。|T01-10，O09、16|
|从结果找到退步案例|L2、W3、P1|[首页](../../../frontend/src/pages/Home.tsx)可自动选组或手选，[对比表](../../../frontend/src/components/RunComparison.tsx)展示条件及汇总，[历史实验](../../../frontend/src/pages/Experiments.tsx)另有按组查证据的路径。|T01-02，O13–14|
|检索历史并返回工作位置|M1、W2、P1|[普通列表](../../../frontend/src/pages/Runs.tsx#L86-L100)查名称、编号、模型、协议与状态；首页另有日期、工具。目录筛选存于 [CatalogPanel](../../../frontend/src/components/CatalogPanel.tsx) 组件，对比对象通过 URL 传递。|O03、05|
|分享与人工复核|P1、L3|[复核室](../../../frontend/src/components/CaseReviewRoom.tsx)读判定，[报告](../../../frontend/src/components/ReportView.tsx)可下载。查看、转交、签收和裁定的权限与责任不同。|T01-06、07，O15|
|长期保留、退出使用|M2、L1、W2|[批次删除](../../../backend/src/webui/wsgi.py#L384-L396)限集群；[历史接入](../../../backend/src/scheduling/history.py)与[结果归档下载](../../../frontend/src/components/RunArtifacts.tsx)均不等于用户主动退役。|T01-04、08，O04、06|

旧[对比实验说明](../../对比实验.md)有创建菜单的历史描述，当前 [App 路由](../../../frontend/src/App.tsx)与[导航](../../../frontend/src/components/WorkbenchNav.tsx)提供历史实验查看。按当前页面判断可达性。仅据此无法确认用户还需要原菜单。

## 适用条件

沿用[词汇表](../../../GLOSSARY.md)、[架构约定](../../agents/execution-architecture.md)及 [ADR 0001](../../adr/0001-controlled-skill-execution-evaluation.md)、[ADR 0004](../../adr/0004-append-only-skill-publications.md)。推荐、标签、归档状态按当前目录展示，历史详情保留执行时值。Skill 组合继续引用不可变成员，测评组之间保持独立。扩展筛选要先核对本地与集群摘要中可得的字段，旧记录缺字段时应保留未知状态。方案不要求对每个列表项读取 COS 原始文件。
