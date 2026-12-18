# AGENTS.md · 给任何 AI 编程助手的入口

本仓库的交接手册是 **[CLAUDE.md](CLAUDE.md)**。文件名带 Claude，但内容对任何模型都适用（OpenAI Codex / ChatGPT、Gemini、Cursor 等）。

开始任何工作前，按顺序读：

1. [CLAUDE.md](CLAUDE.md)：硬性规则、架构、每个页面的数据口径、打分方案、待办。**第 1 节的硬性规则不能违反。**
2. [docs/DECISIONS.md](docs/DECISIONS.md)：用户做过的决定和否决过的方案（为什么现在是这样），避免重复提已被否的建议。
3. [docs/MIGRATION.md](docs/MIGRATION.md)：换模型 / 换平台时要做的事，以及运行环境的差异。

最重要的五条（全文见 CLAUDE.md 第 1 节）：

- 仓库是公开的：任何地方不出现用户雇主的名字；不写入任何密钥、个人信息。
- 密钥只在 GitHub Secrets（`ALPHAPAI_API_KEY`、`IFIND_REFRESH_TOKEN`、`FRED_API_KEY`），Actions 日志只打印数量、日期、成功 / 失败。
- Alpha派 处于测试范围（`config.yaml` `alphapai.scope: test`），花研值前先问用户；授权内容不转载全文。
- 同花顺 iFinD 不要并发跑（设备数上限，报 -1303）。
- 用户的 Excel 模型（*.xlsx）绝不入库，只提交 `scripts/my_model.py` 抽出的数字 JSON。

沟通：用户用中文，要结论和可用的结果，少讲过程。每做完一个主题，把新规则、决定、待办写回 CLAUDE.md（或 docs/DECISIONS.md）并推送。
