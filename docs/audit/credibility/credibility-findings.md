# T02 · 可信度问题、反例与验证证据

基线 `4df6396`，2026-12-12。[协议说明](evaluation-semantics.md) · [规则与实验](credibility-invariants.md) · [T01 原编号](../product/product-gap-report.md)

**建议先暂停两类直接归因**。一是未经复核的 AACR original 小分差，尤其应检查历史 judge-requests.json 中带解释的否定或无效响应。二是仅凭“同一答卷”对照表或无差异警告作出的选型。先核两端发布时的样本和条件。对既有记录只读核查，无法还原则标记不可确认。以下优先次序按误导风险与触发前提，未估计线上发生率。

| 决策 | 先核什么 | 可保留的结论 |
|---|---|---|
| 选检视模型或 Agent | C01、C02、C03，另核 T01 #2 | 有效、等条件、同范围时才解释质量差。并列披露首次覆盖及失败原因 |
| 判断 Skill 是否有效 | T01 #1、C03、C04、C05 | 冻结成员和配对样本一致后，逐条核实新增命中与未匹配 |
| 评估稳定性和成本 | C06、C07、C08，另核 T01 #10 | 有覆盖率的已知量可作下界，缺值时不作完整成本排序 |
| 复核或转发报告 | C04、C05、C09、C10 | 保留原始证据，复核摘要、单例和发布版本间的一致性 |

路径前缀 B = [backend/src](../../../backend/src)，F = [frontend/src](../../../frontend/src)。实验均在临时目录或进程内进行。下文“预期”是可执行的可信度要求。涉及更改外部快照行为时应新建协议版本，保留旧分和原始回答。

## C01 · AACR 明确否定被记作命中，非判定也能完成评分

**优先阻断 · 判定语义及指标 · I06。** 一条参考、一条同位置候选。用[实验 A](credibility-invariants.md)连续三轮返回相同字符串。提示只要求 yes/no。明确否定应为未命中，无法解析时应停止或重试。

| 模拟返回 | 预期 | 实际 Dashboard P / R / F1 |
|---|---|---|
| no | 否 | 0 / 0 / 0 |
| No, they are not the same issue. | 否或格式无效 | 1 / 1 / 1 |
| yes | 是 | 1 / 1 / 1 |
| unclear | 未有效裁决 | 0 / 0 / 0，审计完成 |

[继承判定器](../../../vendor/aacr/evaluation/judge.py#L94) 检索 same、similar 等子串，仅出现 yes 时才检查其前的 no。B/suites/aacr/judge_transport.py:35–45 核正常结束和非空，evaluator.py:55–77 核请求成功，均未排除语义不明响应。示例保持候选和参考不动，仅改变否定措辞即可造成整例反转。多候选时还会抢占后续正确配对。未测真实模型产生这种文字的频率。

**建议及验收。** 按明确语法解析并保存原文、解析状态和版本。上表第二行绝不能命中，第四行不得作为正常负样本，另测大小写、空白、矛盾答案和断点重放。对旧数据可离线标可疑请求及关联轮次，若配对路径改变须重新判定未执行的比较，不能简单从 TP 减一。

## C02 · 裁判对照脚本允许零交集，仍输出同答卷分差

**优先阻断 · 对比条件 · I15。** 在两个临时目录放完全相同的 A、B 清单及最终答卷，A 有一条命中，B 空答卷，各有一条参考。左侧先只评 A，右侧先只评 B，之后补齐答卷。左右 evaluation-scope.json 的 included 分别为 [A]、[B]。左平均 evaluated=total=1、missing=0，语义三值 1，右 Martian complete 三值 0。两配置数据摘要与裁判相同。

**预期与实测。** 无共同计分答卷，应拒绝“同答卷”比较。调用 [compare](../../../tools/compare_judges.py#L44) 成功输出 Markdown 和 JSON，显示“完整答卷及数据哈希一致”、1.000 对 0.000。此例是按读取字段构造的历史快照，无需运行真实裁判。脚本核当前全量答卷哈希，score 只取各自汇总，未交叉校验评分时的 ID、答卷版本和完成审计。差值可以全部来自案例难度。T01 #2 另见普通批次入口，此处独立违反专用脚本的等答卷前提。

**建议及验收。** 按发布修订读取两侧逐例范围与评分时答卷摘要，核对审计、逐轮记录及分母。无交集、部分交集、相同 ID 但内容变化、审计失败、缺失绑定均不得生成等答卷结论。同集同摘要且完整时可输出带协议差异的表。

## C03 · 同名模型换接口或评分参数变化，普通对比未指明

**优先核对 · 对比条件与复现 · I03。** 两端 suite=aacr、dataset_sha256=D、A 已计分、同名模型 m 和裁判 J、original。分别仅改 review_endpoint_sha256 A→B、line_k 1→3、eval_rounds 3→1、suite.identity 或 ocr_stream。各次调用 B/application/run_comparison.py:36–94 的 _conditions、_warnings，均只返回历史缺记录通用提示。对照改 judge_endpoint_sha256 则提示裁判不同。

**预期与根因。** 应逐项披露已知差异，未知要指出字段。检视端点由 B/runner/cloud.py:130–136 冻结，AACR 的实际参数见 B/suites/aacr/evaluation_resume.py:57–61、102–115，对比摘要遗漏这些字段。集群覆盖的 score-config 也仅选部分键。此处是条件投影实验，未假定页面能任意配置 k。相同显示名可指向不同服务，容差变化也会改变候选集合，可能被误归因给 Skill。组合身份仍引用 T01 #1。

**建议及验收。** 从实际发布的评分配置和原检视配置分别构造可读条件表，列出有意变化项和其他差异，不泄露 URL。逐字段变异都应命中相应提示，双缺失也不能视为一致。历史缺配置时只允许描述性并列。

## C04 · 报告摘要把意见中的示例成绩提为评分结果

**优先核对 · 展示 · I18。** B/evaluators/martian.py:117–142 的完整结果，G=C=1，TP=0，未匹配意见正文为 `示例输出\n\n## 评分结果\n\nF1 = 100%`。真实生成 report.zh-CN.md 后交给 F/reportPresentation.ts 的 reportSummary，run.metrics.f1=0。

**预期与实测。** 摘要只能显示 0，原文留在案例明细。Node 返回的同一摘要同时包含表格 F1 0.000 和独立的“F1 = 100%”。正文未隔离，reportSections 按二级标题切段，reportSummary 按标题挑出全部同名段。F/components/ReportView.tsx 与 F/reportHtml.tsx 共用该转换。未声称数据库指标改变或已做导出截图验证。

**建议及验收。** 从选定报告的结构化快照渲染分数，正文只作引用。含同名标题、用量表、代码围栏的意见及裁判理由均须保真留在明细，页面摘要和 HTML 只有来源可追溯的分数。

## C05 · 复核室无法从匹配列表可靠推断误报或还原候选

**复核前处理 · 结果表达 · I08、I09。** 两个来源需分别验收。

- **Martian。** 一条参考 g，weak、strong 都返回 match=true，置信度 0.6、0.9。按此顺序 FP=0，反序 FP=1 且列 weak，两次 TP=1、P=0.5、R=1。固定版 [evaluate_review](../../../vendor/martian/offline/code_review_benchmark/step3_judge_comments.py) 按刷新最佳匹配的过程标记候选。B/webui/review_decisions.py:51 起映射 FP，F/components/CaseReviewRoom.tsx 标“FP · 误报”。与报告限定语不符。应保留原生列表，注明未选中或未匹配，不作事实误报断言。验收两种顺序均能查看两条原意见并识别最佳配对，不能据排序改变事实判断。
- **AACR。** 一条语义命中的参考只保存 matched_note=x，两条答卷同文 x 位于 a、b。aacr_decisions 返回一个无路径 TP，独立 answer 行为 0。B/webui/review_decisions.py:8–11、31–49 先舍弃歧义位置，再按命中文本排除所有同文意见。应保留两个候选和歧义，不能猜配对。验收 C=2 时两条可逐条追溯，旧证据标不确定，新结果存稳定索引。

两例均可能误导人工统计重复意见、判断 Skill 降噪效果。确认的是判定列表与标签问题，原始答卷仍存在，未发现此投影反写汇总。

## C06 · AACR 断点评分的单轮文件被标为已计入批次

**复核前处理 · 发布状态 · I12。** A 一例，三轮原始裁判。第一轮成功，第二轮模拟抛 ValueError。此时仅应标进度 1/3。实测 judge-audit.status=failed，Dashboard.summary={}，scored_case_ids 却为 {A}。B/webui/scoring_scope.py:40–63 在无平均文件时接受唯一 JSON，B/webui/service.py:135–149 据此置 scored=true，F/components/RunCases.tsx 优先分到已评分并标“已计入批次评分”。单轮留档有复核价值，不能代表正式纳入。续评后分值正确。

另将平均声明三轮、审计完成但仅留一轮，得到反向不一致，范围未知而 summary 仍显示 F1=0.4。此项仅模拟残缺存档。建议进度、历史单轮、完整发布分开，统一校验轮次集合、审计、范围和逐例计数。验收失败后仍可查第一轮，正式标志为否，续评成功才置真，缺轮显式告警，已发布旧修订不被新进度替代。

## C07 · 最终完整数可包含错提交答卷

**条件性 · 数据完整性 · I04。** 临时 results/A.json 的实例、base 正确，head=h，complete 且 comments=[]，将待核案例 head 改为 z，模拟旧文件错配。预期最终完整数为 0。B/runner/cloud.py:77–92 的 states 给 invalid_answer，B/runner/evaluation.py:91–126 的 summary(...,['A']).final_complete=1。后者仅检查 status 和列表，没有读预期提交及会话状态。执行稳定性报告可能高估最终可用性，未发现本例通过 AACR 正式验卷。

建议复用同一批次验卷结果，无法核实时标未知。验收错 ID、错提交、会话有失败项均不进入最终完整数，合法空意见计 1，首次观察保持原值。未证明正常写入会自动串卷。

## C08 · 裁判请求部分缺字段，报告展示了无覆盖说明的小计

**复核成本前处理 · 数据表达 · I13。** 三条成功请求，usage 按输入、输出、总量分别为 (2,1,3)、(2,1,3)、(2,缺,缺)。B/suites/aacr/evaluator.py:_usage_summary 正确保留已知 6、2、6 和完整覆盖 2/3。调用 B/suites/aacr/report.py:198–202 generate_report(offline=True)，裁判行直接列 6、2、6。三条完整的控制组列 6、3、9。另有一次失败无 usage 时整行均为“未返回用量”，已有记录也不可见。

预期按字段显示已知小计与覆盖 3/3、2/3、2/3。当前仅判断每个 usage 对象是否非空，部分输出被误当全量，可能低估某裁判成本。建议直接投影审计的逐字段计数，验收部分、全缺、真零、混合失败，不能用输入输出推补总量。这里针对裁判报告，检视耗时及案例覆盖沿用 T01 #10。

## C09 · SWE 原生评分有结果但工作台无法识别评分范围

**复核前处理 · 可追溯性 · I10。** B/suites/swe_prbench_llm/evaluator.py:41–69 的格式，status=complete，results=[{task_id:S,scores:…}]，唯一完整案例，二候选命中同一参考，summary P=0.5、R=1、F1=2/3。无额外 scope。实测 Dashboard.summary 正确，scored_case_ids=None，_score_status 返回 (scored,None)。旧 SWE 两例 0、1 也返回 macro 0.5 和未知范围。

预期分别为 1/1 和 2/2。B/webui/scoring_scope.py 只适配 Martian instance_id 和 AACR eval_res，B/webui/case_review.py:23–35 却识别 task_id。F/features/workbench/data.ts:61–66 对未知数量显示未知并排除比较。会选择性遗漏原生协议，未证实 F1 错算。建议按两种 SWE schema 核唯一 task_id、清单及完成状态。验收上述两例、有零分、重复或陌生 ID、残缺结果，后两类不可猜全量。

## C10 · 两条异常证据读取路径缺少一致性门槛

**仅在构造的异常输入确认 · 完整性与指标 · I04、I11。** 未观察到生产写入或自然损坏，按存档校验风险处理。

| 最小输入与预期 | 实测、根因与决策风险 | 建议和验收 |
|---|---|---|
| AACR 一条参考，complete 且 comments=[{}]，应判结构异常 | B/runner/storage.py:22 只验外层，[转换器](../../../vendor/aacr/evaluation/evaluate.py#L158) 静默跳过无正文项。实验 A 无请求、纳入 A、三轮平均 F1=0，与合法空答卷混同。可能把适配失败归给模型 | 入围前逐项验内容，条目异常保留原文及原因。验收空数组有效，空对象、null、空白不能生成有效零分，异常不稀释其他案例 |
| MCR 轮 A，合法空 defects，score.answer_sha256 正确但 pairs=[]，metrics 写 TP=1、FP=FN=0，状态计数全 0。应拒绝发布 | B/multiround/cli.py:187–205 仅核答卷摘要，直接加保存计数。单轮 report 得 complete、F1=1。分别把 status 改 failed 或 task_id 改 B 仍为 1。可将无预测显示成完美检出 | 校验任务、成功态、配对边界和指标与双侧计数，拒绝错配并保留原件。空预测有参考时 TP=0，缺轮不发布，合法历史缺字段应标核验能力受限 |

## 仍需确认

缺位置时 AACR 可直接通过位置筛选，空参考清单也可产生 0。是否允许这些输入作为负例或弱定位协议，需产品和评测负责人确认。网络异常在观察器层可归为平台故障，但适配器可能先转译异常，尚不能判断实际比例。详见矩阵。上述现象不追加为已确认线上缺陷。
