# 北京市政府采购中标公告分析 · market-intel

![tests](https://github.com/wyyl26/beijing-procurement-intel/actions/workflows/tests.yml/badge.svg)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

从**北京市政府采购网**批量采集「中标公告」与「招标公告」，解析后建立结构化数据库，输出**数据质量报告**与**市场分析报告**（HTML + Excel）。

> 一个可复现的采集—治理—分析管道，而不是"能跑通的爬虫脚本"。
> 数据来源为政府主动公开信息；采集频率 1 次/秒；**不采集任何个人信息**。

**仓库**：https://github.com/wyyl26/beijing-procurement-intel
**在线报告**：https://wyyl26.github.io/beijing-procurement-intel/ （启用 Pages 后可访问，报告为单文件 HTML，无需后端）

---

## 一、这个项目回答什么问题

围绕「医疗设备」品类，用 2026 年 8–12 月的公开数据回答：

1. 这个品类的采购**规模**有多大？单笔金额的中位数和长尾分布如何？
2. **供应商格局**如何？CR5 多少、HHI 多少、属于竞争充分还是寡头？
3. **市级 vs 区级**采购有什么差异？
4. 中标价相对预算价的**折扣率**是多少？（仅在能配对到招标公告的子集内）
5. 数据本身可信吗？**缺失、异常、重复**各有多少？

具体数值见 `reports/report_*.html` 与 `reports/quality_report.md`。

### 本次运行的关键数字（2026-12-10）

| 指标 | 数值 |
| --- | --- |
| 已发现公告链接 | **6,006** 条（市级中标 / 区级中标 / 市级招标 各 2,002） |
| 已抓取并入库 | **1,154** 条（中标 454 / 招标 700） |
| 抓取成功率 | **100%**（1,154/1,154，失败 0） |
| 全部中标金额 | **33.33 亿元**，单笔中位数 218.7 万元 |
| 医疗设备 | **45 条 / 2.92 亿元**（占全部金额 8.8%） |
| 医疗设备供应商 | **74 家**，CR5 = **35.0%**，HHI = **392**（竞争较充分） |
| 市级 vs 区级（医疗设备） | 30 条 / 2.51 亿 ｜ 15 条 / 0.41 亿 |
| 折扣率（按项目编号配对） | 147 条可计算，中位数 **99.0%**，均值 91.0% |
| 字段完整率 | 项目编号 100%、中标金额 95.6%、信用代码 99.8% |
| 带量采购（单列标签） | 10 条 / 6,063 万元 |
| 数据质量异常 | 总金额 vs 明细合计不一致 **0** 条；日期越界 0 条；重复 0 条 |

> ⚠️ 说明：本次是**抽样运行**，入库日期范围 2026-11-30 ~ 12-10，不是完整 4 个月窗口。
> 抓取到 20:10 时，站点响应时间从约 1 秒退化到 **22 秒/页**（连续多页稳定在 21–22 秒，判定为服务端限流），
> 程序按内置保护规则**主动停止**——继续抓只会加重对方负担，且预计需要 30 小时以上。
> 剩余 4,852 条链接留在 `link_pool` 里，等站点恢复正常后用 `fetch-detail` 继续即可（断点续爬）。

---

## 二、技术栈（以及为什么选它）

| 层 | 选型 | 理由 |
| --- | --- | --- |
| 采集 | Python 标准库 `urllib` | 零第三方依赖，环境再干净也能跑；传输层单独封装，随时可换 `requests` |
| 解析 | `lxml` | XPath 表达力强，坏 HTML 也能容错 |
| 存储 | `sqlite3` | 单文件、免运维，面试时能直接打开看 |
| 清洗分析 | `pandas` | 数据岗通用工具 |
| 报告 | 内联 SVG + `openpyxl` | 不依赖 matplotlib，报告单文件即可离线打开 |
| 测试 | `unittest` | 标准库；同时能被 `pytest` 收集 |

**刻意不用**：Scrapy（调度细节讲不深反而扣分）、Selenium（目标站是静态 HTML，不需要浏览器）。

---

## 三、架构

```
config/settings.toml            参数：网址、栏目、限速、关键词、路径
        │
        ▼
fetch-list ──────► link_pool ──────► fetch-detail ──────► data/raw/**.html
 (翻列表页)        (状态机:              (限速+重试+落盘)      (原始响应)
                  pending/done/failed)
                        │                                      │
                        └──────────────► parse ◄───────────────┘
                                          │
                                          ▼
                    notice / award_supplier / award_item / tender_budget
                                          │
                        ┌─────────────────┴─────────────────┐
                        ▼                                   ▼
              reports/quality_report.md            reports/report.html / .xlsx
```

关键设计：**每一段之间都解耦**。

- 列表与详情通过 `link_pool` 解耦 → 支持断点续爬、增量采集、抽样
- 抓取与解析通过 `data/raw/` 解耦 → 解析规则改了不用重新请求网站
- 原始与清洗通过分层表解耦 → 口径改了可以重跑，不动原始数据
- 站点差异通过 `adapters/` 解耦 → 换站只换适配器

---

## 四、快速开始

```bash
# 1. 安装依赖（Python 3.11+）
python -m pip install -r requirements.txt

# 2. 初始化数据库
python -m market_intel.cli init

# 3. 小样本试跑：每个栏目翻 3 页、抓 50 条详情
python -m market_intel.cli all --max-pages 3 --limit 50

# 4. 全量（约 5,900 条详情，1 次/秒，耗时约 2–3 小时）
python -m market_intel.cli all
```

Windows 下也可以直接：

```powershell
# 如果提示"禁止运行脚本"，用这一行（只影响本次）
powershell -ExecutionPolicy Bypass -File .\run.ps1 quick

.\run.ps1 quick     # 小样本
.\run.ps1 full      # 全量
.\run.ps1 report    # 只重新生成报告
.\run.ps1 test      # 跑测试
```

产物：

| 文件 | 内容 |
| --- | --- |
| `reports/report_YYYYMMDD.html` | 分析报告（KPI、图表、结论、方法与局限） |
| `reports/report_YYYYMMDD.xlsx` | Excel：概览、供应商 Top、月度趋势（原生柱状图）、公告明细、数据质量 |
| `reports/quality_report.md` | 数据质量报告：完整率、重复率、异常率、配对率 |
| `data/market.db` | SQLite 数据库（三张主表 + 链接池） |

---

## 五、命令一览

| 命令 | 作用 |
| --- | --- |
| `init` | 建表 |
| `fetch-list` | 翻列表页，把详情链接放进 `link_pool` |
| `fetch-detail` | 抓 `pending`/`failed` 的详情页，原始 HTML 落盘 |
| `parse` | 解析已抓原文，写入结构化表（可反复重跑） |
| `quality` | 生成数据质量报告 |
| `report` | 生成 HTML + Excel 报告 |
| `all` | 一条龙 |
| `stats` | 查看链接池/公告概况 |

常用参数：`--max-pages N`（每栏目页数上限）、`--limit N`（详情条数上限）、`--config 路径`、`--quiet`。

---

## 六、目录结构

```
.
├── config/settings.toml        # 唯一需要改的配置文件
├── market_intel/
│   ├── config.py               # 读配置 + 校验
│   ├── http_client.py          # 限速、重试退避、编码识别、原始落盘、robots 检查
│   ├── adapters/beijing.py     # 站点适配器（只有它知道网页长什么样）
│   ├── store/schema.sql        # 表结构
│   ├── store/db.py             # upsert / 链接池状态机
│   ├── transform/normalize.py  # 万元→元、日期、信用代码、包号
│   ├── transform/classify.py   # 医疗设备、带量采购、品类打标
│   ├── transform/quality.py    # 质量指标 + Markdown 报告
│   ├── analyze/metrics.py      # CR5 / HHI / 折扣率 / 趋势
│   ├── analyze/svg.py          # 零依赖内联 SVG 图表
│   ├── analyze/report.py       # HTML + Excel 输出
│   ├── pipeline.py             # 把各步串起来
│   └── cli.py                  # 命令行入口
├── data/
│   ├── raw/                    # 原始 HTML（按 栏目/年月/哈希 存放，不入库不入 Git）
│   ├── market.db               # SQLite
│   └── samples/                # 200 行样本 CSV（可入 Git）
├── tests/
│   ├── fixtures/               # 真实页面快照，站点改版时测试会立刻报警
│   ├── test_parse.py
│   └── test_normalize.py
├── reports/                    # 报告产物
└── docs/                       # 数据字典、合规说明
```

---

## 七、数据模型

```
notice (1) ──< award_supplier (N)     一条公告可能有多个中标供应商
    │
    └──< award_item (N)               主要标的明细，可能几十行

notice.project_no ──> tender_budget   按项目编号关联招标公告，取预算金额
```

| 表 | 说明 |
| --- | --- |
| `link_pool` | 链接池：`pending / done / failed`，支撑断点续爬与增量 |
| `notice` | 公告主表（金额、采购人、项目编号、品类标签…） |
| `award_supplier` | 供应商明细（名称、统一信用代码、金额、得分） |
| `award_item` | 商品明细（名称、型号、数量、单价、总价） |
| `tender_budget` | 招标公告预算（配对用） |
| `crawl_run` / `quality_snapshot` | 运行记录与质量快照，可对比不同批次 |

字段定义见 [`docs/数据字典.md`](docs/数据字典.md)。

---

## 八、分析口径（结论能不能用，全看这里）

| 口径 | 定义 | 为什么这么定 |
| --- | --- | --- |
| 金额 | 一律整数「元」 | 站点混用万元/元，统一后再聚合 |
| 集中度 | CR5 = 前 5 名**金额**份额之和；HHI = 份额百分比平方和（0–10000） | 金额反映"钱在谁手里"；笔数作辅助，避免小单虚增 |
| 企业主体 | 优先用**统一社会信用代码**，缺失才退回名称 | 同名不同公司、改名都会让按名称统计失真 |
| 医疗设备 | 设备关键词命中 **或** 采购人是医疗机构 | 单靠标题会漏掉"某医院 XX 采购"这类写法 |
| 带量采购 | 标题/项目名含"集中带量/集采"→ 单独标签 | 大额集采会把集中度拉虚高，必须单列 |
| 多包 | 公告算 1 条，供应商/商品按明细行拆开 | 一个项目拆 7 包，按公告计会丢掉单包规模 |
| 折扣率 | 中标价 / 预算价，仅在能配对到招标公告的子集内计算 | 站点只保留约 4 个月，早于窗口的招标公告已下线 |

---

## 九、数据质量

每次运行都会生成 `reports/quality_report.md`，包含：

- **抓取成功率**（已尝试中成功的比例）与**链接覆盖率**
- **逐字段完整率**（项目编号、中标金额、采购人…）
- **金额一致性**：总金额 vs 供应商明细合计（容差 1%）
- **金额数量级异常**：< 1000 元或 > P99×3，多半是单位错误
- **日期越界**、**同 URL / 同内容重复**
- **信用代码完整率**（18 位）
- **预算配对率**

这一步不是为了好看，而是为了能回答"你的数据可信吗"。

---

## 十、设计取舍（面试可讲的部分）

1. **不用 Scrapy**：调度器/去重指纹被追问时讲不深，反而暴露短板；手写三百行更可控。
2. **不用 Selenium**：目标站是服务端渲染的静态 HTML，`Ctrl+U` 就能看到数据，用浏览器等于多一层故障源。
3. **抓取与解析分离**：解析规则改了只需重跑 `parse`，不必重新请求全部详情页。
4. **链接池状态机**：程序中断后重跑不重复、不丢数据；也是"增量采集"的落点。
5. **金额存整数元**：浮点数聚合会有分位误差，金额一律整数分/元。
6. **用统一信用代码做主体**：按名称统计会把同一家公司拆成好几家。
7. **附件不解析**：附件是 PDF/ZIP，正文已含关键字段，投入产出比低——列入二期而非遗漏。
8. **先小样本验证配对率，再决定结论口径**：避免报告里出现"折扣率 0%"这种一眼假的数字。

---

## 十一、已知局限

- **时间窗只有约 4 个月**：站点是滚动窗口，做不了年度趋势；这也意味着**必须增量采集自建历史库**，否则数据会永久丢失。
- **品类靠关键词**：存在误判（例如"医疗信息化"会被算进医疗设备），需人工抽查。
- **折扣率只覆盖子集**：早于窗口的招标公告已下线，配对率天然受限。
- **单一城市**：结论不能外推到全国；适配器可扩展到其他省级站点。
- **未解析附件**：PDF 里的分包明细、技术参数没有入库。

---

## 十二、合规声明

- 目标站点 `robots.txt` 返回 404（未声明限制），采集频率限制为 **1 次/秒**，单线程。
- 仅采集**主动公开**的采购公告，不涉及任何个人隐私。
- 代码中**显式跳过**"联系方式/联系人"段落；`tests/test_parse.py` 有断言防止回退。
- 数据仅用于学习与研究，不转售、不用于商业用途；版权归原发布单位所有。
- 详见 [`docs/合规说明.md`](docs/合规说明.md)。

---

## 十三、在线展示（GitHub Pages，可选）

报告是**单文件 HTML**（CSS 与图表全部内联），不需要任何外部资源，所以可以直接托管：

```powershell
copy reports\sample_report.html docs\index.html
```

然后到仓库 **Settings → Pages**，Source 选 `main` 分支、目录选 `/docs`，
访问 `https://你的用户名.github.io/仓库名/` 就能在线看到报告——简历里可以直接放这个链接。

---

## 十四、复用与扩展
新增一个结构相近的站点（例如上海市政府采购网）：

1. 在 `market_intel/adapters/` 下新建 `shanghai.py`，实现 5 个函数：
   `list_url` / `parse_list` / `parse_detail` / `extract_method` / `page_title`
2. 在 `adapters/__init__.py` 的 `ADAPTERS` 里注册
3. 在 `config/settings.toml` 里加一组 `[[columns]]`，`site.adapter` 指向新适配器

`pipeline`、`store`、`analyze` 一行都不用改。

---

## License & 免责

代码以 MIT 协议开源；数据版权归北京市政府采购网及各采购人所有。
本项目与北京市财政局、北京市政府采购网无任何关联。
