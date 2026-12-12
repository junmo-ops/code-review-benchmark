# T02 · 可信度规则与验证覆盖矩阵

2026-12-12，`4df6396`。[规则来源及数据流](evaluation-semantics.md) · [发现 C01–C10](credibility-findings.md) · [T01 原编号](../product/product-gap-report.md)

**判读**。“通过”限于本行给出的反例域。“反例”有可观察的不一致。“条件性”依赖人工异常文件或特定调用层。“待定”保留事实，不据此认定协议错误。实测为 Python 临时数据或模拟回包，前端函数和浏览器另标。源码路径以 backend/src 为根。I 编号是本次审计约束，不代表各外部项目共同承诺。

| 规则 | 受检路径、最小扰动与独立预期 | 实测结论及边界 |
|---|---|---|
| I01 清单非空，身份可定位，历史不能自动升级 | runner/cloud.checked_instances、suites/registry.resolve_run_suite。空文件、旧无套件、新无套件、错误套件身份 | 通过。空文件拒绝，旧默认 AACR，schema 2 缺套件及变更身份拒绝。完整 SHA、safe_id 防冲突另据源码 |
| I02 Skill 身份等于实际冻结成员集合 | reviewers/dsh_skill/selection。版本 a、b、c 的 id 与 content_sha256 各自相同，比较旧 a 与新 [a]、[a,b] 与 [b,a]，持旧摘要换 [a,c] | 通过。单成员兼容，重排不变，替换拒绝。改变已存 dsh-frozen-config 的对照配置触发 IsolationError。落盘 verify_copy 与执行后复核为静态。条件对比见 T01 #1 |
| I03 变更真实条件应可见 | application/run_comparison._conditions → _warnings。AB 与 BA 应等，AB 与 AC 不等。单换端点或评分配置应披露 | 识别集合差和裁判端点，漏检检视端点及部分实际参数，C03。普通页共同样本问题见 T01 #2 |
| I04 失败、错误身份、坏意见不得变成合法空卷 | reviewers/server_agent/adapter.convert_draft 模拟固定仓库映射和同任务，逐次变 failed_files=1、comments=[{}]、模型或 complete。另投错 head、坏条目给通用读取器 | 服务端草案转换四项均拒绝，合法 [] 保持 complete、usage=None 变空摘要。通用路径有条件性反例 C07、C10。未外推至公司接口 |
| I05 空范围停止，部分评分只纳入有效答卷，恢复不得扩围 | suites/aacr/evaluation_resume.prepare_scope、prepare_state。先全缺，后 A 完成 B 失败，再补 B，变 k 或 A 字节 | 通过。全缺拒绝，范围两次均为 [A]，改配置或答卷拒绝。浏览器 B1 验证正式补跑锁定 |
| I06 明确否定不命中，非判定不能作为有效负例 | 见实验 A。对同一配对替换 no、带解释否定、yes、unclear | 反例 C01。原生判定至平均再到 Dashboard 全链，未调用外部 API |
| I07 AACR 单轮按合计计数，跨轮按该字段均值 | vendor/aacr/evaluation/evaluate._compute_summary 与 pipeline._average_summaries。独立枚举 C、G 从 0 至 11，H 从 0 至 min(C,G)，零分母返回 0 | 650 组语义 F1 与分段舍入公式相符。G=3、C=2，三轮 H=0,1,2，期望语义 F1 为 (0+0.4+0.8)/3=0.4，实得 P=.5、R=.3333、F1=.4 |
| I08 AACR 两类命中各自去重，复核不丢同文候选 | judge.evaluate_comments 固定同位置，允许边 Ax、Ay、Bx。AB 顺序先取 x，BA 可取 x,y。另测两个同文候选的单条命中 | 实测 H=1 与 2，未重复用 x。顺序敏感符合继承贪心算法，不能解读为全局最优。复核反例 C05 |
| I09 Martian 按参考计数，不从 FP 回推 P | evaluators.martian.upstream.evaluate_review 固定全匹配，分别两异文参考、一对重复参考、零候选、候选交换 | 异文一候选 TP=2、P=2、R=1，独立推得 F1=4/3。两条 g 得 TP=1、FN=0、R=.5。零候选 FN=1、P=R=0。列表反例 C05。scoring.registry.freeze 对 CodeFuse original 实测拒绝 |
| I10 SWE 重复确认只计一次，各版本保持原聚合 | suites/swe_prbench_llm/evaluator.score_judgement。a,b 均 CONFIRMED→h，可操作性 3，h 标 CAUGHT→a。再删除 b 判定。旧版送两例 0、1 | H=1，重复 b，P=1/2、R=1、F1=2/3，缺判定拒绝。旧版 Dashboard 返回 .5。范围反例 C09。未重跑上游嵌入 |
| I11 MCR 一对一，前后状态分开，无状态不推断，整批需全轮 | multiround/core.metrics、matching_pairs、cli.report。参考 New→Open，预测 Open→Open。再去状态、重复指向参考、仅给两轮中一份分数 | 当前准确率 1，转移 0。去状态覆盖 0，两准确率 null。重复索引拒绝，缺轮 partial 无整批 F1。异常文件见 C10 |
| I12 续评复用成功请求，不重复发布进度 | 见实验 A 第二轮故障分支。先失败，再调用 prepare_state 和评分入口。独立应有 3 成功、1 失败，首轮只请求一次 | 实得 1成功、2失败、2成功、3成功，Token=9。全部完成后再单独重放底层完整轮也不增加调用。未完成时范围标志反例 C06 |
| I13 失败已知用量保留，查询和会话恢复不能重复计 | runner/case_attempts.execute 包裹 evaluation.observe，第一次写 requests=7 抛 ValueError，第二次 11 成功，再 query_recovery 和 session_resume | 归档 0001、0002，选择 0002，request_records 仅 7、11。首次 7，累计 18，2/4 有记录。无任何记录时 Token=None。裁判字段见 C08，另见 T01 #10 |
| I14 首次结果与最终可用分开，未知不虚构 | I13 失败后成功。另投 KeyboardInterrupt、仅恢复查询、无台账及不同错误类型 | 首次 0/1、最终 1，主动中断和孤立查询不入首次，无台账率 null。注入 ConnectionError、TimeoutError 和 FileNotFoundError 同被 OSError 分支排除，ValueError 入分母。实际网络错误如何抵达此层待定 |
| I15 同答卷比较要求发布时范围与内容相同 | tools/compare_judges.compare，两份答卷均齐，评分集 A 对 B | 反例 C02。独立集合交集为空，仍生成双列对照 |
| I16 内部实验应最大一对一，主表仅用共同集 | comparison/scorer.count_matches、report.build。实验 C 穷举二分图，另从空交集逐步补齐 | 512 图均通过。交集空时 common_quality、case_macro 均 None，单例时均 1，两例时 .25 与 .5。聚合用合成已评分文件，未核实这些文件对应真实答卷 |
| I17 集群失败不换版，成功零分也需发布 | scheduling/score_updates.apply、score_files.ScoreFiles。旧 F1=1，失败，成功 v2 F1=0，再失败。以记录列表和路径替身测试 | 仅失败保留 1，成功及其后失败均显示 v2、J2、0。原配置与答卷取原路径，score-config、metrics、scope、报告取新路径。非数据库事务验收 |
| I18 摘要只提取已发布指标 | evaluators.martian.report → 前端 reportSummary。未匹配文本内嵌二级标题 | Python 生成报告、Node 实跑转换，出现冲突成绩，C04。RunCases、CaseReviewRoom、工作台入口仅静态跟踪 |
| I19 未修复与测试失败不能混同 | webui/service.Dashboard._ccrab_metrics。complete_no_findings、repair_executed=false 与 complete、true 均传 0 | 前者 {}，后者 test_pass_rate=0。文件本地约定见协议表。未跑 Docker、修复或真实测试 |
| I20 重复恢复同一代观察不能重加，资源更新不应改历史 | scheduling/case_retry.restore_observations 用内存 manifest 混入 B 与 raw，重复恢复 A 的失败记录 5，再 observe 成功 8。另测资源变更 B2 | 仅两次观察，首次 0/1、累计 13。恢复写回同名路径。不能证明跨 Worker 竞争或对象存储一致性 |
| I21 无位置或无参考不得冒充有定位、有真值的测量 | A 替换 comments=[{content:race}]，或 reference_comments=[] | 前者行与语义均可命中，后者 checked_instances 接受，0 请求、平均 F1=0。位置筛选仅在双方字段齐全时生效。负例和定位容忍策略待定，建议分层披露 |

## 实验 A

在仓库根用独立 Python 进程执行。下面为核心复现，SDK 对象在进程内完全替代，环境是占位值，不读取真实裁判配置，不调用 stage_eval。每种回答使用新的 TemporaryDirectory。只跑评测与读取层，未把模拟结果作为正式测评分发布。

```bash
PYTHONPATH=backend/src:. .venv/bin/python - <<'PY'
import os, json, tempfile, openai
from pathlib import Path
from types import SimpleNamespace as N
from runner.storage import save
from webui.service import Dashboard
from webui.scoring_scope import scored_case_ids
os.environ.update(JUDGE_MODEL='fake', JUDGE_API_KEY='fake',
                  JUDGE_BASE_URL='http://127.0.0.1:1', JUDGE_USE_MOCK='false')
class Fake:
    def __init__(self, **kw): self.chat=N(completions=self)
    async def __aenter__(self): return self
    async def __aexit__(self, *args): pass
    async def create(self, **kw):
        calls.append(1)
        if cut and len(calls)==2: raise ValueError('cut')
        usage=N(model_dump=lambda:dict(prompt_tokens=2,completion_tokens=1,total_tokens=3))
        return N(usage=usage,choices=[N(finish_reason='stop',message=N(content=text))])
openai.AsyncOpenAI=Fake
from suites.aacr.evaluator import _evaluate_with_transport
from suites.aacr.evaluation_resume import prepare_scope, prepare_state
from schema import ReviewInstance
for text,cut in [('no',False),('No, they are not the same issue.',False),
                 ('yes',False),('unclear',False),('yes',True)]:
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        calls=[]
        ref=dict(path='p',start_line=1,end_line=1,side='right',text='leak')
        row=dict(instance_id='A',repo='a/b',base_commit='b'*40,
                 head_commit='a'*40,reference_comments=[ref])
        (d/'dataset.jsonl').write_text(json.dumps(row))
        comments=[dict(content='race',path='p',start_line=1,end_line=1)]
        save(d/'results/A.json',dict(row,review=dict(status='complete',comments=comments)))
        inc=prepare_scope([ReviewInstance.from_dict(row,'A')],d)
        cfg=dict(judge_model='fake',judge_endpoint_sha256='e')
        app=object.__new__(Dashboard)
        app.run_dir=lambda key:d
        prepare_state(inc,d,cfg)
        try:
            _evaluate_with_transport(inc,d,cfg)
        except RuntimeError:
            if not cut: raise
            print('interrupted',app.summary('a'),scored_case_ids(d))
            prepare_state(inc,d,cfg)
            _evaluate_with_transport(inc,d,cfg)
        audit=json.loads((d/'judge-audit.json').read_text())
        print(text,len(calls),app.summary('a'),audit['judge_usage_only'])
PY
```

C08 复现时取三条成功记录，不保留失败行。末条 usage 仅留 prompt_tokens=2。用 suites.aacr.evaluator._usage_summary 重建 judge_usage_only、judge_usage_coverage，存回临时审计。运行 asyncio.run(suites.aacr.report.generate_report(d,offline=True))，核对裁判行。C04 用 frontend/node_modules/.bin/esbuild 将 frontend/src/reportPresentation.ts 临时打包为 Node CJS，仅用于运行真实转换函数。

## 实验 C · 独立计算依据

- AACR 对每组 (C,G,H) 独立取 p=round(H/C,3)、r=round(H/G,3)，分母零取 0。H>0 时期望 round(2pr/(p+r),3)，否则为 0。没有调用原 F1 辅助函数生成期望。核对的是本地舍入口径，未假定上游所有版本均如此。
- 三对三图的每条部分匹配都能在完整二分图中补为排列。枚举 9 位掩码 0..511，边 i 对应 divmod(i,3)。枚举 6 个排列 p，计算每个排列中 (i,p[i]) 属于边集的数量，取最大。与 count_matches(3,3,edges*2) 的 tp 核对，双份边额外检验去重。
- 两组各有两例。第一例 (H,C,G)=(1,1,1)，第二例 (0,3,3)。交集全时 micro F1=2×1/(4+4)=.25，macro F1=(1+0)/2=.5。先只写第一组，再逐例写另一组的 comparison-scores，逐步读取 comparison.json。此检验不判断裁判生成的边是否语义正确。

## 浏览器 B · 仅本地模拟

Chrome 158.0.8127.109，分别执行 `E2E_BROWSER_CHANNEL=chrome npm run e2e:explore -- --only=<下列名称>`。两次均含主题、模型、仓库、案例准备。耗时取 results.json 中专项本身，非整个命令时长。脚本见 [continuity.mjs](../../../scripts/e2e/continuity.mjs#L57)。产物在本机 output/playwright 下，未纳入交付。

| 专项及结果目录 | 扰动、观察与边界 |
|---|---|
| B1 repair-failed-case-score-lock-feedback，2026-12-12T13-23-06-959Z，19.469 秒 | partial 模拟一例失败，写 mock-upstream-recovered 后仅补 demo-fail。完整数变 2，demo-ok 文件逐字节未改，评分范围仍仅 demo-ok，页面提示 1/2 且禁用评分，直接提交 HTTP 400，未入队。通过 |
| B2 running-resource-delete-and-version-update，2026-12-12T13-34-49-639Z，21.833 秒 | slow 模拟运行期间尝试删除案例，被阻止。上传另一仓库版本后原任务仍完成 2 例，目录至少两版本。通过。只证明任务连续性，未逐字节验证运行时工作树 |

## 未覆盖与停止推断处

- 未接真实模型、真实 COS、行内镜像和生产记录。网络响应频率、参考标注可靠性、实际模型漂移、线上费用及错误发生率均无观测。仅使用本地替身验证语义，不能据此声明任何产品模型优劣。
- 集群验证止于评分记录投影、文件路由、内存快照恢复。未建真实数据库与多 Worker 租约竞争环境，无法断言进程强杀、并发发布、过期快照恢复均原子。后续可在隔离替身中交错成功与取消并核修订及文件清单。
- 未取得所有历史布局与被清理前的成套快照。可验证兼容分支和拒绝路径，无法反证所有历史分数。未执行真实 Skill 或修复模型，未进行 c-CRAB 容器对照和外部官方榜单复跑。浏览器只覆盖 B1、B2。
