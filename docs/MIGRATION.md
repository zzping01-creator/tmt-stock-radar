# 迁移手册：换到 OpenAI / 其他模型时怎么接手 ZZ工作台

写于 2026-12-18。目的：万一以后不用 Claude，换成 OpenAI（Codex / ChatGPT）、Gemini、Cursor 或别的助手，工作台能原样继续跑、继续改。

**先说结论：工作台本身不依赖任何 AI。** 数据每天由 GitHub Actions 自动抓取计算，网页由 GitHub Pages 发布，密钥在 GitHub Secrets。换模型只影响"谁来改代码"，网站和每日更新不会停。

## 1. 东西都在哪里

| 内容 | 位置 | 换模型时 |
|---|---|---|
| 代码、页面、配置、数据 | 本仓库（main 分支） | 不用动 |
| 交接手册 | `CLAUDE.md`、`AGENTS.md`、`docs/` | 新助手开工先读 |
| 每日运行 | `.github/workflows/daily.yml`（香港 07:30、17:30） | 不用动 |
| 网站 | GitHub Pages：https://zzping01-creator.github.io/tmt-stock-radar/ | 不用动 |
| 密钥 | GitHub → Settings → Secrets：`ALPHAPAI_API_KEY`、`IFIND_REFRESH_TOKEN`、`FRED_API_KEY` | 不用动；**不要**给新助手看或粘贴 |
| 用户决定与否决过的方案 | Claude 项目记忆 → 已导出到 `docs/DECISIONS.md` | 已在仓库里 |
| 项目说明（每个对话的开场规则） | Claude 项目设置 | 文本见下面第 3 节，粘到新平台的"自定义指令 / 项目说明" |
| 自建技能（做 PPT、业绩点评、纪要、长图等） | claude.ai 账号 → 设置 → 技能 | **在仓库之外**另行导出保存（技能内容涉及工作模板，不放进这个公开仓库）。各家平台大多支持"自定义 GPT / Gem / 规则文件"，把技能的 SKILL.md 正文粘进去即可 |
| 自己的 Excel 模型 | 用户本机 | 一直不入库，仓库只有 `data/my_models/*.json` 抽出的数字 |
| 报告类文档（如 2026-12-16 数据核对报告） | Claude Docs / Artifacts | 需要的话在 claude.ai 里导出为 PDF / Word 自己保存 |
| 截图 | Claude 项目文件 | 不重要，页面随时可重截 |

## 2. 换平台的步骤

### OpenAI Codex（推荐，最接近现在的用法）
1. 在 Codex 里连接 GitHub，选择仓库 `zzping01-creator/tmt-stock-radar`。
2. Codex 会自动读根目录 `AGENTS.md`，它会把助手带到 `CLAUDE.md`。
3. 环境网络：至少放开 github.com、api.github.com、pypi.org；装依赖 `pip install -r requirements.txt`。数据源（东方财富、港交所等）不需要在助手环境里能连上，真正抓数据的是 GitHub Actions。
4. 不需要把任何密钥给 Codex。

### ChatGPT（网页 / Projects）
1. 新建一个 Project，把第 3 节的开场提示词粘进项目说明。
2. 上传 `CLAUDE.md`、`docs/DECISIONS.md`、`config.yaml` 作为项目文件（或连接 GitHub）。
3. ChatGPT 网页版通常不能直接推送代码：让它给出改好的文件，你在 GitHub 网页上编辑提交，或配合 Codex 推送。

### Gemini CLI / Cursor / 其他
- Gemini CLI：在仓库里运行，设置 `contextFileName` 为 `AGENTS.md`（或复制一份为 `GEMINI.md`）。
- Cursor / Windsurf 等：打开仓库后，让它先读 `AGENTS.md`；需要的话把第 3 节放进规则文件。

## 3. 开场提示词（粘到新平台的项目说明里）

```
这个项目用来做 ZZ工作台（GitHub 仓库 zzping01-creator/tmt-stock-radar）。
我是港股 / 中概科技研究员，用中文沟通，要结论和可用的结果，少讲过程。
每个新对话开始，先接上这个仓库，读根目录 AGENTS.md、CLAUDE.md、docs/DECISIONS.md，按里面的规则做。
硬性规则：仓库公开，任何地方不出现我雇主的名字；密钥只在 GitHub Secrets，不要让我粘贴；
Alpha派 花研值、删除数据、改密钥之前先跟我说；iFinD 不要并发跑。
每做完一个主题，把新的规则、决定和待办更新回 CLAUDE.md 并推送到 main（推之前先 rebase，Actions 会自己提交 data/）。
```

## 4. 常用操作（与平台无关）

- **推送**：`git fetch && git rebase origin/main && git push origin HEAD:main`。用户授权直接推 main，但删除数据、改密钥、花研值的操作先说明。
- **手动跑一次**：GitHub 网页 → Actions → daily → Run workflow；命令行 `gh workflow run daily.yml`（在 Claude 环境里只能用 `gh api -X POST repos/zzping01-creator/tmt-stock-radar/actions/workflows/daily.yml/dispatches -f ref=main`）。参数：`alphapai_scope=off` 本次不调用 Alpha派；`earnings_refresh=1` 立刻重算业绩日历。
- **只改页面**（*.html、assets/）约 1 分钟重新部署；改了脚本或配置会全量运行，约 6–7 分钟。
- **本地预览**：`python3 -m http.server`，浏览器打开 http://localhost:8000 ，桌面 1440 宽、手机 390 宽检查。
- **加"我的模型"**：发 xlsx → `python3 -I scripts/my_model.py <代码> 文件.xlsx` → 只提交 `data/my_models/` 的 JSON；新公司照 `config.yaml` `my_models.0700.HK` 加一段（按行名称匹配）。观点（view）由用户口述写进 JSON，重新抽数时保留。
- **iFinD 报 -1303**：iFinD 数据接口账号页点 Access Token 的刷新按钮（不要动 Refresh Token），然后等上一个运行结束再触发。
- **数据源能不能连**：助手环境常常连不上东方财富 / 港交所 / 统计局，探测要在分支上放一个临时 workflow（push 触发，只打印数量和日期，结果提交回分支）。

## 5. 到期与定期事项

- **2026-12-31**：iFinD 免费版到期（Refresh Token 同日到期）。续期后到 GitHub Secrets 更新 `IFIND_REFRESH_TOKEN`；不续期则 A 股拥挤度 / A 股 ETF / 国家队 / iFinD 一致预期 / PE band 港股 EPS 会停（其余模块不受影响）。
- 每周一：业绩日历自动重算。
- 每年 10–11 月：把 BLS 下一年 CPI / 非农 / PPI 日期补进 `config.yaml` `macro_calendar.bls`。
- 仓库目前公开（用户 2026-12-17 说暂时没事）；改私有后 GitHub Pages 需要付费方案或换托管。

## 6. 没合进 main 的分支（只是回测 / 探测用，不影响网站）

- `claude/project-thread-6fawac`：iFinD 历史一致预期回补（`scripts/ifind_cons_hist.py`、`data/mkt/ifind_cons_hist.csv`）。
- `claude/project-thread-x98yd9`：Alpha派 关注度 / 情绪回测（`scripts/ap_hist.py`、`ap_backtest.py`、`ap_tone.py`）。
- 其余 `claude/project-thread-*` 分支是各次对话的工作分支，内容已合入 main，可以不管。

## 7. 迁移后自检（新助手第一次接手时做）

1. 读完 AGENTS.md / CLAUDE.md / docs/DECISIONS.md，用一段话复述硬性规则。
2. 查最近一次 Actions 运行是否成功，`data/latest.json` 日期是否是最近交易日。
3. 本地起 http.server，打开首页和自选股页，确认能显示。
4. 做一个小改动（比如改一处文字）走一遍"rebase → 推送 → Pages 重新部署"。
