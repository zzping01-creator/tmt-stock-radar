# ZZ工作台 · 交接手册（给接手的 Claude 看）

新对话开始先读这份文件，再动手。仓库是**公开的**，本文件和代码里不放任何密钥、个人或机构名称。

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

## 2. 架构

```
GitHub Actions（.github/workflows/daily.yml）
  ├─ scripts/update.py        行情 + 一致预期 + 打分 → data/latest.json（自选股 47 只）
  ├─ scripts/modules.py       港股通、预期修正、催化剂日历、首页；内部调用 modules_ext / market_ext / alphapai_intel
  │    ├─ modules_ext.py      CCASS、拥挤度（自选池）、ETF（港美）、信号验证
  │    ├─ market_ext.py       全市场拥挤度（A 股申万一级 / 港股通全体 / 标普500）、A 股 ETF 与国家队
  │    └─ alphapai_intel.py   Alpha派研报 / 点评 / 会议热度、评级与目标价变化、纪要、AI 简报
  │    └─ earnings_cal.py     科技公司业绩日历（Alpha派 公告与业绩会 + iFinD A 股披露日 + 规则推算）
  ├─ scripts/holdings.py      13F 机构持仓、公募基金持仓
  └─ scripts/ifind.py         同花顺 iFinD HTTP 接口封装（refresh_token → access_token）
GitHub Pages：根目录下的静态 HTML，读 data/*.json
```

- **运行时间**：每个交易日两次（香港时间 07:30、17:30），也可手动触发。push 改动 html/assets/config/scripts 也会触发。
  - **只改页面**：只改 `*.html` 或 `assets/` 时，不重算数据，约 1 分钟重新部署。
  - **改了脚本或配置**：全量运行，约 6–7 分钟。
- **手动触发**：`gh api -X POST repos/zzping01-creator/tmt-stock-radar/actions/workflows/daily.yml/dispatches -f ref=main`。`gh workflow run` 在这个环境里不可用。
  - 可以带参数 `-f inputs[alphapai_scope]=off`，这一次运行不调用 Alpha派。
- **推送**：`git fetch && git rebase origin/main && git -c push.negotiate=true push origin HEAD:main`。Actions 会自己提交 data/，所以推之前一定要先 rebase。
- **本地预览**：`python3 -m http.server`，然后用 Playwright 截图检查，桌面看 1440 宽，手机看 390 宽。

## 3. 页面与数据

导航顺序（用户指定）：首页、自选股、Consensus（预期修正）、资金面（港股通 / CCASS 大户 / ETF 资金 / 拥挤度 / 13F 机构持仓 / 基金持仓，鼠标悬停展开二级菜单）、技术面（信号验证）、重要事件日历（催化剂与解禁 / 业绩日历）、Alpha派。

| 页面 | 数据文件 | 主要来源 |
|---|---|---|
| index.html 首页 | home.json、latest.json、crowding.json | 汇总 |
| score.html 自选股打分 | latest.json | Yahoo 行情与一致预期、东方财富港股通 |
| revisions.html | revisions.json、consensus_history.csv | Yahoo 一致预期（每日缓存 consensus_cache.json） |
| southbound.html | southbound_module.json | 东方财富数据中心、港交所披露易 |
| ccass.html | ccass.json | 港交所 CCASS |
| crowding.html | crowding.json、market_crowding.json | A 股用 iFinD 申万一级（官网备用）；港股和美股用 Yahoo |
| etf.html | etf.json、etf_cn.json | 港美用 Yahoo；A 股 ETF 份额、国家队、融资余额用 iFinD |
| 13f.html / funds.html | 13f.json、funds.json | 13f.info（SEC 对 GitHub 返回 403）；天天基金（akshare）；申万成分 |
| verify.html | verify.json | 历史回算 IC |
| calendar.html | calendar.json、earnings_dates.json | Alpha派业绩日；规则推算解禁、季检等 |
| earnings.html 业绩日历 | earnings_calendar.json、earnings_history.json | 自选股 + A 股科技（config.yaml `earnings_calendar`）；状态分确定 / 预约 / 预测，预测必须标注。**用户要求每周一更新一次**（`run_weekday`），其他运行跳过；要立刻重算，手动触发时带 `-f inputs[earnings_refresh]=1` |
| private.html Alpha派 | intel.json | Alpha派 Open API |

**已知限制**：
- 东方财富 push2 接口对 GitHub IP 不通。
- iFinD 业绩日期：`ths_regular_report_actual_dd_stock`（参数报告期如 2026-09-30）只有 A 股有值；问财"定期报告预计披露日期 YYYYMMDD"给 A 股预约披露日；港股、美股基本为空。港美业绩日只能靠 Alpha派 公告 / 业绩会，没有就推算。
- iFinD 已试过、取不到的数据：港股一致预期、港股市场宽度、港股通指标、基金前十大持仓的指标名。用户如果从"超级命令"里查到指标名，可以再试。

## 4. 前端约定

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
- **悬停提示**统一用 `showTip` / `hideTip`。不要再起名叫 `tip`，曾经和折线图的变量重名，导致所有悬停失效。

## 5. 打分（自选股）

- 三层：基本面 40% + 技术面 30% + 资金面 30%，共 22 个因子。因子和权重在 `config.yaml` 的 `factors` / `weights` 里。
- **已知问题**：估值类因子（目标价空间、PE 相对 5 年均值）大多是满分，区分不开股票。
- **用户计划之后加入更多因子、重新设计打分，暂时不要改。** 新因子先在"信号验证"里单独测 IC，有效的再进综合分。

## 6. 回滚

- 可视化升级之前的版本是 commit `48ac8a6`（2026-12-15）。
- 回滚方法：只把 `*.html` 和 `assets/` 从这个 commit 取回来再推送。`data/` 不动，自动更新也不受影响。

## 7. 待办

- [ ] 打分重新设计（等用户给新因子）
- [ ] 港股一致预期改用 iFinD（等用户提供指标名：EPS FY1/FY2 一致预期、目标价、评级）
- [ ] Alpha派正式启用（等用户确认；`scope` 改成 `full`，留意研值）
- [ ] ETF 资金首页模块的 5 日数据还在积累
- [ ] 业绩日历：Alpha派 正式启用后，港美股的确定日期会多很多；想加美股科技龙头（英伟达等）需要另找来源（iFinD 没有）
