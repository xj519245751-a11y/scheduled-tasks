# GPT OKX 智能交易雷达 V2（独立研究分支）

本工具仅获取 OKX 官方公开 USDT 永续合约行情，不使用交易密钥、不下单、不发微信、不修改 main 或原有筛选器。
ChatGPT 修改本分支的 `okx-radar-request.json`（可附唯一 request_id，重复条件也可触发），GitHub Actions 自动执行并返回日志和短期结果文件。仓库为公开仓库，不要将账户数据、实际持仓、密钥或私人信息写入请求文件。

## 使用模式
- scan：全市场指定周期筛选，指定成交额门槛、信号，可对成交额最高的候选继续做四周期分析。
- deep：指定1–10个合约，返回日线、4H、1H、15m指标与多周期一致性。
- train：指定1–10个合约，保存真实已收盘K线与研究问题。GPT先出题并隐去结论，等学员独立回答后，再按结构、动能、量价、失效条件、风险和纪律点评。
- backtest：指定合约及 top/bottom/gold/dead，研究24h/48h方向准确率，使用信号确认后下一根K线开盘作为参考，避免同一48h内重叠样本；不等于交易收益。

## 查询示例
```json
{"mode":"scan","bar":"4H","signal":"top","min_quote_volume":10000000,"volume_bar":"15m","hist_count":3,"deep_limit":8,"symbols":[]}
```
signal 支持 all, top, bottom, gold, dead, red, green, red_shrinking, green_shrinking, breakout_up, breakout_down。hist_count 为连续缩柱数量（2–10）。volume_bar=4H 表示最近6根完整4小时K线，15m 表示最近96根完整15分钟K线，均汇总USDT成交额，不冒充逐秒滚动成交额。volume_base_rolling24h 为官方24h基础币数量，不是USDT成交额。

## 训练与方法
1. 先日线与4H，识别 HH/HL、LH/LL、区间/转换；再看1H和15m。
2. MACD(12,26,9)，柱值2×(DIF−DEA)，正/负柱颜色以用户的图表习惯映射；背离基于两侧各2根确认的价格拐点和DIF，保存两个拐点证据，不把背离等同反转。
3. EMA20/50、Wilder RSI14/ATR14、此前20根K线高低、最近成交额与前20根中位数的比值。突破/冲高回落只是结构候选，需后续确认。
4. 学员给出假设入场E、失效S和目标T，先核验方向，再计算每单位理论风险=|E-S|，理论收益风险比=|T-E|/|E-S|（需止损、目标在正确方向，且未含费用、资金费、滑点）。以模拟风险金额R估算数量=R/|E-S|，合约张数需再核对OKX合约面值。用户无需把个人余额写到公开仓库。
5. 复盘：哪些信息是确定事实？哪些是待确认假设？信号失效条件是什么？有没有过度交易或事后合理化？

## 限制与验收
- 只使用已确认K线，最近成交价格和K线收盘时间分别记录。
- 不足35根或存在数据缺口的合约明确列为缺失；低于200根提示EMA预热不足。
- 最近250根K线历史样本有限，回测无费用、滑点、资金费模拟，不用于宣称盈利或胜率保证。背离为规则化候选而非统一市场定义。
- 深度分析缺失标记，不推断为没有信号。全市场查询非逐笔实时推送，有排队和扫描延迟。
- 交易心理、纪律、复盘反馈由ChatGPT对话执行；此程序只提供市场证据。

## V3 全市场四周期联合筛选（兼容 V2）
新增 mode=multi。使用官方 instCategory=1 筛选数字货币；3/4/5/6 排除，缺失分类仅以明确 B-Crypto/B-TradFi 辅助，其他未知排除并报告。先逐币读取15m已确认K线，按完整24h报价币成交额过滤，再对所有达标者计算1D/4H/1H/15m，不使用成交额前20限制。固定查询开始时点，未确认和超出快照的K线不进入计算。多期样本不足、异常或缺失明确报告。可用 symbols 限定合约。
六组 long_up/down, medium_up/down, short_up/down 采用 A/B/C 规则研究标签，A要求主周期、背景、短线结构、MACD、15m收盘突破和相对成交额>=1.2、波动延伸控制及充分历史；B为待确认、C为当前不符。标签不是概率、买卖指令或收益保证。保留所有实际结果，摘要分组统计；无信号允许为零。资金费率和持仓量为官方公开数据快照、仅辅助背景，不代表增减趋势；缺失不伪造。原四模式保持不变。V3尚无组合策略回测、无定时或通知。
示例：
```json
{"mode":"multi","bar":"4H","signal":"all","min_quote_volume":10000000,"volume_bar":"15m","hist_count":3,"deep_limit":0,"symbols":[],"request_id":"unique-per-request"}
```
读取 V3_SUMMARY/V3_RESULT/V3_MISSING/V3_EXCLUDED 以及完整 radar-result.json。V3_SELFTEST 为规则单测，不代表盈利能力。

## V3.1 组合规则历史方向研究
新增 mode=multi_backtest，明确传入1–6个当前官方确认的数字货币合约，backtest_days=14–60（默认30）。按官方 history-candles 向过去分页，校验重复、时间连续、已收盘及价格成交额。每个模拟15m收盘点只使用当时已确认的各周期最多249根K线，按当时最近96根15m报价额过滤；200根预热不足跳过。原 V3 A 规则固定不优化，同时输出四周期结构同向的简单基线；每合约、每时段、每策略同一观察期限不重复开观察。不模拟下单；下根开盘为参考，6h/24h/72h对应短中长，末根收盘评价正负方向及最大顺逆向波动。前2/3期间与后1/3留出期间分开统计，前段未到期的样本不跨边界。最近72小时不发新回测信号使全组有足够未来观测。样本为已选当前存续合约，有选择/幸存偏差；不含费用、滑点、实际资金费、强平、资本风险、撮合；非盈利回测，跨币事件相关，留出样本不是独立外部验证，样本0则准确率未知。BT_SUMMARY 为数量、覆盖、分组、分段统计，BT_SYMBOL 为历史覆盖及原始命中计数，BT_MISSING 为失败。
示例：
```json
{"mode":"multi_backtest","bar":"4H","signal":"all","min_quote_volume":10000000,"volume_bar":"15m","hist_count":3,"deep_limit":0,"backtest_days":30,"symbols":["BTC-USDT-SWAP","ETH-USDT-SWAP","BCH-USDT-SWAP","HOME-USDT-SWAP"],"request_id":"unique-per-request"}
```

## V3.2 三类机会模型独立历史研究
默认 min_quote_volume 1000000 USDT（用户新门槛）。新增 mode=model_backtest，保留 multi_backtest、multi 及 V2 模式不变。采用 V3.1 相同逐时点历史回放、前段/后段留出、6/24/72h、同策略/期限去重；另外预先固定三个研究假设：continuation（高周期同向、15m结构/MACD同向、收盘突破、相对成交额>=1、延伸<=1.5ATR、无反向背离）；pullback_recovery（高周期同向、先前15m回调/反弹、当前结构同向、重返EMA20或MACD交叉、量能>=1、距EMA20<=2ATR、无反向背离）；divergence_reversal（目标主周期已确认背离、前一主周期未形成目标方向结构、当前主周期不再反向、1H与15m结构确认、MACD和量能支持、突破或交叉确认、波动延伸控制）。多空镜像。只用于研究，不进入现行 A 正式筛选，无阈值优化。MODEL_SELFTEST为规则单测。读取 BT_SUMMARY 统计及 BT_SYMBOL、BT_MISSING；组内比较 A、四周期同向基线和三个研究模型，区分样本数和后段留出表现。任何样本偏差与费用、滑点、资金费、强平等限制同V3.1；样本极少时不宣称胜率、效果或盈利。
示例：
```json
{"mode":"model_backtest","bar":"4H","signal":"all","min_quote_volume":1000000,"volume_bar":"15m","hist_count":3,"deep_limit":0,"backtest_days":45,"symbols":["BTC-USDT-SWAP","ETH-USDT-SWAP","BCH-USDT-SWAP","HOME-USDT-SWAP","SOL-USDT-SWAP","ZEC-USDT-SWAP"],"request_id":"unique-per-request"}
```

## V3.3 流动性分档严格筛选（实时）
保留用户指定的100万 USDT完整24h报价额初筛门槛。对当前 mode=multi 增加流动性质量覆盖层，V3.0技术评级、既有历史回测不变。所有候选必须有有效最佳买卖报价、报价时间与查询快照相差不超过120秒；成交额>=1000万价差不超过30bps（0.30%），成交额不足1000万价差不超过15bps（0.15%），低成交额还要求最近96根15m K线至少90根有成交、最大单根15m成交额占24h总额不超过25%。基本流动性失败的A/B降为C，保留原等级和原因供研究。低成交额A类另需15m相对成交额>=1.5、1H>=1.0、已收盘突破的延伸距离<=1倍15m ATR；不满足降B等待确认。价差仅当时最优买卖报价，不代表盘口深度、实际滑点或成交保证；阈值为未回测的保守研究设定，不宣称胜率改善。V3_SUMMARY包含 before_liquidity_groups、liquidity_tiers，V3_RESULT记录liquidity_quality、base_grade及降级理由。历史模式仍为旧规则（不含历史盘口）；V3.3无自动交易或监控改动。

## V3.4 独立研究：K线可还原的 V3.3 流动性门控
新增 mode=liquidity_backtest（1–6个指定合约，14–60天），同一历史快照逐时点比较 strict_A、structure_baseline、strict_A_candle_gate。最后一项仅应用 V3.3 可由当时完整确认K线还原的条件：低成交额档的活跃度、成交额集中度、15m/1H相对成交额与ATR延伸。历史最佳买卖报价与报价时差未取得，明确 quote_status=UNVERIFIED、full_live_v33_validation=false；不得当作完整V3.3历史表现。BT_SUMMARY提供前段/后段、六方向、raw_gate_counts（按当时成交额档的原始信号次数）及 paired_holdout（同一旧A留出样本按通过/淘汰分组，非独立策略）。方向性平均正负变动比与最大逆向波动不是实际交易盈亏比或资金回撤；无手续费、资金费、滑点、强平和仓位模拟。LIQ_BT_SELFTEST 为边界测试。实时 mode=multi 及旧模式不变，不开启监控或交易。

## V3.5 有边界自主研究与策略晋级
mode=evolution_backtest，仅100万U与60天固定；固定12币同一历史窗口（BTC、ETH、SOL、HOME、ASTER、DOOD、BCH、ZEC、XRP、ADA、LINK、DOGE）。六币可用于程序验收但不能晋级。按固定28日UTC epoch，前32天训练选择一项额外过滤（仅量能1.5/2倍、ATR<=1、平衡RSI、1H量能>=1.2），后两个14天留出分别验证。每组训练和两个留出均需基线>=40、候选>=30、保留率>=60%、方向命中提高>=10个百分点、理论中位数方向变动为正且不劣、逆向波动中位数不劣；只允许基线A降B，绝不新增A或降低V3.3流动性条件。所有12币完整且无历史缺失、验证epoch不与上次已完成评估重叠才可将 EVO_SUMMARY.next_policy 写入独立分支 okx-radar-policy.json；未晋级可只更新新epoch检查点。读取原policy SHA/内容核对 before_policy，原子写入，禁止任意代码自动修改。本次初始revision=0、无额外过滤。实时仍输出 engine=V3.3/rule=strict-v3.3-liquidity 和 policy_revision/policy_groups；同实际grade进行提醒。历史成交报价和时间未验证，方向比较是事后配对K线子样本，不等同真实收益；候选集合固定，跨币事件相关，样本少、风险恶化、缺失、过期或冲突时不晋级。EVO_SELFTEST检查规则边界。不自动交易、不调整底层标准、不修改原筛选器、主分支、微信推送或付费设置。
