"""北京市政府采购中标公告采集与分析（market-intel）。

包结构：一层一件事，避免相互纠缠。
    config          读取配置
    http_client     发请求（限速、重试、编码、原始落盘）
    adapters/       站点适配器（只有这里跟"网页长什么样"有关）
    store           数据库读写
    transform       清洗、归一化、质量校验
    analyze         指标计算与报告输出
    pipeline        把上面几步串成任务
    cli             命令行入口
"""

__version__ = "0.1.0"
