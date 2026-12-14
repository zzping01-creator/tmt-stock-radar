# TMT 自选股量化打分

每个交易日自动抓公开数据（行情、港股通持股、沽空、Yahoo 一致预期），给自选股打分，在一个网页上展示排名和个股拆解。

- **何时更新**：GitHub Actions 每个交易日跑两次。香港时间 17:30 拿港股收盘数据，07:30 拿美股收盘数据和港股通更新。
- **在哪里看**：GitHub Pages 网页。每次打开读的都是最近一次运行的结果。
- **费用**：全部免费，用的是 GitHub 公开仓库的免费额度。

> ⚠️ 免费方案下仓库和网页都是**公开的**，任何人拿到网址都能看到。页面只有公开数据和机械打分，不出现个人或公司名字。如果对外可见有合规顾虑，请先确认，或者改用私有方案。

---

## 一次性设置（约 15 分钟）

### 第 1 步：注册 GitHub
打开 https://github.com ，点 **Sign up** 注册（已有账号就直接登录）。

### 第 2 步：新建仓库
1. 右上角 **+** → **New repository**
2. Repository name 填 `tmt-stock-radar`（名字随意，下面以此为例）
3. 选 **Public**
4. 其他选项都不用勾，点 **Create repository**

### 第 3 步：上传文件
1. 在新仓库页面点 **uploading an existing file** 链接
2. 把压缩包解压后**里面的全部内容**一起拖进网页：`index.html`、`config.yaml`、`requirements.txt`、`README.md`、`scripts` 文件夹、`.github` 文件夹
3. 拉到页面底部，点 **Commit changes**
4. 回到仓库首页，确认能看到 `.github/workflows/daily.yml`。
   如果 `.github` 文件夹没有传上去（有些电脑会隐藏以 `.` 开头的文件夹），就手动建一个：
   **Add file → Create new file**，文件名一栏输入 `.github/workflows/daily.yml`（输入 `/` 会自动变成文件夹），然后用记事本打开压缩包里的同名文件，把全部内容复制粘贴进去，点 **Commit changes**

### 第 4 步：打开网页功能
1. 仓库顶部 **Settings** → 左侧 **Pages**
2. **Build and deployment → Source** 选 **GitHub Actions**（不要选 Deploy from a branch）

### 第 5 步：手动跑第一次
1. 仓库顶部 **Actions**。如果提示要启用 workflows，点绿色按钮同意
2. 左侧点 **Daily update** → 右侧 **Run workflow** → 再点绿色的 **Run workflow**
3. 等 3–5 分钟，出现绿色 ✓ 就成功了（红色 ✗ 见下面"出问题怎么办"）

> 第 3 步上传完成时可能已经自动跑过一次。如果那次是红色 ✗（多半是还没做第 4 步），不用管，按第 5 步再跑一次就行。

### 第 6 步：打开看板
网址是 `https://你的用户名.github.io/tmt-stock-radar/`。
也可以在 **Settings → Pages** 页面顶部找到。存成书签或手机桌面快捷方式，以后每天直接打开。

---

## 日常使用

**什么都不用做。** 交易日会自动更新。页面顶部的"数据截至"是最新数据的日期。

### 增删股票、改权重
1. 仓库里点 `config.yaml` → 右上角铅笔图标（Edit）
2. 照着已有格式改。注意：缩进用空格，冒号后面空一格
3. 点 **Commit changes**。保存后会自动跑一次，几分钟后网页就会更新

例如加网易：
```yaml
  - code: "9999.HK"
    name: "网易"
    hk_code: "09999"
    benchmark: "3033.HK"
    pe_5y_avg: 15.0
```

### 想立刻刷新
**Actions → Daily update → Run workflow**。

---

## 出问题怎么办

| 现象 | 处理 |
|---|---|
| Actions 里是红色 ✗ | 点进去，看红色那一步的日志，截图发给 Claude |
| 网页打不开（404） | 检查第 4 步的 Source 是否选了 **GitHub Actions**，然后再手动跑一次 |
| 网页顶部有灰底提示条 | 某个数据源当天没抓到（比如港交所网站维护）。其他数据照常，第二天通常会自动恢复 |
| "Save data to repo" 这一步报权限错误 | **Settings → Actions → General → Workflow permissions** 选 **Read and write permissions**，保存后重跑 |
| 某个因子一直是"—" | 数据源没覆盖这只股票（例如 Yahoo 没有智谱的一致预期），或者历史还没攒够（沽空要满 20 天） |

---

## 打分方法（摘要）

| 层 | 权重 | 因子 |
|---|---|---|
| 基本面 | 40% | EPS 一致预期 30/90 天修正、上调-下调广度、目标价空间、PE 相对 5 年均值、下一财年收入增速 |
| 技术面 | 30% | 均线结构（MA20/60/120）、相对基准 20/60 日超额、RSI(14)、上涨/下跌日量比 |
| 资金面 | 30% | 港股通持股占比 5/20 日变化、沽空比例相对 60 日均值（美股用沽空占流通股） |

每个因子按 `config.yaml` 里的区间线性映射成 0–100 分。层得分是该层因子的平均分，综合分按权重加权。综合分 ≥65 为"积极"，≤40 为"谨慎"，中间为"中性"。某层没有数据时，按其余层重新加权。

### 数据来源
- 行情：Yahoo Finance（yfinance），备用东方财富
- 一致预期：Yahoo Finance。券商数量比 Visible Alpha 少，港股新股可能没有覆盖
- 港股通持股：东方财富数据中心，备用港交所披露易
- 沽空：港交所每日沽空成交报告。从开始运行那天起累积历史

### 文件说明
```
config.yaml                  自选股和参数（日常只改这个）
index.html                   看板页面
scripts/update.py            抓数据 + 打分
.github/workflows/daily.yml  定时任务
data/                        运行后自动生成：latest.json、行情、港股通、沽空、分数历史
```

本地测试（不联网，生成演示数据）：`python scripts/update.py --demo`
