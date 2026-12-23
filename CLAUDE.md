# ZZ工作台 · 交接手册（给接手的 Claude 看）

新对话开始先读这份文件，再动手。用户做过的决定和否决过的方案在 `docs/DECISIONS.md`；换用 OpenAI / 其他模型时看 `docs/MIGRATION.md`（`AGENTS.md` 是给其他助手的入口）。**新决定同时写进 docs/DECISIONS.md**，不只存在某个 AI 的记忆里。仓库是**公开的**，本文件和代码里不放任何密钥、个人或机构名称。

- 网站：https://zzping01-creator.github.io/tmt-stock-radar/
- 仓库：https://github.com/zzping01-creator/tmt-stock-radar
- 用户：港股 / 中概科技研究员，用中文沟通；要结论和可用的结果，少讲过程。

## 1. 硬性规则（不能违反）

1. **不出现机构名称**：网站任何地方都不能出现用户雇主的名字（中英文都不行）。CCASS 参与者里与之相关的名称一律显示为"某中资机构"，在入库的 CSV 里也要替换掉，规则在 `scripts/modules_ext.py`。新增模块时同样要处理。
2. **密钥只放在 GitHub Secrets**：`ALPHAPAI_API_KEY`、`IFIND_REFRESH_TOKEN`。不要把密钥粘贴到对话、代码或文件里，也不要让用户粘贴。
3. **Actions 日志只打印数量、日期和成功/失败**，不打印 Alpha派、iFinD 返回的具体内容（仓库公开，日志也公开）。
4. **Alpha派授权内容不转载全文**，网站只展示标题、机构、日期和 AI 简报。
5. **Alpha派处于测试阶段**：`config.yaml` 里 `alphapai.scope: test`，只跑 0700 / 9988 / 3690 三只，单次研值上限 1000。用户明确说"正式"之前，不改成 `full`，也不对每只股票都调用一次。
6. **业绩日期不用 Yahoo**，用 Alpha派。
7. **`kaizhu2/workbuddy` 是别人的仓库**，只参考设计思路（kaizhu2.github.io/workbuddy），不往里推送。
8. 用户之前**授权直接推送到 main**。但涉及删除数据、改动密钥、花研值的操作，要先说明再做。
9. **同花顺 iFinD 不要并发跑**（2026-12-16 用户要求）：iFinD 按设备计数，Actions 每次运行是一台新机器，同时跑会报 -1303 Device exceed limit。所有调用 iFinD 的 workflow（daily / ifind-probe / ifind-test）共用 `concurrency: group: ifind` 自动排队；手动测试也要等上一个跑完再触发。再遇到 -1303：请用户在 iFinD 数据接口账号页点 Access Token 的刷新按钮（不要动 Refresh Token），代码会自动换新 token。

## 2. 架构

```
GitHub Actions（.github/workflows/daily.yml）
  ├─ scripts/update.py        行情 + 一致预期 + 打分 → data/latest.json（自选股 47 只）
  ├─ scripts/modules.py       港股通、预期修正、催化剂日历、首页；内部调用 modules_ext / market_ext / alphapai_intel
  │    ├─ modules_ext.py      CCASS、拥挤度（自选池）、ETF（港美）、信号验证
  │    ├─ market_ext.py       全市场拥挤度（A 股申万一级 / 港股通全体 / 标普500）、A 股 ETF 与国家队
  │    └─ alphapai_intel.py   Alpha派研报 / 点评 / 会议热度、评级与目标价变化、纪要、AI 简报
  │    └─ earnings_cal.py     科技公司业绩日历（Alpha派 公告与业绩会 + iFinD A 股披露日 + 规则推算）
  ├─ scripts/industry.py      半导体景气 → semi.json；互联网 → internet.json；AI 模型热度 → ai_heat.json；宏观事件日历 → macro_events.json（免费公开数据）
  ├─ scripts/catalysts.py    催化剂与预期差 → catalysts.json（汇总业绩日历 / 催化剂 / 公司事件 + Yahoo 季度预期、历次 EPS 意外、期权；不调用 Alpha派、iFinD）
  ├─ scripts/event_study.py  业绩事件研究 → event_study.json（catalysts.py 之后跑：历次业绩后 1/5/20 日走势 PEAD + 期权隐含 vs 历史实际；Yahoo 5 年日线和期权；没有期权数的行写回 catalysts.json）
  ├─ scripts/rev_breadth.py  预期修正广度 → rev_breadth.json（us.py 之后跑：Yahoo 当前 30 天 vs 之前两个月 + iFinD 月末一致预期 5 年月度，缓存 mkt/rev_breadth_eps.csv；每日存档 mkt/rev_breadth_daily.csv）
  ├─ scripts/events_hk.py     港股公司事件（回购、董事 / 大股东权益披露、重要公告）→ hk_events.json
  ├─ scripts/macro.py         宏观（恐慌与风险、中美宏观、跨资产）→ macro.json；行业 · AI → ai_industry.json（只用免费公开数据，不调用 Alpha派）
  ├─ scripts/shortmargin.py   港股卖空（港交所日报 + 证监会淡仓）→ hk_short.json；A股融资融券（东方财富）→ margin.json
  ├─ scripts/shareholder.py  个股分红与股东回报（自选股 + 全球股市；Yahoo 派息 / 现金流，缓存 mkt/shareholder_raw.json 每 6 天刷新）→ shareholder.json
  ├─ scripts/free_float.py    自选港股实际流通股 → free_float.json（squeeze / short_candidates 当次用，update.py 打分下次运行用）
  ├─ scripts/squeeze.py       空头拥挤与逼空风险（淡仓、卖空比例、FINRA 美股空头头寸）→ squeeze.json，在 shortmargin.py 之后跑
  ├─ scripts/holdings.py      13F 机构持仓、公募基金持仓
  ├─ scripts/ifind.py         同花顺 iFinD HTTP 接口封装（refresh_token → access_token）
  ├─ scripts/consensus_ifind.py  iFinD 一致预期（港股 *_hks、A 股 *_stock），update.py 调用 → data/consensus_ifind.json
  ├─ scripts/bbg_template.py / bbg.py  Bloomberg 一致预期：生成 BDP 模板 / 读用户刷新后的数值版 → 加密 data/bbg/consensus.enc.json（本地 / 对话里跑）
  ├─ scripts/bbg_hist_template.py / bbg_hist.py  一次性：BBG 5 年月度历史一致预期 EPS 模板 / 读取 → 明文 /mnt/project-files/bbg/hist/eps_hist.csv（不入库）+ 加密 data/bbg/eps_hist.enc.json（给 PE band 换 BBG）+ 派生密文 data/bbg/hist_derived.enc.json（配对页修正差历史、修正广度月度历史）
  ├─ scripts/my_model.py      我的模型：从用户自己的 Excel 只抽数字 → data/my_models/<代码>.json（本地 / 对话里跑，不在 Actions 里跑）
  ├─ scripts/industry_db.py   行业跟踪：用户收到的公司 / 行业数据库（xlsx）只抽少数指标 + 边际信号 → **加密** data/industry_db/<代码>.enc.json（本地 / 对话里跑）；scripts/vault.py 加解密
  ├─ scripts/pe_band.py       个股拆解的 PE band（iFinD 历史一致预期月末快照 + Yahoo 周线）→ data/pe_band.json；另写公开的周线股价 data/pe_band_px.json 和周线汇率 data/fx_weekly.json，给浏览器算 BBG 版（assets/peband_bbg.js）
  ├─ scripts/weekly.py        技术面以周线为主：自选股周 K、周线状态、日周冲突、支撑 / 阻力 / 失效位（Yahoo 7 年日线合成周线）→ data/weekly.json、data/weekly/<代码>.json；只展示，不进打分
  ├─ scripts/pairs.py         配对与相对价值（只读 pe_band / prices / latest / consensus_ifind，不联网）→ data/pairs.json
  ├─ scripts/ic_track.py      实盘滚动 IC（只读 factors_history.csv + data/prices，不联网）→ data/ic_track.json
  └─ scripts/short_candidates.py  空头候选（只读 latest / pe_band / hk_short / hk_events / mkt/hk_ann / calendar 等，不联网）→ data/short_candidates.json
  └─ scripts/us.py           全球股市板块（不含中概，config.yaml `us.stocks`）：Yahoo 行情 + 一致预期 + 池内截面打分 → data/us.json、data/us/detail/<代码>.json（复用 update.py 的因子和 score_cross）
  └─ scripts/us_extra.py     全球股市补充：已公布业绩日（Alpha派 公告列表 + Yahoo 已确认）、PE band（复用 pe_band.us_band，每周）、期权、13F 变化 → data/us/extra.json、data/us/peband/<代码>.json
GitHub Pages：根目录下的静态 HTML，读 data/*.json
```

- **运行时长（2026-12-22 核对）**：全量运行现在约 15–25 分钟（最长 36 分钟），不再是早期的 6–7 分钟。
- **运行时间**：每个交易日两次（香港时间 07:30、17:30），也可手动触发。push 改动 html/assets/config/scripts 也会触发。
  - **只改页面**：只改 `*.html` 或 `assets/` 时，不重算数据，约 1 分钟重新部署。
  - **改了脚本或配置**：全量运行，约 15–25 分钟。
- **手动触发**：`gh api -X POST repos/zzping01-creator/tmt-stock-radar/actions/workflows/daily.yml/dispatches -f ref=main`。`gh workflow run` 在这个环境里不可用。
  - 可以带参数 `-f inputs[alphapai_scope]=off`，这一次运行不调用 Alpha派。
- **推送**：`git fetch && git rebase origin/main && git -c push.negotiate=true push origin HEAD:main`。Actions 会自己提交 data/，所以推之前一定要先 rebase。
- **本地预览**：`python3 -m http.server`，然后用 Playwright 截图检查，桌面看 1440 宽，手机看 390 宽。

## 3. 页面与数据

导航顺序（用户指定）：首页、自选股（打分 / 配对与相对价值 / 做空 / 观点跟踪）、全球股市（2026-12-20 加，导航名原为「美股」，用户当天改名）、宏观（恐慌与风险 / 中美宏观）、行业（AI 行业 / 互联网）、Consensus（预期修正 / 修正广度）、资金面（港股通 / CCASS 大户 / 港股卖空 / 空头拥挤 / 融资融券 / ETF 资金 / 拥挤度 / 13F 机构持仓 / 基金持仓，鼠标悬停展开二级菜单）、技术面（信号验证）、重要事件日历（催化剂与解禁 / 业绩日历 / 催化剂与预期差 / 业绩事件研究 / 公司事件）、Alpha派。

| 页面 | 数据文件 | 主要来源 |
|---|---|---|
| index.html 首页 | home_market.json、home.json、latest.json、crowding.json | 汇总。**2026-12-17 重新设计成「市场总览」**（用户：首页要一下子看清市场主要情况，象限图保留）。从上到下：**个股搜索框**（2026-12-19 用户要求放最上面；assets/search.js，`ZZSEARCH.mount`：按名称、简称 / 英文名（search.js 里的 `ALIAS`，新增自选股时补一行）、代码 700 / 0700 / 00700 / 700.HK、ADR 代码如 BABA、子行业关键词如"游戏"匹配，回车或点击进 score.html#代码；只搜自选股；按 / 键聚焦）→ 今日市场（**2026-12-22 用户改成三组 bullet，不写 5 日数据**：①市场：港股 / A 股**最近一个已收盘**交易日（用户 12-22 再次强调：不写盘中、不写 5 日 / 20 日；交易时段内运行时港股用 macro.json spark 倒数第 2/3 点，A 股用上证日序列去掉今天）+ 隔夜美股，各标日期和星期；自选股大涨大跌用 data/prices 收盘价同样截到已收盘日；页面不再回退显示旧 summary；②工作台变化：信号翻转、象限右上新进 / 移出、恐慌温度换档、风险闸门变色、下一财年 EPS 7 天修正 ≥5%（覆盖 ≥5 家），观点提醒（加密，只在浏览器解开后加一条）；③重要股票：象限右上前 3、自选股 ±5% 大涨大跌、30 天预期上修前 3、南向当日自选股净买卖、7 天内业绩 / 解禁。全部规则生成（`home_market.py build_brief`），不花研值；没有变化就不写、不写没有数据支持的原因；与上一交易日对比的状态存 data/mkt/home_state.json（留 15 天）。下面仍是风险闸门一排）→ 三地市场卡（港股 / A 股 / 美股：指数涨跌、120 日走势、成交额 / 宽度 / 集中度分位、热度，港股加卖空比例、A 股加两融、美股加 VIX）→ 资金流向（南向含全市场 5 日买卖前 5、港股卖空、宽基 ETF 与两融、中概 ETF 申赎）→ 跨资产与情绪（中美恐慌温度 + 资产表）→ 行业轮动（三地行业 20 日前后 5 + 成交分位）→ 自选股象限（保留）+ 自选股概况 / 信号变化 / 未来两周事件 → 自选股板块热力图。去掉了自选股打分表、IC 卡片、自选股港股通、拥挤度子行业条形（都在各自页面）。`scripts/home_market.py` 只汇总其他脚本的 data/*.json、不联网，workflow 最后一步跑 |
| score.html 自选股打分 | latest.json、pe_band.json | Yahoo 行情与一致预期、东方财富港股通。**个股拆解的 PE band**（2026-12-16 加；12-17 用户要求改成**下一年 PE**：2026 年的周用 FY2027 EPS，财年按结束年份记；非 12 月年结的公司（阿里、阿里健康、新东方、东方甄选、好未来）用当前财年的下一财年，如阿里 2026 年 12 月用 FY2028（3 月结），用户 12-17 定）：近 5 年周线 PE + 均值 ±1σ/±2σ，旁边是股价与倍数通道。港股（`basis: fy_next`）：iFinD 一致预期 EPS 的月末快照，每个快照用于之后一个月、取「下个月所在财年 +1」，最后一周用当天快照；缓存 mkt/pe_band_eps.csv（asof/code/fy/eps，无前视），之后每次只补新月份和今天；财年结束月取 Yahoo lastFiscalYearEnd（mkt/pe_band_meta.json）；EPS 是财报货币，按当周汇率换成港元，不一致的在 stocks 里写 `pe_ccy`（赤子城 = CNY）。美股中概（`basis: fy_next_actual`）：iFinD 没有、Yahoo 也没有历史一致预期，所以已披露完的财年用 Yahoo `get_earnings_dates` 实际 EPS（经调整）四季相加（发布日 → 季度末按财年结束月推），未披露完的两个财年用 Yahoo `earnings_estimate` 0y / +1y；往年是事后实际值（有前视），页面写明；当前值与 Yahoo forwardPE 一致。缺季的财年（斗鱼、虎牙个别年份）那一年留空。EPS 货币用 trailingPE 反推判断是否换汇（`eps_fx`）。EPS≤0、PE>300 或超过自身中位数 3 倍的点不画、不计均值；不足 52 周不出图。亏损股（商汤、知乎、优必选、万国、MiniMax、智谱、小马智行）无图。**2026-12-22 口径核对**（与 BBG 12-22 快照逐只比，按 ADS 换股比例和币种换算到每港股）：大多数港股 iFinD 与 BBG 差 ±5% 内；问题三只——宝尊 iFinD 2023-10 后无数、汽车之家 2026-01 后无数（且当时比 BBG 高约 1.8 倍），原代码无限期沿用旧快照（还是另一财年）导致倍数错，已改为快照超过 62 天（`STALE_DAYS`）不再沿用、最新快照过期则不出图；新东方 iFinD 每股 EPS 约为 BBG 的 1.6 倍且 2026-01、07 两次整体跳变，config 写 `pe_band_skip` 不出图。不出图的原因写在 pe_band.json `skipped`，页面显示。历史上部分公司（百度 2026-07、腾讯音乐 2024-08 等）iFinD 有两年同时大幅跳变，可能是口径切换，未处理。**数据源规则（用户 2026-12-22）：除 A 股可用 iFinD 外，其他市场的财务预测优先用 BBG，没有再用 Yahoo**；PE band 等 BBG 5 年月度历史模板拉回后，非 A 股整条换成 BBG。iFinD 一致预期是券商均值，阿里等历史上跳动明显（2024-08 前后）。注意：与 config 里的 pe_5y_avg（Coverage Tracker）口径不同，打分仍用后者。**PE band 换 BBG（2026-12-22）**：非 A 股（港股、美股中概、全球股市）在浏览器解锁后用 BBG 5 年月度历史（data/bbg/eps_hist.enc.json，最近一个月接每周快照）重算整条下一年 PE band（assets/peband_bbg.js `ZZPB.band`，同样的财年规则、62 天过期、3 倍中位数剔除、≥52 周）；股价 / 财年结束月用 data/pe_band_px.json（自选股）或 data/us/peband/<代码>.json（全球股市），汇率用 data/fx_weekly.json；惯用口径 GAAP 的用 BBG GAAP EPS。BBG 版和原口径当前 PE 相差 >2.2 倍或 <0.45 倍（多半是单位 / ADR 比例）、亏损或不足一年时退回原口径并写原因。没解锁时仍显示 iFinD / Yahoo 版；pe_band.json 本身没变；配对、空头候选、观点跟踪 12-23 起也用 BBG 版（见表下「下一年 PE 全站统一口径」）。BBG 版出来后新东方、汽车之家、宝尊、儒意都有图（`pe_band_skip` 只影响原口径） |
| score.html 周线（排名表「周线」列、个股拆解「周线定方向，日线看时机」） | weekly.json、weekly/<代码>.json | **2026-12-22 加**（用户：以前以周 K 为主；现有技术面全是日线）。周线定方向、日线只看时机，**只展示，不进打分和信号**（用户选「先展示，回测后再定」）。状态只用已收完的周（港股周五 16:30、美股纽约周五 16:20 之后才算）：上升 = 周收盘 > 30 周线且 30 周线高于 4 周前，下降 = 两项相反，其余震荡；日线时机 = 20 日线 + MACD；日周相反时写「日线反弹 / 日线回调」；支撑阻力 = 近 3 年周线波段高低点（前后 3 周）3% 内合并；失效位 = 30 周线。图：周 K 5 / 2 / 1 年（10 / 30 周线、成交量、周 MACD，高低差 >3 倍用对数轴），「日线 1 年」切回原来的价格均线图 + 日线 MACD；手机默认 1 年。前端 assets/weekly.js（`ZZWK`）。均线 10/30 周是助手选的，用户可改（weekly.py `MA_S / MA_L`，weekly.js 同步）。**没做**：形态识别（容易误判，放最后）、全球股市 |
| score.html / us.html「分红与股东回报」 | shareholder.json；mkt/shareholder_raw.json | **2026-12-23 加**（用户：个股信息加分红率和股东回报率）。只展示，不进打分；前端 assets/shreturn.js（`ZZSR.mount`）。口径：股东回报率 = 股息率 + 回购收益率（用户没说是不是指 ROE，所以 ROE 也列一格）；股息率 = 近 12 个月每股派息（除净日，含特别股息，税前）÷ 现价；分红率 = 近 12 个月派息 ÷ 近 12 个月归母净利润（报表口径，亏损不算）；回购收益率 = 滚动 12 个月回购（现金流量表，Yahoo 没有就用最近财年，页面写明截止月）÷ 总市值，毛额，不扣股权激励增发。派息用主上市地代码，不涉及 ADR 比例；现金流按 fx_weekly 汇率换算。另有近 4 个财年表、BBG 下一财年股息率 / 分红率（浏览器解锁后，BEST_DPS ÷ EPS，股息率再 ÷ PE）、港交所近 90 天回购。ROE 绝对值 >200% 不显示。自动提示：单次派息异常大、近 12 个月派息 ≥1.8 倍前一年、去年同期派过今年没有；人工核对过的写 config.yaml `shareholder.notes`（联通 2026 停派中期息、阿里健康和唯品会特别股息），替换自动提示。**回购滚动 12 个月（2026-12-23 用户质疑京东 12.6% 后改）**：Yahoo 没有滚动数的 11 只（京东、阿里、腾讯音乐、B站、BOSS直聘、满帮、唯品会、好未来、新东方、虎牙、汽车之家）从公司公告拼，写在 config.yaml `shareholder.buybacks`（来源区间和拼法在 text，`min` = 下限，页面显示 ≥），**每次业绩后要更新**，end 超过 200 天自动失效退回上一财年数并标红「偏旧」；携程、网龙没找到披露，仍是上一财年数。上一财年数两个方向都会错得很远（好未来 11.5% → 1.3%，腾讯音乐 0.3% → 4%） |
| score.html「我的模型」 | data/my_models/<代码>.json、index.json；consensus_detail.json | **2026-12-17 加**（用户：对部分公司有深度跟踪、财务模型和行业数据库，要呈现在个股页）。个股拆解卡片里、统计行下面一块：目标价 / 空间 / 目标价与现价对应下一年 PE / 我的经调整 EPS vs 一致；模型要点（自动从数字生成）；我的预测 vs 一致预期（一致预期用网站已有的 Yahoo 经调整 + iFinD 报表口径，**不用模型里的 VA 一致预期**，差异 ≥5% 加粗）；SOTP；核心假设年度（近 2 年实际 + 3 年预测）与季度（近 4 季 + 预测），分部收入 / 同比 / 费用率；我的观点**已移到加密的观点跟踪**（见 views.html 一行；my_models JSON 里的 view 留空，只作旧格式兼容）。**流程**：用户在对话里发 xlsx → `python3 -I scripts/my_model.py 0700.HK 文件.xlsx` → 只提交 JSON（.gitignore 已排除 *.xlsx；模型里有机构名称的工作表和 VA 数据，绝不入库）。读哪个工作表、哪些行在 config.yaml `my_models.<代码>`（按行名称匹配）；新公司照腾讯的写法加一段。腾讯：损益在 PLDr 页（用户说的 IS），估值在 SOTP 页。只推 data/my_models/ 时 workflow 只重新部署。**版本记录**（用户 2026-12-18：模型会定期更新，要知道网站用的是哪一版）：每次抽取在 data/my_models/versions.json 追加一条（文件名、Excel 最后保存时间（香港时间）、SHA-256 前 10 位指纹、上传日期、最新实际期、目标价、说明），同代码同类型最后一条 = 在用；`--name 原文件名 --note 说明 --date 上传日`；不记 Excel 作者等个人信息，文件名过 MASK。页面：「有我的模型」下「版本记录」可展开，我的模型块标题写当前版本。kind 预留「行业数据」，用户上传行业数据库时用同一个 `register()` 登记。入口：自选股页「个股拆解」标题下「有我的模型：」按钮，排名表和卡片标题有「我的模型」小标签，直达链接 score.html#0700.HK。**2026-12-17 坑**：workflow 推数据被拒后曾 `rm -rf data` 再放回旧副本，把刚推的 data/my_models 删了；已改成只覆盖本次生成的文件并从 origin/main 取回 data/my_models。仓库公开，用户 2026-12-17 说暂时公开没事，之后再改私有 |
| score.html「行业跟踪」、internet.html「本月边际变化」 | data/industry_db/<代码>.enc.json、index.json、vault.json | **2026-12-18 加**（用户：定期收到公司 / 行业数据库，不要全部罗列，只呈现游戏流水、广告等的边际变化）。每家公司在 config.yaml `industry_db.<代码>` 挑少数指标（按工作表 + 行名，`after` 区分重名行，`scale` 换单位）和分项（`mixes`：from/to 之间各行，`total` = 合计行，算近 3 月同比变化里各项贡献；`kpi` 把分项合计当指标）。信号（排序）：季度至今跟踪同比 vs 我的模型当季同比差 ≥5pp（`model` 指 my_models 的行）> 近 3 月同比转正 / 转负 > 近 3 月同比比前 3 月加速 / 减速 ≥10pp；停更 >2 个月的指标不出信号。个股卡片：本月边际变化、跟踪 vs 我的模型、拉动 / 拖累、关键指标表（单月 / 近 3 月 / 前 3 月同比 + 24 个月同比迷你图）、待上线游戏；互联网页汇总各公司信号。已接：腾讯（腾讯核心业务数据库）、网易（三家游戏流水跟踪里的网易两页）、B站（B站数据库：游戏、效果广告分行业、电商；流量 / 直播停在 2024 不接）。**保密（用户 12-18 选定）**：数据库是第三方的、不得转发，仓库和网站公开 → 只存密文：每个文件随机 AES-256-GCM 密钥，用 vault.json 的 RSA-3072 公钥包起来（加密不需要口令）；私钥用口令 PBKDF2-SHA256 60 万次加密也放 vault.json；进站口令在浏览器解密（assets/vault.js，口令来自进站口令门 gate.js）。**口令不写进任何文件、记忆、日志**；换口令 `ZZ_VAULT_PASS=旧 ZZ_VAULT_NEW=新 python3 -I scripts/vault.py rekey`（数据文件不用重做）；查看明文 `ZZ_VAULT_PASS=… python3 -I scripts/industry_db.py --dump 0700.HK`。网站、仓库、日志里不写数据库出处（文件名去掉【…】），xlsx 不入库，脚本日志只打数量。**流程**：用户发 xlsx → `python3 -I scripts/industry_db.py 0700.HK 文件.xlsx --name 原文件名 --note 说明 --date 上传日` → 提交 data/industry_db/ 和 versions.json（kind=行业数据）。数据库改格式时脚本会列出"没找到"的行，按新行名改 config。index.json 公开（只有公司名、日期）。workflow 推数据重试时从 origin/main 取回 data/industry_db |
| views.html 观点跟踪 | data/views.enc.json（加密） | **2026-12-18 加**（用户：PM 视角先补观点跟踪）。每只股票：方向（多 / 空 / 中性 / 观察）、评级、信心、基准 / 牛 / 熊目标价、期限、复核日期、投资逻辑、催化剂、风险、改观条件（可带 `when: "指标 比较符 数值"` 自动检查）。**源文件是明文 YAML，放项目文件夹 `/mnt/project-files/views/views.yaml`，不入库**；`python3 -I scripts/views.py --src 该文件` 校验 → 补建立观点日收盘价 / 基准价（方向改变时重置）→ 内容变化记 updated、方向 / 评级 / 目标价变化记 history → 写回源文件 → 用 industry_db 的 vault 公钥加密（不需要口令）。可检查指标：price、ret、rel、eps30、eps90、breadth、pe（下一年 PE）、pe_z、score、crowd、short（淡仓占流通股）、short_chg4、kpi:<行业跟踪 id>（近 3 月同比）、kpi1:<id>（单月同比）。自动检查：到牛 / 熊目标价（5% 内为接近）、多头到基准目标价（没写用我的模型 SOTP）、复核日期、两周内业绩、观点 >90 天没更新、打分信号与方向相反。检查在浏览器里做（assets/views.js，读公开 JSON + 解密行业跟踪），Actions 不需要口令。显示：views.html（提醒、一览、完整个股卡片、未写名单、写法）、首页右栏「观点提醒」（触发 / 接近前 5 条）、打分页个股拆解卡片里的**精简观点卡**（2026-12-19 用户定：两处都放、读同一份数据；精简卡 = 方向 / 评级 / 信心、`summary` 简短 thesis（一两句，没写则取 thesis 前两条）、熊 / 基准 / 牛目标价与距离 + 标尺、建立以来收益、触发 / 接近的提醒；没写观点的股票显示一行占位）。腾讯 12-19 先用 Alpha派 已有 AI 简报（intel.json，不额外花研值）+ PE band + 我的模型写了草稿，note 里写明，等用户改。**其余 46 只 12-22 也写了草稿**（用户：做法跟腾讯类似）：方向一律「观察」、评级 / 信心空着；内容来自各自 Alpha派 简报；目标价是机械算法（下一年 EPS = 现价 ÷ PE band 当前 PE，港股 iFinD / 美股 Yahoo 一致预期；基准 = 近 3 年周度下一年 PE 中位数，牛 = max(80 分位, 当前) × EPS +10%，熊 = min(20 分位, 当前) × EPS −15%，倍数上限 2 倍当前 PE），亏损股 / 覆盖 <5 家 / PE band 不足一年的不给目标价；自动规则 = EPS 30 天下修 >10%（只对有 PE 的）、PE 升到均值 +1σ（已高于的 +0.7σ）、相对基准跑输 20%，网易 / B站加行业跟踪 kpi；复核日 = 下次业绩日。生成脚本没入库（一次性），每只 note 写明口径。**全球股市市值前 30 只 12-22 也写了草稿**（用户选「先写市值最大的 30 只」，同意新生成 Alpha派 简报约 285 研值）：`scripts/ap_us_briefs.py` + 手动 workflow `us-briefs.yml`（输入 codes / n / cap；逐只提交、等答完、查余额再提交下一只，累计到 cap 或剩余不够再答一只就停）→ data/us/intel_briefs.json（只作素材，页面不读）；实际 29 只、共 294 研值，Arm 因额度没做。PLTR 简报 0 条引用、可信度低；存储三家（美光、三星、海力士）盈利在周期高位，不给 PE 分位目标价；博通、应用材料、PANW 的 PE band 没有当前值也不给。美股目标价 EPS 用 Yahoo（PE band 口径，往年有前视），BBG 是密文、Claude 读不到所以没用。全球股市的观点：views.js 从 us.json / us/peband 取价格和 PE，相对收益 = 个股明细相对走势 ÷ 建立时（`set_rel`），us.html 个股拆解里显示精简观点卡（没写的不显示），views.html 卡片链接到 us.html#代码。**网页编辑（2026-12-19 用户要求）**：views.html 每张卡「编辑」、「＋ 新增观点」，个股页观点卡「编辑」链到 views.html#edit=代码（assets/views_edit.js）。保存时浏览器补 updated / history / set_*（规则同 views.py stamp），用 vault 公钥加密这一只，再用**用户自己的 GitHub 细粒度令牌**（只给本仓库 Contents 读写，存本机 localStorage 键 `zz_gh_token`）经 contents API 改 data/views.enc.json 里这一只（409 冲突重读重试）。密文格式 v2：`{v:2, items:{代码:{key,iv,ct,at,src}}}`，每只单独加密，`src` = web / claude。**以密文为准**：Claude 读不到网页改的内容（没有口令），views.py 遇到 src=web 且 at 晚于 YAML 里 `_synced` 的股票默认跳过、保留网页版本（`--force 代码` 覆盖，`--delete 代码` 删除）；YAML 里没有的股票原样保留。所以用户在网页上改过某只后又让 Claude 改这只，要先请用户把网页上的最新内容说一下（或贴出来），合进 YAML 后再 --force。workflow：push 改 data/views.enc.json 只重新部署，数据推送重试时从 origin/main 取回它。用户口述观点时：改 YAML → 跑脚本 → 只提交 data/views.enc.json。提醒只在网站上，没有推送 / 邮件（要推送需在 Secrets 放口令，用户未要求） |
| revisions.html | revisions.json、consensus_history.csv、consensus_ifind.json | Yahoo 一致预期（每日缓存 consensus_cache.json）；iFinD 一致预期（2026-12-16 加）：修正榜加「iFinD 30天 / iFinD覆盖」两列（只一手港股，ADR 代码的中概仍只看 Yahoo），另有「A 股科技」一栏（名单 = earnings_calendar.a_tech）。指标 `ths_fore_eps_mean_consensus_hks/_stock`、`ths_fore_np_mean_…`、`ths_fore_mob_income_mean_…`（收入）、`ths_eps_fore_org_num_…`（家数），参数 [财年, 截止日 YYYY-MM-DD]，截止日可取历史时点，7/30/90 天修正直接取。财年：4 月起 FY1 = 当年+1，1–3 月 FY1 = 当年（与 Yahoo +1y 对齐）。**iFinD 没有**：美股、季度一致预期（报告期参数被忽略）、目标价、评级、上调/下调家数（问财 hkstock 有研报级目标价和评级，未接）。iFinD EPS 中位约为 Yahoo 的 0.88，疑似报表口径 vs 经调整口径，不要混用水平值 |
| revisions.html「BBG」、catalyst.html 预期动量 / 本季预期 | data/bbg/consensus.enc.json（加密）、index.json、universe.json | **2026-12-21～22 加**（用户：有公用 Bloomberg 终端和 VA 权限但没有 API；**财务预测的趋势用 BBG**，每周刷新一次）。**流程**：`python3 -I scripts/bbg_template.py 模板.xlsx` 生成带 BDP/BDH 公式的模板（名单 data/bbg/universe.json：232 家 = Coverage Tracker A+H 67 + 全球股市 165，字段 BBG 代码 / 工作台代码 / 名称 / 组 / 惯用利润口径）→ 用户在公用机刷新后**直接另存为** BBG_YYYYMMDD.xlsx 发来（2026-12-22 起不用转数值：bbg.py 用 data_only 读 Excel 保存的公式缓存值；最新一份出现 #N/A Requesting Data / #NAME? 或空格超过 40% 时停下报告，`--force` 照读；在没有 BBG 的电脑上打开再保存会清掉缓存） → 放 `/mnt/project-files/bbg/raw/`（原始数字**不入库**）→ `python3 -I scripts/bbg.py /mnt/project-files/bbg/raw/`（每次重读全部文件：最新 = 当前值，每份的当前 / 1M / 3M 三个时点合成走势）→ 再跑 `python3 -I scripts/bbg_hist.py` 把这周快照接到 5 年历史后面 → 只提交 data/bbg/（密文 + 公开的 index.json）。只推 data/bbg/ 或 scripts/bbg*.py 时 workflow 只重新部署。**模板**（v0.4）：公司页 + 当前 / 1个月前 / 3个月前 三页矩阵（行 = 公司，列 = 期间块；第 1 行字段、第 2 行期间（块内后列引用第一列）、第 3 行中文；同一公式），期间用公司财年绝对写法 2026Y / 2027Q1（终端验证可用），币种覆盖 EQY_FUND_CRNCY；年度 17 项（收入、毛利率、EBITDA、EBIT、税前、经调整净利润、EPS 经调整 / GAAP、DPS、capex、FCF、家数、高低中位标准差）、季度 7 项、个股 6 项（目标价、评级、买持卖家数、下一年 PE）；加季度 = 复制最后一个季度块改一格。BEST_GAAP_NET_INCOME 是无效字段（用 GAAP EPS × 经调整净利润 / 经调整 EPS 推），BEST_OPP 与 BEST_EBIT 完全相同（已删）。**财年对齐**：财年结束月（模板「财年结束」列 > PE band 的 Yahoo lastFiscalYearEnd > A 股默认 12 月）已知时，fy0 = 第一个「期末未到或当前 EPS ≠ 1 个月前」的财年；不知道时先按 Yahoo 本 / 下财年 EPS 对齐（两年都差 <25%），再用「EPS 1 个月没变 = 已公布」（覆盖 ≥5 家，fy0 不晚于明年），最后按规则（12-22 首份文件没有财年结束列，只靠 EPS 不变曾把 SHOP 等的 FY1 错成 2028）；12-22 下午用户用 v0.4 新模板重拉（带财年结束列，232 家全部按财年结束月对齐；早上旧模板那份移到 /mnt/project-files/bbg/superseded/，不再读）；TSM、ASML、SAP、NICE 的 BEST_EPS_NUMEST 为空，覆盖家数用收入家数代替；FY1 = fy0+1 = Yahoo +1y。下季 = 催化剂页下次业绩季度（自然季度按财年结束月换算财季）。**首份数据核对（2026-12-22）**：年度覆盖 ~97%、季度 ~85%；同口径 vs Yahoo FY+1 收入中位差 0.2%、EPS 1.0%、目标价 1.3%，约 11 家 ADR 比例 / 货币单位不同；1 个月修正方向只有 62% 一致（秩相关 0.58）。**页面**：预期修正页默认「预测趋势来源 = BBG（1 个月）」（KPI、上 / 下修榜、象限横轴；没 BBG 或 PE>50 的用 Yahoo 并标（Y）），修正榜加 BBG 1M / 3M / 收入 1M 列，新增「Bloomberg 一致预期趋势」全部 232 家表（1M、3M、走势、本财年 / 后年、收入、EBIT、毛利率 3M pp、家数、分歧、目标价）；催化剂页业绩前检查表的**预期动量**有 BBG 时用 BBG（本季 EPS 1M ≥2%、收入 1M ≥1%、毛利率 3M ≥1pp、下一财年 EPS 1M ≥2%）替换 Yahoo，**预期差**有 BBG 本季时我的模型改和 BBG 比，明细里加 BBG 本季收入 / 毛利率 / EBIT / 净利润 / EPS 表。解密在浏览器（assets/bbg.js，复用 vault.js 和进站口令）。**打分仍用 Yahoo**（用户没说改；BBG 修正攒数据后和 Yahoo / iFinD 比 IC 再定）。VA 的 KPI 模板等用户发样例。**规则（用户 2026-12-22，同日细化）：A 股的财务预测可以用同花顺 iFinD；其他市场（港股、美股、台韩日）一律 BBG 优先，BBG 没有的用 Yahoo**（iFinD 在港股只作并列参考），都在浏览器里替换（Actions 解不了密）：自选股个股拆解（下一财年 PE = Yahoo PE × Yahoo EPS ÷ BBG EPS，两者比在 0.67–1.5 之间才换；一致目标价、覆盖家数、EPS 修正 1M / 3M；我的模型 vs 一致预期先列 BBG 收入 / 经调整净利润 / EPS，KPI 和 BBG FY1 比，空间旁的一致目标价用 BBG 港元目标价）、全球股市（KPI、修正榜、板块表、排名表 PE FY1 = 股价 ÷ BBG EPS（币种一致才换）/ EPS 1M / 利润与收入增速 / 新增「预测」来源列、业绩日历修正列、个股拆解 PE / 修正 / 增速 / 目标价 / EPS）、预期修正页、催化剂页、配对页「两只对比」（EPS 修正差 KPI 和文字结论用 BBG 1 个月，表里先列 BBG 修正 / 增速 / 家数；3 个月修正差历史图和历史分位用 BBG 5 年月度历史）、修正广度页月度历史（「自选股（BBG）」「全球股市（BBG）」两组排前、默认；iFinD 港股自选改名「港股自选（iFinD）」保留，A 股科技仍 iFinD）。**5 年月度历史模板（一次性，2026-12-22 做）**：`python3 -I scripts/bbg_hist_template.py 输出.xlsx` → /mnt/project-files/bbg/BBG历史EPS模板_一次性.xlsx；名单 = universe 去掉 A 股（225 家），港股一律用港股代码（700 HK，EPS 每港股，避开 ADS 换股比例），每行 = 公司 × 绝对财年（FY2022–2028）× 字段（BEST_EPS，惯用口径 GAAP 的另加 BEST_EPS_GAAP），BDH 月度横向两行（日期 / 数值），币种覆盖 = 财报货币；每个财年只拉前 3 年 12 月末到当年 12 月末（不早于 2021-11），约 4.5 万个点，分 5 页逐页刷；「测试」页先试 3 个公式。用户刷完另存 BBG_HIST_YYYYMMDD.xlsx 放 `/mnt/project-files/bbg/hist/`（不要放 raw/），`python3 -I scripts/bbg_hist.py 文件` → 明文 eps_hist.csv（asof,code,fy,field,eps,ccy，同 pe_band_eps.csv 口径）只在项目文件夹 + 密文 data/bbg/eps_hist.enc.json；PE band 已在浏览器里换成它（见 score.html 行「PE band 换 BBG」）。bbg_hist.py 同时算好**派生结果**加密成 data/bbg/hist_derived.enc.json（pairs：各股每月 3 个月 EPS 修正；breadth：两组月度净广度，结构同 rev_breadth.json monthly；财年 = 各月末 FY1，fy0 = 第一个「期末 + 75 天」没过的财年，财年结束月取模板「公司」页；惯用口径；前后值 ≤0 不算，配对图 |修正| >100% 不画），配对页 / 修正广度页解锁后在浏览器替换（bbg.js `ZZBBG.hist()`）。**首份历史（2026-12-22 拉回）**：225 家全有，40,593 点，2021-11～2026-11 月末，0 格出错；空的只有新上市公司的早年财年、1588 缺 2027–28、6657 缺 2028；最新月末与当周快照同财年 563 / 664 对差 <5%（其余基本是快照用 ADR、历史用港股的换股比例）；拆股已复权。与 iFinD 月末快照比（每港股）：腾讯 1.05、美团 1.10、快手 1.11，阿里 0.69、网易 / 百度 / 汽车之家 0.77、新东方 0.44、宝尊 0.52、B站 1.59。BBG 历史是一次性的，之后靠每周快照往后接：**每周跑完 bbg.py 后再跑 `python3 -I scripts/bbg_hist.py`（不带参数 = hist/ 里最新的 BBG_HIST）**，只接历史最后一个月之后的月份，同月多份取日期最晚的，asof = 快照日期（月中即本月至今）；快照 BBG 代码与历史相同的直接接，ADR 代码的用快照「1个月前」页对历史最后月末求整数换股比例（中位数 ±8%、币种相同），换不上的不接（12-22：GDS、微博），日志列出。然后提交 data/bbg/。**换不了的**：自选股和全球股市打分（用户定不动；因子在 Actions 算）（配对页 PE 溢价、空头候选估值、观点跟踪 pe / pe_z 12-23 已换）、空头候选「预期下修」（Actions 截面百分位）、修正广度页「当前」和每日走势（Yahoo；BBG 每周快照攒够再加）、首页象限（基于综合分）、观点跟踪（另一线程负责）。Yahoo 和 BBG 有约 10 家美股口径不同（Yahoo 像 GAAP：TTWO、TEAM、SNAP、LYFT、DASH），切换后这些的 PE / 增速会明显变 |
| southbound.html | southbound_module.json | 东方财富数据中心、港交所披露易 |
| ccass.html | ccass.json | 港交所 CCASS |
| hkshort.html 港股卖空 | hk_short.json；mkt/hk_short_*.csv、sfc_short_*.csv | 每日：港交所《市场报价》dYYMMDDe.htm 的卖空成交日报（文件约 20MB，只用 Range 取最后 1.5MB）；全市场比例 = 指定证券（不含 ETP）卖空额 ÷ 主板成交额。港交所只保留约 2 个月日报，更早的逐日积累。每周：证监会淡仓申报汇总 CSV（约晚一周）。逐日只存自选股、行业（hk_universe 行业）和全市场；名单可在 config.yaml `hk_short.extra` 加 |
| squeeze.html 空头拥挤 | squeeze.json；mkt/finra_si.csv | 2026-12-17 加，研究看板，不进打分。港股：证监会淡仓 ÷ **实际流通股**（2026-12-18 改，见下方「实际流通股」）、1 年分位、4 周变化、回补天数、20 日卖空比例（复用 hk_short.json / sfc_short_stock.csv）。美股（ADR 和只在美国上市的）：FINRA `api.finra.org/data/group/otcMarket/name/consolidatedShortInterest`（免登录，POST；按 symbolCode 的 domainFilters + settlementDate GREATER 过滤，**不能排序**，否则 400），每月两次、约晚两周，缓存 mkt/finra_si.csv；占流通股用 Yahoo sharesShort / shortPercentOfFloat 反推流通股。空头拥挤分 = 港 / 美各自池内百分位加权、取较高一边；逼空风险（高 / 中 / 低）= 拥挤分 ≥70 + 触发条件个数（价格转强、淡仓 / 空头回补、港股通增持、两周内业绩），规则经验设定、无回测。**借券利用率 / 费率没有接入**：盈透公开借券 FTP（ftp3.interactivebrokers.com）和 iborrowdesk 从 GitHub Actions 都连不上，港交所 / 证监会不公布借券数据；用户有券商或 Markit 数据再接。空头候选页（shorts.html）会链接到 squeeze.html#代码 |
| margin.html 融资融券 | margin.json | 东方财富数据中心（RPTA_RZRQ_LSHJ 合计、LSDB 分市场、RPTA_WEB_RZRQ_GGMX 个股、RPTA_WEB_BKJYMX 概念）。行业 = 申万一级，用个股明细按 funds/sw1_map.json 汇总。个股名单用 `earnings_calendar.a_tech`。深交所官网对 GitHub 连接被重置，上交所官网可用但只有沪市，所以统一用东方财富 |
| crowding.html | crowding.json、market_crowding.json | A 股用 iFinD 申万一级（官网备用）；港股和美股用 Yahoo |
| etf.html | etf.json、etf_cn.json | 港美用 Yahoo；A 股 ETF 份额、国家队、融资余额用 iFinD |
| 13f.html / funds.html | 13f.json、funds.json | 13f.info（SEC 对 GitHub 返回 403）；天天基金（akshare）；申万成分 |
| verify.html | verify.json、ic_track.json | 历史回算 IC：新旧打分并排（五分组、多空累计、不重叠 IC、前后半年）。**实盘滚动 IC（2026-12-18 加）**：`scripts/ic_track.py` 每次全量运行重算 factors_history.csv 里全部因子、层分、合成分（合成 / 层从 config `ic_track.start` 默认 2026-12-16 起算）与之后 5 / 20 日相对收益（减当日池平均）的 Spearman IC；当日 ≥8 只有值才算；t 按重叠调整（×√(n/h)）；另列不重叠 20 日、按信号月份的月度 IC、预期方向是否一致（期数 ≥10 才判断）；Yahoo vs iFinD（EPS 30 / 90 天修正、下一财年收入增速）只在两家都有值的样本上比排名相关、方向一致率和 IC。门槛：预期层 20 日 IC 满 40 期才"可下结论"，按交易日推算约 2027-03 |
| calendar.html | calendar.json、earnings_dates.json、macro_events.json | Alpha派业绩日；规则推算解禁、季检等。宏观事件页面端合并：美联储议息（官网）、BEA（GDP / PCE / 贸易，官网 ICS）、统计局年度发布日程（官网，requests 握手失败所以用 curl_cffi；下一年日程 12 月底才公布，公布前按上一年同月推算并标"推算"）、LPR 每月 20 日推算。**BLS 网站拒绝程序访问，CPI / 非农 / PPI 日期手动维护在 config.yaml `macro_calendar.bls`，每年 10 月左右 BLS 公布下一年日程后要补一次** |
| earnings.html 业绩日历 | earnings_calendar.json、earnings_history.json | 自选股 + A 股科技（config.yaml `earnings_calendar`）；状态分确定 / 预约 / 预测，预测必须标注。**港股历史业绩日以港交所公告为准（2026-12-23）**：earnings_cal.py 用 mkt/hk_ann.json 的「季度 / 中期 / 末期業績」公告核对近半年的记录，不一致就更正（只改已有记录，不新增）；起因是 Alpha派 会议通告曾把落款日期当成业绩日（美团 3Q26 记成 11-17，实际 11-27），modules.py 已改为从通告次日起找日期。**用户要求每周一更新一次**（`run_weekday`），其他运行跳过；要立刻重算，手动触发时带 `-f inputs[earnings_refresh]=1` |
| pairs.html 配对与相对价值 | pairs.json | 2026-12-17 加（用户：多空视角看 A 对 B）。只用已有数据：价格比 = 周线收盘比（PE band 股价近 5 年，没有 PE band 的用日线合成、只有近 2 年），港美混配不换汇；PE 溢价 = 下一年 PE（同 PE band 口径）A÷B−1；EPS 修正差 = pe_band_eps.csv 同一财年月末快照 3 个月修正 A−B（只有港股一手，美股中概只看 Yahoo 当前 30/90 天）；另有 120 日相关、beta、近 3 年周线 AR(1) 回归半衰期、滚动 60 日相关。分位 = 近 5 年周度历史位置。常用配对名单在 config.yaml `pairs`，页面上也能任选两只，链接 `pairs.html#A~B`。只描述位置，不给多空结论，不进打分 |
| shorts.html 空头候选 | short_candidates.json | 2026-12-17 加（用户同意做空头筛选，和首页象限并列；首页象限右侧有「空头候选」前 5 卡片）。研究看板，**不改综合分，未回测**。五个维度各 0–100（越高越值得研究做空），权重在 config.yaml `short_screen`（预期下修 30 / 估值偏高 20 / 空头加仓 15 / 内部人减持 15 / 股本供给 20）：预期下修 = Yahoo EPS 30 天、广度、90 天修正的截面百分位（覆盖 <5 家不计）；估值偏高 = PE band 5 年 z（无则 PE 相对 5 年均值）+ PE 相对同板块；空头加仓 = 港股淡仓 4 周变化 + 卖空比例 5 日较 60 日，美股空头月变化；内部人减持 = 港交所权益披露里董事 / 大股东（不含机构）90 天净卖出天数 ×15（最多 60）+ 持股比例降 ≥0.2pp 加 30 / ≥0.5pp 加 60，同日同股数一买一卖当关联主体转移剔除，美股无数据不计；股本供给 = 解禁 30 天内 100 / 90 天内 70，披露易近 180 天配售 / 可转债 / 供股 / 权证（14 天内算一次）1 次 60、2 次以上 100。百分位维度缺数据按 50，规则维度无事件为 0。逼空风险（港股淡仓占市值 + 回补天数，美股沽空占流通股）只作提示和象限纵轴；完整借券指标链接 squeeze.html#代码。日均成交额 <3000 万港元标「流动性不足」，不进象限 |
| catalyst.html 催化剂与预期差 | catalysts.json（**业绩前检查表** 2026-12-18 加：每行 `mine` = 我的模型当期（4Q26 → 模型同名列，FY26 → 2026，1H 不比）vs Yahoo 0q，比同比增速差 pp，去年同期 EPS 与 Yahoo yearAgoEps 差 ≤10% 才比绝对值；`pos` = squeeze.json 空头拥挤 / 淡仓、latest.json 综合分；`pre` = 看点 [文字, up/dn/warn, 类别]，类别：预期差 / 预期动量 / 历史 / 定价与持仓，阈值写在页面口径说明；行业跟踪信号在浏览器用 vault.js 解密后并入，不进 JSON）；mkt/catalyst_hist.json（历次 EPS 意外逐次累积）、mkt/catalyst_yahoo.json（Yahoo 失败时沿用上次） | 2026-12-17 加，研究看板、不参与打分。每只自选股：下次业绩（earnings_calendar.json）；本季一致预期 = Yahoo 0q 的 EPS / 收入、同比、7/30/90 天修正（有 ADR 的港股用 ADR，config consensus_code；正负号变化时修正不给）；历次意外 = Yahoo get_earnings_dates 经调整 EPS（只到近 3 年，只有 EPS 没有收入），Alpha派 业绩日补日期；股价反应 = 主上市地 data/prices 收盘，业绩日前一交易日 → 业绩日后第一个交易日（两日窗口），相对 = 减基准（config benchmark），另算前 20 日 / 后 20 日；期权 = 美国上市代码、75 天内有业绩、到期日在业绩后 21 天内的平值跨式 ÷ 股价；提示规则写在页面口径说明；其他事件 = calendar.json（未来 120 天）、hk_events.json（回购、增减持、配售）、config.yaml `catalysts.manual`（产品发布等手动加）。Yahoo 对网易云音乐、赤子城、京东健康、阿里健康、东方甄选、心动、儒意、阅文、猫眼、智谱、MiniMax、商汤、优必选、极智嘉等港股没有季度预期和意外，只显示日期和事件 |
| pead.html 业绩事件研究 | event_study.json | **2026-12-20 加**（用户选 HF PM 建议第 1 项）。研究看板，不参与打分。自选股近 5 年业绩日（Yahoo 意外 mkt/catalyst_hist.json + Alpha派 日期）；第 0 天 = 业绩日前最后交易日收盘，第 1 天 = 业绩日后第一个交易日（= 催化剂页 2 日反应），算第 1/5/20 天相对基准超额和漂移 1→20（PEAD）；分组：EPS 意外 ±2%、第 1 天反应 ±2%、意外 × 反应，全部 / 港股 / 美股；t 值把各次当独立样本。**期权隐含**：美国上市代码，业绩前后各一期到期用期限结构法（事件方差 = (σ后² − σ前²) × T后，预期波动 = √(2/π)·√方差，σ 由平值中间价 BS 反推，r=4%；推算日期前后各留 14 天），否则业绩后 21 天内到期用跨式；对比历次第 1 天绝对涨跌，≥1.2 倍偏贵、≤0.8 倍偏便宜（历史 ≥4 次）。算出的隐含写回 catalysts.json（只补原来没有的行，检查表提示阈值仍 1.3 / 0.7）。价格 Yahoo 5 年复权日线，失败用 data/prices（2 年）。**首批结果（本地 2 年样本，213 次）**：超预期 / 不及预期后 1→20 漂移都不显著（|t|<1.5），没有明显 PEAD |
| breadth.html 预期修正广度 | rev_breadth.json；mkt/rev_breadth_eps.csv、mkt/rev_breadth_daily.csv | **2026-12-20 加**（用户选 HF PM 建议第 2 项）。研究看板，不参与打分。净广度 = (上调家数 − 下调家数) ÷ 有数家数，门槛 ±0.5%。①当前（Yahoo，自选股 47 + 全球股市 165）：FY1 EPS 30 天修正 vs 之前两个月（30→90 天前折月率；Yahoo 只有 0/7/30/90 天四个点），券商人次 up/down30，覆盖 <3 家不计；按大组 / 细分；拐点 = 之前 ≤−20 且现在 ≥0（转向上修，反之转向下修）或变化 ≥30。每天存档 mkt/rev_breadth_daily.csv，满 5 天画走势。②月度历史（iFinD，港股自选一手港股 + A 股科技）：月末一致预期 FY1（同 consensus_ifind.fiscal_years），同财年比上月末，最后一列本月至今；港股先复用 pe_band_eps.csv，缺的点单次最多 160 次调用补（首次约两次运行补完）；拐点按 3 个月均值。少于 3 家的月份 / 细分不计 |
| private.html Alpha派 | intel.json | Alpha派 Open API |
| us.html 全球股市 | us.json、us/detail/<代码>.json、us/extra.json、us/peband/<代码>.json；us/consensus_cache.json、us/consensus_history.csv、us/factors_history.csv、us/earnings_dates.json、us/options_cache.json、us/iv_history.csv、us/peband_meta.json | **2026-12-20 加**（用户：美股（不含中概）和 A/H 分开；当天把导航名「美股」改成「全球股市」）。名单 = 用户 Coverage Tracker 的 Dashboard US 工作表（只取代码 / 名称 / 描述 / 5 年均 PE，VA 估值数字不入库），去重后 165 只，含台 / 韩 / 日产业链（.TW / .KS / .T）。`layer` = 用户表三大类，`sector` = 助手拆的 18 个细分组，`us.groups` = 6 个大组（板块地图 / 轮动表用）。代码修正：F → FN（表里数据是福特）；2330_TW → TSM；去掉 SEMR、UDMY。打分：同 config factors / weights / signal，只在本池内百分位；资金面只有 Yahoo 沽空，台韩日按 50；基准 SOXX / IGV / QQQ / 当地指数；ADR 的 Yahoo 一致预期多为每 ADR 美元口径，us.py 按 PE 是否落在 2–200 倍自动识别。**业绩日期只放已公布的**（用户 12-20：和 A/H 一样）：Alpha派 公告列表（美国上市代码近 45 天，标题匹配 modules.ANN_PAT，只用列表接口、不下载正文；每股 2 天查一次，单次最多 140 次；用户 12-20 同意为此用 Alpha派）> Yahoo `isEarningsDateEstimate=False`（get_consensus 存为 `earn_confirmed`）；估计日期不放，A/H 仍按规则 6。**PE band**：pe_band.us_band（已披露财年实际 EPS 四季相加 + 未披露两年 Yahoo 一致预期，往年有前视），每 6 天全量重算。**期权**：美国上市代码，≥20 天最近到期的平值 IV、put/call（成交 / 持仓），业绩隐含波动（75 天内已公布业绩、到期在业绩后 21 天内的跨式）；IV 每天存档，满 20 天出分位。**13F**：读 13f_stocks.json（知名机构，不是全市场），持有家数变化、持股变化、主要持有人。页面：大类切换、KPI、板块地图（squarified treemap，`ZZ.treemap`，面积 = 市值、颜色 = 1/5/20/60 日 / 年初至今涨跌，大组标题为市值加权涨跌）、板块轮动热力表（大组 × 时间段中位数，点开细分）、业绩日历（60 天内已公布）、综合分 × 拥挤度象限、EPS 修正前 10、排名表（含 PE 分位、IV、13F 家数）、个股拆解（走势、相对基准、因子、PE band、期权、13F）。首页搜索框也搜，进 us.html#代码。**市值字段** `mcap_usd_b` 单位是十亿美元，页面显示亿美元要 ×10（12-20 出过一次显示小 10 倍的错）。还没做：首页全球股市卡片 |
| internet.html 互联网 | internet.json | 2026-12-16 加。游戏版号：新闻出版署（国产每月一页；进口每年一页、按批准时间归月），缓存 mkt/nppa.json；公司归属按出版 / 运营单位关键词，名单在 config.yaml `internet.game_companies`。iOS 中国游戏畅销榜：苹果 iTunes RSS（只给前 100），每天一份存 mkt/ios_grossing.csv，走势逐日积累。统计局：网上零售（只有累计）、服务零售、快递量与收入、通讯器材零售、移动流量、电信收入、5G 用户、软件业务收入 |
| events.html 公司事件 | hk_events.json | 2026-12-16 加，只覆盖自选股中的港股。公告：披露易 titleSearchServlet 按股票查（stockId 来自 activestock_sehk_c.json），缓存 mkt/hk_ann.json。回购：解析"翌日披露报表"PDF 的购回报告，缓存 mkt/hk_buyback.csv，每次最多解析 `hk_events.pdf_per_run` 份；美元 / 人民币回购按固定汇率折港元。权益披露：di.hkex.com.hk NSAllFormList，缓存 mkt/hk_di.json；投行、资管等"机构"申报默认隐藏。申报人和公告标题都过 `MASK`（与 CCASS 同一规则） |
| risk.html 恐慌与风险 | macro.json | 恐慌温度（中美各自指标三年分位的平均）、中国下跌压力（`pressure`，与恐慌温度并列展示，不替代；首页仍只用恐慌温度）、风险闸门（规则写在页面上）。VIX/VXN/MOVE/VXFXI/美元/人民币用 Yahoo；50ETF QVIX 用 akshare；信用利差用 FRED（API），取不到时用 IEF÷HYG 代理 |
| macro.html 中美宏观 | macro.json | 美国：FRED 优先；FRED 对 GitHub 经常超时，自动改用财政部收益率曲线、BLS（CPI/就业）、纽约联储（EFFR、逆回购）、财政部 DTS（TGA），并缓存到 data/mkt/macro_us_cache.json。中国：国家统计局官网优先（akshare `macro_china_nbs_nation`，路径写在 macro.py 的 `NBS_JOBS`）：社零、工业增加值、服务业生产指数、固投、房地产投资与销售、进出口、调查失业率、M1/M2；统计局新站常晚一个月，东方财富只补口径一致的最新月（`merge_src` 中位差 >0.3 不续接）。PMI、CPI、PPI、信贷、中美国债收益率仍是东方财富（akshare），两融用 data/margin.json（东方财富全市场合计）。表格有“来源”列。**及时性（2026-12-18 核对）**：统计局、东方财富各项都在官方发布当天或次日更新到最新月；统计局数据库的**进出口**约晚两周，且 2026 年出口同比与海关公布值不一致（如 10 月 37.9 vs 35.2），所以进出口 / 贸易顺差改为**海关公布值（东方财富 RPT_ECONOMY_CUSTOMS）为主**；**社融**：商务部表（akshare macro_china_social_financing）2026-04 后停更，改从人民银行官网「金融统计数据报告」（pbc.gov.cn …/116219/116225/）解析存量、存量同比、当年累计增量，当月增量 = 累计差（只到 0.01 万亿，误差约 ±100 亿），缓存 mkt/pbc_sf.json，2026-04 及以前仍用商务部数；另加「社融存量同比」（2025-10 起逐月积累）。用户没有 iFinD EDB 权限，不用 EDB |
| ai.html AI 行业 | ai_industry.json、ai_capex_hist.json、semi.json、ai_heat.json | **半导体景气**（2026-12-16 加）：台湾月营收用证交所 / 柜买中心 OpenAPI（只给最新月），历史用 FinMind 免费接口回补，缓存 mkt/tw_revenue.csv，名单在 config.yaml `tw_revenue`；MOPS 官网对 GitHub 超时。统计局集成电路、手机、电脑、光电子、基站、机器人产量和电子行业增加值 / 出口交货值。**AI 模型热度**：OpenRouter 排行页（解析页面里的无障碍文字表：本月前 10 模型、周度厂商份额，份额历史逐周积累在 mkt/openrouter_share.csv；不是官方接口，页面改版会失效）；Hugging Face API 各机构前 50 模型 30 天下载量（mkt/hf_downloads.csv 逐日）。行情部分：Yahoo 行情与季度现金流。名单在 config.yaml `ai_industry`（不写就用 macro.py 里的默认名单）。资本开支只列美国五家（腾讯/阿里/百度 Yahoo 没有季度现金流）；Yahoo 只给最近 5 个季度，历史在 ai_capex_hist.json 里逐季累积 |

**下一年 PE 全站统一口径（2026-12-23 用户：「统一估值口径」；下面和上表里旧的说法以这段为准）**：`assets/peband_bbg.js` 是下一年 PE、5 年均值、σ、分位的**唯一来源**（`ZZPB.watch()` 自选股、`ZZPB.us()` 全球股市，页面用 `ZZPB.onReady(哪个, 重画函数)`），个股页、全球股市（排名表 / 板块中位数 / 个股）、配对页、空头候选（含首页前 5，重算在 `assets/shorts_val.js`）、观点跟踪（pe / pe_z 规则）都读它；**新页面要用 PE 也从这里取，不要另算**。
- 口径：现价（latest.json / us.json）÷ BBG 下一财年 EPS（惯用口径），近 5 年月末 + 每周快照，无前视。**一只股票只用一家**：BBG 有当前 EPS 就整只用 BBG（不足 52 周只给当前 PE、不给 band；亏损不给 PE），没有 BBG 或口径对不上才整只退回 iFinD / Yahoo 并标来源。和原口径差 2.2 倍以上时再和 BBG 自己给的 PE 比，对得上就用（如 TEAM）。
- EPS 文件 `data/bbg/pe_eps.enc.json`（密文，每个快照只留下一财年一个值，约 0.3MB），由 `scripts/bbg_hist.py` 生成；eps_hist.enc.json 页面不再读，只作存档。每周流程不变：bbg.py → bbg_hist.py → 提交 data/bbg/。微博、万国的 ADS 比例写在 bbg_hist.py `ADS`。全球股市股价合并文件 `data/us/peband_px.json` 由 us_extra.py 生成。
- **没有把 BBG 数字明文公开**：全部在浏览器里解密后算。所以 pe_band.json、pairs.json、short_candidates.json 里的 PE 仍是 iFinD / Yahoo 退回值，Python 脚本里不要拿它们当统一口径。改 short_candidates.py 估值算法要同步改 shorts_val.js（空头候选里覆盖 <5 家的不做同板块比较）。
- **打分（综合分）里的两个 PE 因子仍用 Yahoo**，没动；首页象限也因此不变。
- 观点草稿的目标价：EPS 和历史倍数都改用这一套（基准 = 近 3 年中位数，牛 = max(80 分位, 当前) × EPS +10%，熊 = min(20 分位, 当前) × EPS −15%，倍数上限 2 倍当前 PE）；腾讯不是机械算的，没改；存储三家和覆盖 <5 家的仍不给。
- vault.js 同时解多个文件时只推导一次钥匙（首页观点提醒从约 7 秒降到 2 秒内）。

**实际流通股（2026-12-18 用户要求，所有"占比"都按它）**：`scripts/free_float.py` → data/free_float.json（float_sh、ratio、src、note），缓存 mkt/yf_float.json（Yahoo 每 7 天刷新）。一手港股 = min（① CCASS 当日全部持股 − 中国结算 A00005 H 股全流通户口；② Yahoo floatShares，仅当 ≤ H 股已发行 × 1.05，A+H 公司的 Yahoo 数含 A 股不用）；有 ADR 的公司港美可互换，只用 ②。用到的地方：空头拥挤淡仓占比、空头候选逼空提示（淡仓占流通市值）、打分资金面港股通 5 / 20 日变化与拥挤度「南向加仓」（港股通持股股数 ÷ 流通股，历史用当前流通股折算）、小市值门槛（流通股 × 股价，latest.json `fmcap_hkd_b`；`mcap_hkd_b` 仍是总市值）。港股通页面、CCASS 页面展示的持股比例仍是交易所口径（占已发行股本）。局限：基石 / Pre-IPO 禁售股若已存入 CCASS 且 Yahoo 未剔除仍算流通；大股东借出股票时淡仓占比偏高（如阿里健康）。

**已知限制**：
- 东方财富 push2 接口对 GitHub IP 不通。
- **Alpha派 没有可用的日历接口（2026-12-20 探针，0 研值）**：calendar / event / roadshow / earnings 等路径 404；`/alpha/open-api/v1/meeting/list`、`meeting/schedule/list`、`meeting/calendar/list`、`meeting/preview/list`、`summary/schedule/list` 存在但返回 401001「暂无接口调用权限，请联系管理员配置」（要 Alpha派 开通）；MCP（/alpha/mcp）17 个工具也没有日历。美股公告 `announcement/list` 代码格式是 `XXX.US`，内容只有 SEC 8-K / 10-Q / 10-K / 6-K，基本没有业绩日期通知。用户开通 meeting 日程接口后再接。 **2026-12-21 再探（0 研值）**：网关按 key 的接口白名单放行，白名单外的路径一律返回 401001（连 `report/不存在的路径` 也是），所以猜不出真实接口名；「Alpha派数据库」（蓝宝书 / 机构热议 / 日程 / 财务日历）在 `/alpha/open-api/v1/data/*`，`meeting/*` 是会议日程，现有 key 都没开。接口目录 `/swagger-resources` 公开但各服务文档都 404。要用得请 Alpha派 对接人开通 data/* 并给接口文档和研值价格。MCP 现有 17 个工具（问答、recall-knowledge 检索、搜图表、业绩点评、一页纸、可比公司等），没有数据库类工具。
- iFinD 业绩日期：`ths_regular_report_actual_dd_stock`（参数报告期如 2026-09-30）只有 A 股有值；问财"定期报告预计披露日期 YYYYMMDD"给 A 股预约披露日；港股、美股基本为空。港美业绩日只能靠 Alpha派 公告 / 业绩会，没有就推算。
- FRED（fred.stlouisfed.org）CSV 对 GitHub Actions 基本超时。用户已在 GitHub Secrets 加了 `FRED_API_KEY`（2026-12-15），macro.py 走官方 API（api.stlouisfed.org），28 个序列都能取到；API 失败时才退回 CSV 和备用源。日志只打印取到几个序列，不打印 URL（URL 里有 key）。单位注意：WALCL、WTREGEN 是百万美元，RRPONTSYD 是十亿美元。
- akshare 接口会改名（如 bond_zh_us_rate → bond_zh_us_yield_em），macro.py 用 `ak_call` 按新旧名依次尝试；数据源停更超过约 4 个月的月度指标不显示，停更超过 10 天的恐慌指标不计入温度。
- Yahoo 没有 ^HSTECH，用 3033.HK 代替。
- **中国恐慌温度 vs 下跌压力（2026-12-22）**：改版前先按事先定的标准回测（脚本在分支 `claude/project-thread-86q930` 的 `scripts/probe/cn_fear_backtest.py`，2021-07 起）。新版（下行波动 + 52 周回撤 + 两融 20 日变化，各一份；CNH 20 日涨幅占 10%）在大跌命中、大涨误报上全面更好，但"温度 ≥70 减 ≤30 后 60 日涨跌"5.6 vs 旧版 11.4，按规则不通过。所以恐慌温度保持旧算法（逆向参考），新版以"下跌压力"并列展示（看当下是否在跌；含回撤，与跌幅有重叠）。不要为了贴合某次行情改权重。
- 港股卖空占比（hk_short_ind.csv 汇总）历史不足一年，只在下跌压力区展示，攒满约 252 个交易日后再考虑计入。QVIX（optbbs 所有品种）2026-11-18 起停更，暂无替代源。
- 港交所 ASHTMAIN.HTM（update.py 打分用的沽空）只在收盘后有内容；卖空页改用每日《市场报价》存档，含个股成交额，可回补约 2 个月。
- 用户偏好：宏观数据先用官方网站，非官方源可改用同花顺 iFinD。iFinD 经济数据库接口 `edb_service` 用手册示例指标 ID 测试返回 errorcode -4318（2026-12-16），可能账号没开 EDB 接口权限；EDB 指标 ID 只能在超级命令「工具 → EDB 指标ID 查询」里查，没有搜索接口。
- 统计局旧接口 easyquery.htm 对 GitHub 返回非 JSON，只能走 akshare 的新站接口（需要 akshare ≥ 1.20）。
- **口径陷阱（2026-12-16 数据核对时发现并已修）**：
  - iFinD `ths_margin_trading_balance_index` 是指数**成分股**口径（深证成指只含 500 只），不能当全市场融资余额；全市场一律用 margin.json。
  - 申万一级成交额：iFinD 返回元，申万官网返回亿元，a_sw1.csv 里会混在一起；`market_ext.sw_amount_yi` 按量级逐行统一成亿元。
  - CCASS 里中国结算有三个户口：A00003 沪港通、A00004 深港通才是港股通；A00005 是 H 股全流通（内资股东转 H 股），单列为"H股全流通"，不能算进港股通。
  - 东方财富南向成交额（RPT_MUTUAL_DEAL_HISTORY）单位是港元，与港交所每日统计逐笔一致，页面写"亿港元"。
  - 东方财富个股港股通持股会停更（如 0777 网龙停在 2026-03），modules.py 遇到停更改用港交所数据。
  - 港股 7700–7799 是单只股票杠杆/反向产品，卖空排行要排除（`is_etp`）。
- **核对方法**：本环境连不上东方财富、港交所等，独立信源核对放在分支上跑临时 workflow（push 触发，结果提交回分支；artifact 下载被代理拦截）。可用的独立源：腾讯行情 qt.gtimg.cn、港交所 data_tab_daily / mutualmarket_c.aspx?t=hk、上交所（akshare stock_margin_sse、fund_etf_scale_sse、stock_deal_daily_sse）、深交所 ETF 份额（fund_etf_scale_szse）、Nasdaq 目标价 API、财政部收益率、纽约联储 EFFR、Cboe VIX/VXN CSV、中债 bond_china_yield。
- iFinD 已试过、取不到的数据：港股市场宽度、港股通指标、基金前十大持仓的指标名。用户如果从"超级命令"里查到指标名，可以再试。

## 4. 前端约定

- **访问口令门（2026-12-18 用户要求）**：每个页面 `<head>` 最前面有 `<script src="assets/gate.js"></script>` 和 `noindex` meta，**新页面必须照加**。口令与行业跟踪相同（用它解开 data/industry_db/vault.json 的私钥来校验，不存口令本身；rekey 换口令后网站口令一起变）。通过后存 sessionStorage，勾「记住本设备」存 localStorage（键 `zzv_pw`，与 vault.js 共用，行业跟踪自动解锁）；右下角「锁定」清除。行业跟踪不再单独要口令（用户 12-18：只要一个进站口令），vault.js 直接用进站时存的口令解密。**局限**：纯前端，仓库和 data/*.json 仍公开可读，只挡随手打开的人；只有 industry_db 是真加密。
- 公共代码在 `assets/site.js`（命名空间 `ZZ`）和 `assets/site.css`。新页面一律复用它们，不另写一套。`score.html` 是早期页面，还有自己的样式。
- **配色**：主色暗红 `#800000`，红涨绿跌（绿 `#2f7d55`），其余用黑灰。不要做成"AI 感"很重的花哨样式。
- **表格**：默认显示 10 行，用 `moreBtn` 展开更多。
- **图表组件**：
  - `ZZ.chart` 折线图，`ZZ.bars` 条形图，`ZZ.table` 表格。
  - `ZZ.heatmap` 热力图：`wrapHead` 让表头换行，`cellW` 设列宽，`limit` 设默认行数。列太多会看着晕，按日的数据先用 `ZZ.bucket` 合并成周。
  - `ZZ.quadrant` 象限图：点会自动加名字，放不下的靠悬停看。刻度标两端和分界线。首页象限按实际分数收紧到整 10（不固定 0–100），避免空白。
  - 首页板块热力图（`ZZ.tiles` rows）宽屏 ≥1100px 自动分两栏，手机单栏。
  - `ZZ.tiles` 色块图：`rows:true` 时每组一行。
  - `ZZ.spark` 迷你柱图。
- **class 名 `.it` 已被别处占用（带粗左边框）**，新组件别用它（个股搜索曾因此出现框线，已改 `.zsi`）。
- **合并页 = 页内标签（2026-12-23 起，用户同意「合并、不删内容」）**：公共组件 `ZZ.tabs`（site.js），地址写法 `页面.html#标签/股票代码`。每个标签的 HTML 放在 `<div class="tabp" id="tab-<id>">`，id 加前缀防重名（如 `sc-`、`sq-`、`hs-`），JS 单独一个文件放 `assets/`（不要建子目录，cf_deploy 只扫 assets/*.js）。页首放 3 句以内结论（各标签的 `line()`），口径说明用 `<details class="method">` 默认折叠。**旧网址保留成只有跳转的小页面**（带着 # 后面的代码跳，不含内容所以不加 gate.js），不要删。
  - 已完成：**做空 short.html** = 空头候选（assets/short_candidates.js，原 shorts.html）+ 空头拥挤（short_squeeze.js，原 squeeze.html）+ 港股卖空（short_market.js，原 hkshort.html）；三个标签共用选中的股票。上表里 shorts / squeeze / hkshort 三行的口径不变，只是位置换了。
  - 待用户看过「做空」页后再做：个股（打分、全球股市、观点、配对、做空）；预期与业绩 =（修正 + 广度）、（催化剂与预期差 + 事件研究）、（业绩日历 + 解禁 + 公司事件）；资金 =（港股通 + CCASS）、（两融 + ETF）、（13F + 基金）、拥挤度；宏观行业 =（恐慌与风险 + 中美宏观）、AI、互联网；其他 = Alpha派、信号验证。菜单 10 项 → 6 项。用户所有页面都看，**内容一个都不能少，数据和计算不动**。
- **悬停提示**统一用 `showTip` / `hideTip`。不要再起名叫 `tip`，曾经和折线图的变量重名，导致所有悬停失效。

## 5. 打分（自选股）

2026-12-16 用户确认后换成新方案（scheme v2），依据见 verify.html 的新旧对比。

- **截面百分位**：每个因子先换算成股票池内的排名百分位（0–100，`dir` 定方向），层内按 `w` 加权。因子、权重都在 `config.yaml` 的 `factors.<层>` 里，没写进 config 的因子只展示不计分（参考项）。
- **综合分** = 预期 35% + 市场确认 45% + 资金面 20%（2026-12-16 用户把预期从 45% 降到 35%：iFinD 历史一致预期回测显示预期层 20 日 IC ≈ 0），再按拥挤度调整（拥挤度 100 扣 10，0 只加 5，超跌加分有意打折）。某层整层没数据按 50 分计（不再按其余层重新加权）；某层可用因子权重不到一半时，层分按可用比例向 50 收缩。**小盘低流动性（用户 2026-12-16 定）**：近 20 日日均成交额（港股 + ADR 合计，美元 × 7.8）低于 3000 万港元的，综合分向 50 收缩，系数 = 成交额 ÷ 3000 万（最低 0.3），象限纵轴同样收缩；市值（Yahoo marketCap，取不到时港股用港股通持股反推总股本）低于 50 亿港元的，市场确认层和拥挤度调整打 6 折。参数在 config.yaml `signal`。信号 ≥60 积极、≤40 谨慎；业绩发布前 7 天内（确定 / 预约日期）不给积极。
  - 预期：EPS 30 天修正 25、上调广度 20、下一财年利润增速 15（EPS FY1 vs FY0，默认经调整口径，个股可在 stocks 里写 `eps_basis: gaap`）、PE 相对 5 年均值 7.5、PE 相对同板块 7.5、收入增速 10、EPS 90 天修正 10、目标价空间 5（用户说目标价没啥用，权重放低）。**覆盖券商少于 5 家时，一致预期类因子全部不计分**（用户 2026-12-16 定；起因是网龙只有 2 家覆盖、一家券商上调就把它推到第 1）。
  - 市场确认：60 日相对强弱 25、中期动量（120 日剔除近 20 日）15、距 52 周高点 20、60 日低波动 20、趋势状态（均线 / 周线 / 突破 / 回撤四项规则分平均）20。MACD、KDJ、OBV 等只作参考。
  - 资金面：港股通 5 日 / 20 日各 17.5（用户认为港股通加仓仍是积极信号，只是降权）、证监会淡仓 4 周变化 35、每日卖空比例 30（数据满 60 天才计分）；美股：沽空占流通股 50、空头月变化 50。
  - 拥挤度：港股通 20 日加仓、RSI、布林 %B、5 日涨幅、拥挤度模块个股分，等权。
- **首页象限**（2026-12-16 用户选定）：横轴综合分，纵轴拥挤度（`yInvert`，越往上越不拥挤），分界线是股票池中位数，点的颜色 = 预期分（红高绿低，灰 = 覆盖不足）。黑圈 = 拥挤度 ≥70（用户选定：回测里固定 65 / 70 做分界都不如中位数稳，所以分界仍用中位数，只用黑圈标真正拥挤的）。右上"高分不拥挤"为重点关注。覆盖券商 <5 家或日均成交额 <3000 万港元的股票不画进象限、不参与中位数，名单列在图下（与回测口径一致，用户 2026-12-16 定）。依据：同一实盘化规则下比较了 7 种组合，只有它在不同门槛、前后半年都赚钱（年化 +13% ~ +25%）；凡含资金面层的组合都亏，资金面层 20 日 IC 只有 +0.02，之后可考虑再降权。旧的预期 × (市场 + 资金) 象限年化 -7% ~ -15%。
- **存档**：`scores_history.csv` 加了 `scheme` 列，新旧分数不比较；`factors_history.csv` 每天存全部因子原始值，攒两三个月后测预期层的 IC。
- **回测结论（2026-12-16）**：新方案（不含预期层）20 日 IC +0.088，旧方案 -0.064；但前半年约 -0.02、后半年 +0.20，效果偏向下半年风格，且因子是在同一段数据上挑的。趋势状态 IC 为负（-0.04），之后可考虑降权。港股通 20 日变化 IC -0.17，是最强的反向信号。
- **iFinD 一致预期（2026-12-16）**：打分仍用 Yahoo；`factors_history.csv` 每天另存 `ifd_eps_rev_30d / ifd_eps_rev_90d / ifd_n / ifd_rev_growth`（只一手港股，不计分）。两家 30 天修正方向只有 16/22 一致，攒 2–3 个月后和 Yahoo 版比 IC 再决定用哪个。
- **四象限多空回测（2026-12-16）**：用 iFinD 按历史截止日补了 36 只港股一年的一致预期（分支 claude/project-thread-6fawac 的 data/mkt/ifind_cons_hist.csv，脚本 scripts/ifind_cons_hist.py + workflow ifind-hist.yml），多第一象限空第三象限年化约 -18%（第三象限超跌反弹），综合分前 / 后 30% 多空约 +17%。象限只作展示，不当多空规则。
- **实盘化回测（2026-12-16，脚本未入库）**：剔除覆盖 <5 家、日均成交额 <3000 万港元；T 日收盘出信号，T+1 均价成交（无成交额数据，用 (高+低+收)/3 近似）；进场前 30% / 出场跌破中位、最少持 10 天、相对等权池跑输 15% 止损；港股成本 0.13% + 冲击 5–20bp，融券 1–6%/年；未剔除业绩前 3 天（历史业绩日不全），假设都可卖空。结果：综合分多空年化 +16%（反波动加权）/ +30%（等权），前半年约 0 至 +8%、后半年 +16%；多前 30% 对冲 3033 年化 +11%；象限多空 -7% 至 -14%（各种阈值都亏）。用前半年挑阈值、后半年检验：综合分 +7.6%，象限 +4.6%。
- **历史估值分位（2026-12-16 测过，用户决定先不做）**：用 pe_band.json 的周度前瞻 PE（当时还是未来 12 个月口径，12-17 已改为下一年 PE）算近 5 年分位（港股 29 只），20 日 IC -0.001（前半年 -0.06、后半年 +0.06）；加进预期层（权重 10 / 15）或替换 PE 相对 5 年均值，回测都没提升，象限多空反而变差。
- **Alpha派 关注度 / 情绪因子（2026-12-16～17 回测，结论：不加进打分）**：分支 claude/project-thread-x98yd9 的 scripts/ap_hist.py（workflow ap-hist.yml）取全部 47 只 2025-08 起的研报 / 点评 / 纪要列表，data/mkt/ap_hist.json；回测 scripts/ap_backtest.py。**列表接口不耗研值**（约 2000 次实测）。关注度 = 近 2 周条数 ÷ 前 12 周每 2 周均值（对数），剔除业绩类内容（标题含业绩 / 季报 / 1Q26 / results 等、业绩会）和业绩前 10 天至后 21 天的截面。首批 20 只 20 日 IC +0.13（控制价格因子后 +0.08），**扩到 47 只后降到 +0.04、控制动量 / 波动 / 距 52 周高点后 ≈0，新增 27 只和流动性池（35 只）都 ≈0，多空为负**：首批结果是小样本 + 挑变体造成的，不成立。情绪：①关键词法（标题 + 点评正文）≈0；②PaiPai 只读 4 周窗口资料打情绪分 / 变化分（scripts/ap_tone.py，20 只 × 3 个非业绩期时点，只存分数在 data/mkt/ap_tone.json，**花了 567 研值**，约 9.5 研值 / 次；研值是答完才扣，批量提交前查余额会超支，以后要逐个提交、等扣费后再提交），20 日 IC ≈+0.04、60 日为负，且与 60 日涨幅相关 0.3～0.8，基本是在复述股价走势，不可用。PaiPai 历史问答还可能有模型知道后来情况的前视偏差
- **权重与候选因子（2026-12-17，用户决定先不变）**：权重扫描 预期 30–50 / 市场确认 30–60 / 资金 0–20，IC 0.075–0.099，差异在噪音内，现行 35/45/20 不差，去掉资金面变差。候选因子 20 日 IC：20 日最大单日涨幅 -0.10（两半段、涨跌市都负）、60 日特质波动 -0.12（与低波动相关 0.87）、120 日 beta -0.24（42 期里 34 期跌市，是押大盘方向，不要加）、20 日反转 +0.04、成交放大 -0.04。前三个已作参考项展示并存进 factors_history（`max_ret_20d / idio_vol / beta_120`，不计分），攒数据后再看。
- **周线否决回测（2026-12-22，脚本未入库；建议不加进打分）**：2020 年末起、自选股 47 只，用市场确认层近似分（无预期 / 资金历史；趋势状态用均线近似）取前 30%、每 4 周调仓、T+1 收盘进、不计成本。年化 / 回撤：不否决 +2.0% / -52%；周线下降就剔除（留现金）+2.3% / -50%；跌破 30 周线就剔除 +0.7% / -49%；换下一名 +1.8%～+2.4%。全球股市 162 只：+31.7% / -37% → +30.3%～+30.9% / -32%～-35%。高分股里「保留 − 否决」4 周收益差不显著（|t|≤1.5）、各年正负不一。单看状态，自选股处于周线下降的之后 13 周相对池平均 -2.3%（t≈-2.1），4 周不显著。名单是现在的，有幸存者偏差。
- **下一步**：预期层攒够历史后测 IC；行业中性化；扩大股票池；按市场状态调权重（过拟合风险最大，放最后）。

## 6. 回滚

- 可视化升级之前的版本是 commit `48ac8a6`（2026-12-15）。
- 回滚方法：只把 `*.html` 和 `assets/` 从这个 commit 取回来再推送。`data/` 不动，自动更新也不受影响。

## 7. 待办

- [ ] 合并精简页面（2026-12-23 开始，见第 4 节「合并页」）：做空页已上线，等用户看完再改其余页面和整个菜单
- [ ] 迁移到私有仓库 + Cloudflare（见第 8 节）：新旧网站并行中；关旧网站和改私有等用户确认
- [ ] 技术面以周线为主（2026-12-22 上线展示）：等用户看页面、确认均线习惯和是否把周线放进信号；之后可做全球股市的周 K
- [x] 打分重新设计（2026-12-16 上线 v2，见第 5 节）
- [ ] 打分：预期层因子攒满 2–3 个月存档后测 IC，再调权重（2026-12-18 起 verify.html「实盘滚动 IC」自动算，预期层 20 日 IC 满 40 期约 2027-03，到时看结果再调）
- [x] 港股 / A 股一致预期接入 iFinD（2026-12-16，展示 + 存档，未计分）
- [ ] 打分：iFinD 修正与 Yahoo 修正攒满 2–3 个月后比 IC，决定港股修正因子用哪家
- [ ] **iFinD 账号是免费版，2026-12-31 到期**（Refresh Token 同日到期；用户 12-18：不用提醒，到时自己换新的 API）：续期后要在 GitHub Secrets 更新 `IFIND_REFRESH_TOKEN`；不续期则 A 股拥挤度 / A 股 ETF / 国家队 / 一致预期都会停
- [ ] 用户的 comp table 之后会定期导出纯数字 Excel：拿到第一份再写读取（仓库公开，券商 / VA 数字不能直接入库，先定存放位置）
- [ ] 我的模型：腾讯已接入（2026-12-17）；其他公司等用户发模型，照 config.yaml `my_models.0700.HK` 加；用户补观点 / 牛熊目标价；仓库之后改私有
- [ ] 行业跟踪（2026-12-18 上线腾讯 / 网易 / B站）：用户每月发新数据库就重跑；初始口令较短，建议用户换长口令（rekey）；网易、B站有了我的模型后在 config 加 `model` 对比；pipeline 新游上线日期可再接进催化剂日历
- [x] 迁移交接文件（2026-12-18）：AGENTS.md、docs/MIGRATION.md、docs/DECISIONS.md
- [ ] Bloomberg 一致预期（2026-12-22 上线）：用户每周刷新发来就跑 scripts/bbg.py；BBG 修正攒 2–3 个月后与 Yahoo / iFinD 比 IC，再定打分预期层用哪家；VA KPI 一致预期模板等用户发样例；可考虑一次性拉 5 年月度历史 BEst 给美股中概 PE band 去前视
- [ ] 观点跟踪（2026-12-18 上线框架）：等用户口述各股观点；腾讯可先写（已有模型 SOTP）
- [ ] Alpha派正式启用（等用户确认；`scope` 改成 `full`，留意研值）
- [ ] ETF 资金首页模块的 5 日数据还在积累
- [ ] 宏观：之后可考虑把恐慌温度放到首页
- [ ] 中国宏观：PMI、CPI、PPI 也可改走统计局官网（PPI 路径“工业生产者出厂价格分类指数”直接调用会报错，要再找）；用户没有 iFinD EDB 权限（2026-12-18），信贷 / 社融不走 EDB
- [ ] AI 行业：GPU 租金、CDS 等没有免费源，暂未接入；中国大厂资本开支等 Alpha派 正式启用后再补
- [ ] 每年 10–11 月：把 BLS 下一年 CPI / 非农 / PPI 日期补进 config.yaml `macro_calendar.bls`
- [ ] 公司事件：美股中概（只在美国上市的）还没有覆盖（SEC 对 GitHub 返回 403）
- [ ] 互联网：iOS 畅销榜、OpenRouter 份额的走势要逐日 / 逐周积累，刚上线时只有一个点
- [ ] 业绩前检查表：接入更多公司的我的模型后自动出现预期差；半年报公司（1H）模型没有半年列，暂不比
- [ ] 催化剂与预期差：港股小票缺季度预期 / 意外（Yahoo 没有）；收入意外、指引没接；产品发布靠 config 手动加。期权隐含要到 2 月业绩季前才会有数
- [ ] 业绩事件研究 / 修正广度（2026-12-20 上线）：全球股市池也可加事件研究（Yahoo 有意外和期权）；广度的每日走势要积累；A 股月度历史首次回补后核对一次
- [ ] 全球股市（2026-12-20 上线，含 PE band / 期权 / 13F / 业绩日历 / 板块地图）：等用户看分组 / 名单后调整；台韩日股是否留在池里待用户定；首页卡片未做；IV 分位攒满 20 天后出
- [ ] 分红与股东回报：每次业绩后更新 config `shareholder.buybacks`（11 只中概的近 12 个月回购，下一批 2027 年 2–3 月）
- [ ] 业绩日历：Alpha派 正式启用后，港美股的确定日期会多很多；想加美股科技龙头（英伟达等）需要另找来源（iFinD 没有）

## 8. 迁移到私有仓库 + Cloudflare（2026-12-22 用户决定，进行中）

目标：GitHub 仓库改私有（继续存代码数据、跑 Actions）；网站放 Cloudflare Pages；登录有两种，`config.json` 的 `auth`：`password`（备用，`cloudflare/_worker.js` 在服务器端要密码，不用绑卡，多一个 Secret `SITE_PASSWORD`）或 `access`（**在用**：Cloudflare Access 邮箱登录；用户 2026-12-22 已绑卡开通 Zero Trust 免费版）。password 模式每个请求都算一次 Functions 调用（免费每天 10 万次），部署时强制设成额度用完就拒绝访问。

- **文件**：`scripts/cf_deploy.py`（说明在文件头）、`cloudflare/config.json`（项目名和阶段）、`cloudflare/placeholder.html`、手动 workflow `cloudflare.yml`；自动部署在 daily.yml 最后几步。Secrets：`CLOUDFLARE_ACCOUNT_ID`、`CLOUDFLARE_API_TOKEN`。没设密钥时全部跳过。
- **阶段** `stage`：`placeholder` 只由手动 workflow 部署占位页；`full` 才由 daily.yml 每次部署完整网站。full 上传前后都检查未登录访问正式网址、数据文件、单次部署网址是否被拦下，没拦住就不上传 / 换回占位页。**不要绕过这个检查。**
- **只发布页面引用到的文件**：从 html / assets 里的 `"data/…"` 字样自动找，所以新页面引用数据要写完整的文件名或子目录开头（如 `"data/us/detail/"+code`），不能用变量拼出 `data/` 之后的第一段，也不能写笼统的 `"data/"`。
- **进度（2026-12-22）**：①–④ 已完成（用户自己的邮箱可进，两条 Access 应用：正式网址和 `*.` 预览网址；后台按钮现名 Restrict previews），⑤ 已把 stage 改成 full，新旧并行；⑥ 等用户确认（用户还想继续调试功能，建议功能稳定后挑月初做）。
- **顺序**（每步等用户确认）：① 用户加好两个密钥 → ② 触发 cloudflare.yml 部署占位页 → ③ 只有 access 模式：用户设 Access，预览网址和正式 pages.dev **是两条策略**，都要有 → ④ 再触发一次，日志要显示全部被拦下 → ⑤ stage 改 full，新旧并行几天 → ⑥ 用户确认后：停 GitHub Pages、删 daily.yml 里的 Pages 步骤、仓库改私有。
- **改私有的影响**：
  - Actions 免费版每月约 2,000 分钟（账单是 12 美元额度，Linux 2 核 0.006 美元 / 分钟；没绑付款方式时用完就停）。定时更新 44 次 × 约 24 分钟 ≈ 1,050 分钟；但 2026-12-14～22 开发期 9 天就用了约 1,400 分钟（只算 daily.yml，76 次是改脚本触发的全量运行）。**改私有前要先减少改脚本自动触发的全量运行**（方案待用户定）。
  - 网页编辑观点：令牌仍可用（只要授权的是这个仓库），但换网址后浏览器里存的口令和令牌要重新填一次。
  - 进站口令不能直接去掉：BBG、行业跟踪、观点是用它解密的。Access 上线后可勾「记住本设备」只输一次；要彻底去掉得改成私有仓库里存明文，另行决定。
  - 仓库公开期间的历史可能已被人下载，收不回来。
