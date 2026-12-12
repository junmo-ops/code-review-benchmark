# T02 · 测评语义与统计规则

2026-12-12 · 检视基线 `4df6396` · [验证矩阵](credibility-invariants.md) · [反例与决策建议](credibility-findings.md)

**结论有条件可信。** 对同一批已核实的有效答卷，可以复算各自协议里的匹配指标。要据此选择模型、Agent 或 Skill，还需核对首次可用性、实际评分集、裁判判定和执行条件。当前 AACR 原裁判存在明确否定被计为命中的反例。只有摘要或同名配置时，应暂缓排名。

## 证据层次

- **外部**指下表链接的上游材料。涉及具体算法时以本仓库 [vendor](../../../vendor) 内对应快照为准。当前上游文档不能反向证明历史批次使用了同一版本。
- **约定**来自 [测评对比规则](../../测评对比规则.md)、[测评模式](../../测评模式.md)、[裁判对比](../../裁判对比.md)、[AACR 评分恢复](../../AACR评分恢复.md)、[执行架构](../../agents/execution-architecture.md)。AACR 主测，SWE 和 CodeFuse 辅测，各自报告。单例接通不代表总体性能。
- **实现**指下述调用链及实测输出。路径从 [backend/src](../../../backend/src) 起算，前端从 [frontend/src](../../../frontend/src) 起算。**待确认**表示协议未定或证据不足。审计建议不倒推为既有约定。

## 评分单位与外部边界

设一例有 G 条有效参考、C 条有效检视意见、H 个协议认定的命中。常用 P=H/C，R=H/G，F1=2PR/(P+R)。下列实现常把零分母返回 0。全批无可评分案例、无可观察状态、未执行测试和没有用量记录，不能用这一约定填零。micro 先加计数再算比例，macro 各例指标等权，跨轮均值按轮等权。

| 协议及外部依据 | 平台输入、匹配和单例 | 整体计算、边界及实现 |
|---|---|---|
| [AACR-Bench](https://github.com/alibaba/aacr-bench) original | 公开协议约束命中去重，本地 [继承快照](../../../vendor/aacr/UPSTREAM.json) 为 local-45bf8d4c5a67afaa，原提交未知。参考顺序遍历，按路径、side、区间距离 k 再比语义，行和语义各自维护已用生成索引，先到先得。生成侧固定 right。每条参考各最多一次命中。 | 每轮合计 H/C、H/G，各先 round 到 3 位再算 F1 至 3 位，默认同一答卷 k=1 判 3 轮，逐字段平均到 4 位。网页取语义，报告另列位置。非最大匹配。见 [judge](../../../vendor/aacr/evaluation/judge.py)、[evaluate](../../../vendor/aacr/evaluation/evaluate.py)、[pipeline](../../../vendor/aacr/evaluation/pipeline.py)。 |
| [Martian Offline 固定源码](https://github.com/withmartian/code-review-benchmark/blob/e616e849755441da38f18bf3adba2c9583b03803/offline/code_review_benchmark/step3_judge_comments.py) | 平台跳过抓取、抽取和语义去重，对结构化意见做文本匹配，不限位置，不读 diff。AACR 取参考文本，SWE 优先 substantive IDs，否则 initiating。按参考文本选高置信候选，允许一对多，重复文本可能折叠。 | 一轮，求和上游 TP、原始 C、G 后计算 P/R/F1。P 及 F1 可大于 1，禁止改用 TP/(TP+FP) 或强行截断。FP 列表不能证明事实错误。错误或 skipped 阻断。见 evaluators/{registry,martian}.py。 |
| [SWE-PRBench 数据](https://huggingface.co/datasets/foundry-ai/swe-prbench) 与 [固定评测代码](../../../vendor/swe_prbench/eval_harness) 379f0bfd | 保留人工标注与原始上下文证据，仓库检视改变官方输入条件。历史 swe_prbench 用上游分类、匹配归一化及词面回退。swe_prbench_llm 的 internal_llm_only_v1 校验双方 ID、分类和对应关系，只计 CONFIRMED，每个参考按候选顺序取首个，其余仍占 C。PLAUSIBLE 不直接判误报。 | 历史网页按例平均 precision、recall、f1_score，报告逐例。LLM 版汇总 matched_count、finding_count、reference_count 做 micro，重复确认另记，裁判 fallback 停止。切到 Martian 后改用上一行。见 suites/{swe_prbench,swe_prbench_llm}/evaluator.py、webui/service.py:172–193。 |
| [SWE-CARE](https://github.com/inclusionAI/SWE-CARE) / [CodeFuse 接入](../../CodeFuse接入.md) | test 修订 3b3a625e，按 patch 大小选试点。只给代码区间，不给最终修复和 issue 背景。 | scoring/registry.py 和 scoring/martian.py 仅允许 Martian，取套件参考，逐例先验答卷，再按上行 Martian 汇总。未复现官方综合评价。 |
| [MCR-bench](https://github.com/DeepSoftwareAnalytics/MCR-bench/tree/fa88b72ca94b928560afd5573aaf715f64b7210b) | 每轮独立用当轮 diff 与之前讨论，无模型前轮输出反馈。参考只给裁判。复用上游匹配提示和 calculate_metrics，1 起始索引一对一，未列出预测按未配处理。TP=配对数，FP=C−TP，FN=G−TP。 | 全轮评分后池化计数。内部状态覆盖=已知状态匹配数 K/TP，当前状态正确数/K，前后均正确数/K。分母空为 null。LCR 无状态不补推，另跑 Martian 不并入。见 multiround/core.py:40–91、cli.py:168–222、[方案](../../MCR接入方案.md)。 |
| [c-CRAB](https://github.com/c-CRAB-Benchmark/dataset) / [本地约定](../../c-CRAB接入.md) | 固定 856dfa31 的 NetworkX 单例。对照测试、检视、修复后跑发布测试，观察修复链整体。 | executable/ccrab_run.py:110–163 失败或中断不发布。完整空意见未修复，文件按约定记 0，Dashboard._ccrab_metrics 不展示为已实测。已修复完成展示 0 或 1。不能折算语义 F1。 |
| [内部模型实验](../../对比实验.md) | comparison/scorer.py 在确认边上做最大二分匹配，边去重，和原生 Martian 分开。 | comparison/report.py:16–63 保存各组 own_quality，主表取各组 complete 评分 ID 交集做 micro，另列 case_macro，差值相对首组。交集为空返回无值。普通批次页不走这条链。 |

## 一条结果如何形成

1. **冻结。** runner/cloud.py:37–52、164–214、284–313 读取批次 dataset.jsonl，约束 owner/repo、完整 base/head SHA、非空与安全文件名唯一。run-config.json 保存数据摘要、套件身份、评分器、工具、模型与接口摘要、预算等。实例 ID 只在对应清单内有意义。MCR 另核 PR、task_id 和 round_id。比较时还应核对实际可见代码、参考版本及上下文。
2. **区分对象。** DSH 的 reviewers/dsh_skill/selection.py 用版本及内容摘要核成员，禁止同名或重复内容。成员身份规范 JSON 的 SHA256 排序后再哈希，单成员沿用旧摘要。新旧字段共存须吻合。对照 dsh-frozen-config.json 与批次快照，执行前后校验。目录当前名称不能替代冻结身份。基线、单成员和组合分开解释。
3. **执行与验卷。** 退出码 0 但无答卷仍待核查。runner/storage.py:22 起要求实例和提交相符、review.status=complete 且 comments 为数组。runner/cloud.states 另查会话失败。服务端适配还核 failed_files 和条目。空数组表示完成但零意见，有参考时通常零命中。缺文件、失败、会话失败、模拟和异常答卷不能由空数组替代。通用验卷未逐条验内容，各入口强度不同。
4. **选择评分集。** AACR original 首次从合格答卷生成 evaluation-scope.json，列出排除原因，空集停止。续评仅取原 included。AACR/SWE 的 evaluators/martian.py:64–112 也排除缺失、校验失败或会话失败，空集停止。SWE 原生与 CodeFuse 的本地驱动要求输入清单逐例验卷，不能据此推定都是原计划全集。集群 scheduling/rescore.py:65–126 可以先筛完整答卷、复制子清单并记录 scored_from。应同时披露计划、完成、纳入和实际有效参考数。
5. **观察尝试。** runner/evaluation.py:51–145 先写 running 再落终态。只认有记录且无遗失前驱的首个 execute。完成的 succeeded、failed 进入首次分母，排除已识别平台故障和中断，未归因失败保留，模拟、未结束和无记录不填。首次成功率须配 first_observed/total。最终完整答卷应独立验卷。质量模式允许按预算补救，稳定性模式关闭 LCR 平台重试与自动续会话、限制 DSH 一次，工具内部重试另计。不能用最终率反推首次率。
6. **用量。** runner/case_attempts.py 保存编号尝试、共享 deadline、先归档再重试。逐请求优先，根 raw 为最新副本。evaluation 另按观察记录累计已知非负整数，包括失败。query_recovery、session_resume 不再加远端或可能累计的会话 Token。耗时是平台执行/查询之和，非墙钟。最终答卷、累计检视、裁判、翻译是四种口径。旧批次比较可退回答卷摘要，不保证涵盖失败。缺字段应列已知小计和分母。
7. **断点与发布。** suites/aacr/evaluation_resume.py:35–121 校验范围、数据与答卷字节摘要、套件、裁判和 k/轮数。judge_transport.py 按轮次、请求序号、请求及提示哈希复用，旧记录按序核提示。单次 180 秒，指定暂态错误最多再试两次，间隔 10/30 秒。完整轮在临时目录重算并核逐例与汇总，重复轮文件拒绝。平均文件后写 judge-audit.json。已有完成审计禁止续评。补报告可翻译，不重新判分。
8. **读取。** 本地 Dashboard.summary 读已保存指标，AACR 平均要求审计完成、无缺例且 evaluated=total，案例标记另由 scoring_scope 获取。报告和摘要可能在不同时间生成。集群 score_updates.apply 用最近成功任务覆盖指标、裁判、范围、修订和案例，失败保留前版。score_files.ScoreFiles 让原答卷和新评分文件并存，score-config.json 来自新评分。批次历史读取与允许再执行不同，schema 1 缺套件可按 AACR 读，新格式拒绝缺套件。suites/registry.py、scoring/registry.py 有限定指纹兼容分支，不能随当前目录升级旧结果。

## 何时能做技术决策

先明确唯一允许变化的因素。比较 Agent 时固定模型及接口，比较模型时固定工具与规则，比较 Skill 时固定运行时、基线及其他成员，比较裁判时固定逐例答卷摘要。其余条件逐项标相同、不同、未知。核实发布修订、实际纳入 ID 与内容、失败分布和有效标注，再看共同样本与全计划完成率。例如 A 只完成容易例得 1，B 完成两例得 0.5，若共同例均为 1，无证据支持 A 检视更强。不同协议或不同分母分栏解释。缺记录不得推定一致。

**待确认的业务选择**包括无参考是否是经过确认的负例、缺位置是否允许仅语义判定、如何处理 AACR 贪心顺序与 Martian 同文折叠、旧协议是否提供独立校正版。建议先冻结解释和版本，再做双轨复算。保留原始判定、报告与摘要，不回写历史。
