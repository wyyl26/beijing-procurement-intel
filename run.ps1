# 一键运行脚本（Windows PowerShell）
# 用法：
#   .\run.ps1 quick     # 小样本：每栏目 3 页，抓 50 条详情
#   .\run.ps1 full      # 全量：翻完所有页，抓所有详情（约 1 小时）
#   .\run.ps1 report    # 只重新生成报告（不抓数据）

param(
    [Parameter(Position = 0)]
    [ValidateSet("quick", "full", "report", "test")]
    [string]$Mode = "quick"
)

$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"

function Get-Python {
    # 优先用虚拟环境，其次用系统 python
    if (Test-Path ".\.venv\Scripts\python.exe") { return ".\.venv\Scripts\python.exe" }
    return "python"
}

$py = Get-Python
Write-Host "使用解释器：$py" -ForegroundColor DarkGray

switch ($Mode) {
    "quick" {
        & $py -m market_intel.cli all --max-pages 3 --limit 50
    }
    "full" {
        & $py -m market_intel.cli all
    }
    "report" {
        & $py -m market_intel.cli quality
        & $py -m market_intel.cli report
    }
    "test" {
        & $py -m unittest discover -s tests -t . -v
    }
}
