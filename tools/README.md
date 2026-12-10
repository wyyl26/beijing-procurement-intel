# tools/ 说明

这里放的是**开发期的一次性脚本**，不属于程序运行链路（`market_intel/`）。
保留它们是为了让排查过程可复现，而不是"只留最终代码"。

| 脚本 | 用途 | 什么时候用 |
| --- | --- | --- |
| `inspect_db.py` | 打印数据库里的公告、明细、分类统计 | 人工核对解析结果 |
| `check_medical.py` | 只读查看抓取进度 + 医疗设备样本 | 抽查品类判定是否误判 |
| `diagnose_pairing.py` | 检查中标/招标的项目编号是否有交集 | 折扣率配对率异常时 |
| `diagnose_budget.py` | 检查 `tender_budget` 表与可算折扣率的行数 | 配对为 0 时定位 |
| `export_samples.py` | 导出 200 行样本 CSV 到 `data/samples/` | 提交前更新样本数据 |

约定：**只读脚本一律用 `mode=ro` 打开数据库**，避免在抓取过程中加锁。

```bash
python tools/inspect_db.py
python tools/export_samples.py
```
