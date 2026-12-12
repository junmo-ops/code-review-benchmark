# C01 · AACR original 裁判判定修复与历史影响评估

2026-12-12 · 修复前基线 `a0beb34` · [T02 原反例](credibility-findings.md) · [原实验 A](credibility-invariants.md)

**决策结论**　新评分只让明确的 yes/no 消费配对机会。旧版 C01 能改变命中和后续配对，已证实机制，生产影响未知。工作区没有真实裁判请求，不能据此判断历史模型选型是否需要反转。优先只读核查支撑选型的原始批次。未覆盖历史分数、报告或答卷，未启动重评。

## 1. 证据范围与影响

检查项目根、默认 runs 与 runtime/runs、工作区内可读的未压缩请求和审计文件，并检查 Git 可达历史中的同名路径。BENCH_DATA_ROOT 未设置。未读取线上存储、真实模型或 COS。目录扫描以本轮浏览器回归前为基准。

| 来源 | 批次目录 | 可核查批次 | 请求行 / 可判读响应 | 异常与案例 |
|---|---:|---:|---:|---|
| 真实历史 | 0 个可取得 | 0 | 0 / 0 | 数量、比例、受影响案例均未知 |
| 已有 output/playwright 模拟目录 | 38 | 0 | 0 / 0 | 38 个均缺裁判原文，含分页样例，不作真实测评统计 |
| 独立构造的审计工具样本 | 3 | 2 | 11 / 10 | 6 项需复核，2 项直连同一案例 A，4 项只能给出可能范围 A、B |

第三行另含一个缺证据目录，审计主文件和副本不双计。额外放入的 Martian 和 v2 对照目录不在分母中。10 条可判读原文里有 2 条肯定、2 条否定、2 条疑似误命中否定、1 条疑似漏判肯定、1 条无法解析、2 条歧义。另有 1 条请求失败。旧判定→严格判定为命中→yes 2、未命中→no 2、命中→无效 4、未命中→无效 2。这些数字只验证工具，不能外推。对 8 种独立回答给继承实现注入模拟返回，工具的旧判定逐条相符。运行前后比对所有输入文件 SHA256，内容未改变。

## 2. 根因与新协议

[本地继承评分器](../../../vendor/aacr/evaluation/judge.py#L65) 提示要求 yes/no。旧实现按子串识别 yes、same、similar、equivalent、identical，只有包含 yes 时才检查前面是否有 no。故 `No, they are not the same issue.` 得真，`unclear` 得假。传输层曾把非空且正常结束视作成功，错误判定还会经缓存重放。原单例三轮 F1 分别为 1 和 0，两者均不满足明确裁决条件。

**新版本 `aacr_original_yes_no_v2`** 是本平台 AACR original 的响应解释协议。沿用第三方快照、提示、模型参数、位置过滤、参考及意见顺序、贪心去重、舍入和多轮平均。未修改 vendor，未声称与历史协议等价。沿用工具与评分分离及预算冻结约定，未改变任何工具重试。

| 输入 | 处理 |
|---|---|
| 恰好一个 choice，finish_reason=stop，content 是字符串 | 去首尾空白，ASCII 大小写不敏感，全文匹配 `(yes|no)[.!。！]?`。只允许一个可选句号或感叹号 |
| yes / no | yes 命中并消耗候选，no 不命中并继续寻找下一候选 |
| 带解释的肯定或否定、单独 same、unclear、yes and no、问号、空串 | 解析为 null，记录失败，按预算重试。同样拒绝带否定解释的 yes，避免首词猜测 |
| 无选项、多选项、缺停止标记或 length 截断 | 即使正文是 yes 也无效，不进入成功缓存 |

- [判定函数](../../../backend/src/suites/aacr/decision.py) 与 [套件](../../../backend/src/suites/aacr/adapter.py) 冻结版本及无效回答上限，进入 run-config 的 suite.identity 和 suite.parameters。单实例初始化和集群新建评分任务均从套件取值。[续评配置](../../../backend/src/suites/aacr/evaluation_resume.py) 同时写入 evaluation-config 和 evaluation-resume，仍绑定数据、答卷字节摘要、裁判身份、轮数和 k。
- [请求记录](../../../backend/src/suites/aacr/judge_transport.py) 在调用前写 running，按轮次、请求序号、尝试号记录案例 ID、提示和请求摘要。返回后保留原始 answer（含空白）、finish_reason、usage、decision_version 和 decision，多选项另存 extra_answers。格式无效保留 invalid_reason、error_type 和失败态。留存的是裁判回答及相关字段，不保存凭证或整份网络报文。
- 每次执行单个比较最多发起 3 次请求，共享原有 180 秒单次超时和 10、30 秒退避。**同轮同位置无效回答累计上限 3 次，包含第一次，跨显式续评累计。** 暂态网络错误沿用原策略，单次执行不另开一套格式重试循环。已知失败用量也计入审计，缺用量不填零。进程在收到响应但未落盘时被强杀，无法推断该次回答和费用。
- [适配器](../../../backend/src/suites/aacr/evaluator.py) 只使用已校验记录的 decision。继承代码即使捕获异常并返回假，适配器也会中止。失败写 judge-audit.status=failed，已完成轮只供恢复，不生成本次正式平均分或完成报告。集群继续沿用成功才换版的发布逻辑。本轮未变更 T02 C06 的单轮案例标识或 C08 的局部用量展示，复核以审计和逐次记录为准。
- 仅成功且原文可按同版本重解析、结果一致的记录可重放。核验轮次、位置、案例、请求与提示摘要。检查点缺失时从成功行重建索引，不追加请求。完整轮仍在临时目录复验。主评分入口生成的报告附版本、规则、无效回答上限和退避参数。

### 兼容和部署

1. 已发布历史指标仍按原存档读取，缺判定版本不得推定为 v2。旧 original 身份不进入新评分器。无套件的历史格式也在评分入口拒绝，新任务禁止混用旧请求、检查点或轮次。旧任务需要原运行时才能按原口径继续，C01 风险仍在，建议保留旧进度并另建 v2 评分批次。
2. [套件注册表](../../../backend/src/suites/registry.py) 对 Martian 使用精确限定的 C01 前后文件指纹，因它只消费 AACR 案例加载逻辑。其余清单及评分器身份继续独立验证。此兼容路径不对 original 开放。Web 与 Worker 应使用同一修订，切换前盘点旧队列和中断任务。
3. 集群另建评分时可能仅复制当前完整答卷，必须核对原发布范围。禁止以原批次“重新评分”代替另存。普通对比提示未覆盖所有协议参数，手工核实 suite、evaluation-config、judge-audit 三处。未为本次修复放宽旧批次执行或复制工具的身份检查。

## 3. 只读审计方法

在受控环境对**已展开、按批次或修订去重**的只读导出运行 [audit_aacr_decisions.py](../../../tools/audit_aacr_decisions.py)。从本修订仓库根执行，使用 Python 标准库，输出仅写 stdout。示例路径换成实际只读挂载点。仅在导出来源确认真实后指定 real，混合或未知目录默认 unknown。

```sh
python3 -B tools/audit_aacr_decisions.py /mnt/readonly/aacr-runs --source real
```

- 一目录为一个证据单元。优先 score-config 与 judge-requests.json，主请求文件缺失时才回退 judge-audit.requests。两份不一致标 consistent=false，不拼接。排除其他套件、Martian 和已显式版本化的判定。mock、simulation 或 playwright 标记强制归到 synthetic。不能从路径证明真实性，导出方仍需确认来源。
- totals 按 real、synthetic、unknown 分列。requests 包括失败和未结束行，checkable_responses 只取成功且非空的回答。checkable_batches 表示至少一条可读，不保证完整。comparison 是旧算法与新语法的交叉计数。异常明细用相对目录、从零起的请求数组下标、轮次及序号定位，不输出原文。审计输出包含案例 ID，应和原证据同级保护。
- suspected_false_hit 识别典型 not the same、not similar 等否定，suspected_false_miss 标记 true、affirmative、一致等疑似肯定。ambiguous 包括 yes/no 并存、矛盾、保留语气等。其他不合语法的回答归 unparsed 或 noncanonical_no。规则只供分诊，无法穷尽自然语言，须回看原文。即使疑似肯定，正式 v2 也不会据此直接命中。
- directly_linked_batch_cases 按批次与明确案例 ID 去重。旧行常只有摘要与序号，unlinked_anomalies 单列，possible_cases 取冻结范围作排查线索，不能把全范围算作受影响案例。不可读、字段异常和冲突须查看 reason、consistent、unknown_record、unreadable_directories。目录遍历错误返回非零。缺失整个批次目录无法靠扫描发现，应另与发布台账核对。工具不读数据库、压缩包或 COS，也不调用裁判。

## 4. 回归证据

使用临时目录合成 dataset.jsonl、results 与真实套件冻结配置。进程内替换 AsyncOpenAI 和配置加载，阻断真实调用，模拟等待并记录退避值。通过 suites.aacr.__main__.main 的 eval 入口，调用实际范围冻结、继承匹配、三轮评测、审计、中文报告及 Dashboard.summary。参考为中文，无翻译请求。每个有返回的模拟请求输入 2、输出 1、总计 3 Token。未新增仓库测试文件。

| 反例及预期 | 实际观测 |
|---|---|
| yes、带空白 YES!、Yes。与 no、带空白 NO.、No！各三轮 | 两组各请求 3 次，P/R/F1 全 1 与全 0 |
| 三轮流依次为带 same 的原否定、no、No, not similar、no、no | 两次解释均失败并重试，5 次调用、15 Token，最终 F1=0。不能把首次解释当作有效 no |
| 第一轮 yes and no、unclear、yes，第二轮空串、截断 yes、no，第三轮无选项、yes | 8 次调用、24 Token。截断原文 yes 留档且判定 null。独立期望 (1+0+1)/3，实得 .6667 |
| 单响应同时给 yes 和 no 两个选项，后续 NO、yes、no | 多选项留档并重试，4 次调用，F1=.3333 |
| 两例各一参考，A 有 x、y，B 有 z。每轮对 x、y、z 答 no、yes、no | 每轮 A 命中 y，B 未命中，案例顺序 A,A,B。H=1，C=3，G=2。三轮 9 次，P=.333、R=.5、F1=.4 |
| 同一比较连续三次无效，再次续评 | 退避 10、30，失败记录 3 条共 9 Token，审计 failed，Dashboard 无分、无平均及报告，续评新增 0 次调用 |
| 先一次无效再抛传输异常，续评再两次无效 | 累计三次无效即停止。再次续评仍拒绝，无额外请求 |
| 第一轮 yes，第二轮无效后抛异常，删除临时检查点索引再续评 no、yes | 第一轮文件字节不变。请求行按轮次为 1、2、2、2、3，5 条中 4 条有用量，合计 12，F1=.6667。再次评分拒绝覆盖 |
| 缓存改判定或去掉版本、历史身份及对照 | 两种缓存均拒绝。用 Git 基线构造旧身份，original 拒绝，Martian 通过，未知适配器和 vendor 指纹拒绝。新两种入口通过身份校验。无版本历史平均 .667 仍可原值读取 |

浏览器回归使用 Chrome 158 与项目模拟服务。标准 npm run e2e 的 14 项通过。504 模拟重试 18.949 秒，首例保存后中断 Worker 并恢复 27.017 秒。npm run e2e:explore 指定 repair-failed-case-score-lock-feedback，partial 模拟失败后写恢复标记再补跑，专项 19.938 秒通过，旧范围 1/2、原答卷不变，覆盖评分请求 HTTP 400。耗时为专项本身。浏览器使用模拟执行器，判定语义由上表独立验证。未做真实模型、COS、集群多 Worker 竞争或行内镜像验收。

项目检查采用 npm run check 和 npm run verify。首次 verify 的 git diff --check 将四个原有 CRLF 文件的新增行识别为尾随空白，已将涉及的四个 Python 文件统一为 LF，重新验证旧版指纹、新版身份及完整模拟评分链路。未更改检查规则、第三方源码或复杂度基线。项目 verify 未包含 Python 行为测试，上表为独立专项。

## 5. 历史使用建议

| 证据分组 | 使用建议 |
|---|---|
| no_anomaly_observed | 在已核查响应中未见异常。仍按历史版本标注，确认分母、发布修订和证据完整后再引用，不改标 v2 |
| flagged | 暂停依赖可能受影响批次作单因素选型。复核原始回答、成功记录是否实际被消费、关联案例及轮次。优先处理支撑上线选择、微小分差或大量异常的对照组 |
| unverifiable | 无原文、损坏、审计不完整或副本冲突。标记未核实，补取同一发布修订的快照。关键决策无法补证时另立可追溯的验证批次 |

需要重新评估时，先保全原发布修订，核对逐例答卷摘要、冻结参考、原纳入范围、裁判模型与端点、参数及预算。在获准后以新编号对参与选型的各组使用同一 v2 协议全轮评分，分别保存版本、成本、排除项与新旧证据链接。旧协议可能提前占用候选并跳过后续比较，例如旧版错误接受 x 后从未询问 y。改判 x 后 y 及下一条参考的候选集合都会变化。**禁止直接加减 TP、沿用旧请求序号套新判断或推算新版正式分数。** 若原答卷或范围无法复原，应作为新实验单列。仍待核实生产异常频率、具体受影响案例、服务返回格式和新增重试成本。
