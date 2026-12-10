-- =============================================================
-- 数据表结构（SQLite）
-- 分三层：
--   raw   →  data/raw/ 下的原始 HTML 文件（不在库里）
--   clean →  link_pool / notice / award_supplier / award_item / tender_budget
--   mart  →  分析时用视图或 pandas 聚合，不落地
-- =============================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- 原始链接池：列表页发现的每一条公告，状态决定要不要抓
CREATE TABLE IF NOT EXISTS link_pool (
    detail_url   TEXT PRIMARY KEY,
    column_code  TEXT NOT NULL,
    level        TEXT,
    kind         TEXT,
    list_title   TEXT,
    list_date    TEXT,
    status       TEXT NOT NULL DEFAULT 'pending',   -- pending / done / failed / skipped
    attempts     INTEGER NOT NULL DEFAULT 0,
    last_error   TEXT,
    raw_path     TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_link_status ON link_pool(status, column_code);

-- 公告主表：一条公告一行
CREATE TABLE IF NOT EXISTS notice (
    notice_id           TEXT PRIMARY KEY,
    url                 TEXT NOT NULL UNIQUE,
    column_code         TEXT,
    level               TEXT,
    kind                TEXT,          -- award / tender
    title               TEXT,
    project_no          TEXT,
    project_name        TEXT,
    publish_date        TEXT,          -- 列表页日期
    award_date          TEXT,          -- 定标日期
    tender_publish_date TEXT,
    total_amount_yuan   INTEGER,
    total_amount_text   TEXT,
    budget_yuan         INTEGER,
    budget_text         TEXT,
    purchaser           TEXT,
    agency              TEXT,
    method              TEXT,          -- 采购方式（公开招标/竞争性磋商…）
    package_nos         TEXT,          -- 逗号分隔的包号
    supplier_count      INTEGER DEFAULT 0,
    item_count          INTEGER DEFAULT 0,
    attachment_count    INTEGER DEFAULT 0,
    is_medical          INTEGER DEFAULT 0,
    is_volume_purchase  INTEGER DEFAULT 0,
    content_hash        TEXT,
    body_text_len       INTEGER,
    raw_path            TEXT,
    missing_fields      TEXT,
    parse_version       TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_notice_date    ON notice(publish_date);
CREATE INDEX IF NOT EXISTS idx_notice_project ON notice(project_no);
CREATE INDEX IF NOT EXISTS idx_notice_medical ON notice(is_medical, kind);

-- 中标供应商明细：一条公告可对应多家（1:N）
CREATE TABLE IF NOT EXISTS award_supplier (
    notice_id       TEXT NOT NULL,
    seq             INTEGER NOT NULL,
    supplier_name   TEXT,
    supplier_address TEXT,
    credit_code     TEXT,
    amount_yuan     INTEGER,
    amount_text     TEXT,
    score           REAL,
    PRIMARY KEY (notice_id, seq),
    FOREIGN KEY (notice_id) REFERENCES notice(notice_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_supplier_code ON award_supplier(credit_code);
CREATE INDEX IF NOT EXISTS idx_supplier_name ON award_supplier(supplier_name);

-- 主要标的信息：商品级明细（1:N，可能几十行）
CREATE TABLE IF NOT EXISTS award_item (
    notice_id       TEXT NOT NULL,
    seq             INTEGER NOT NULL,
    supplier        TEXT,
    item_name       TEXT,
    spec            TEXT,
    quantity        INTEGER,
    unit_price_yuan INTEGER,
    total_price_yuan INTEGER,
    note            TEXT,
    PRIMARY KEY (notice_id, seq),
    FOREIGN KEY (notice_id) REFERENCES notice(notice_id) ON DELETE CASCADE
);

-- 招标公告里的预算，按项目编号与中标公告配对
CREATE TABLE IF NOT EXISTS tender_budget (
    project_no   TEXT PRIMARY KEY,
    notice_id    TEXT,
    title        TEXT,
    purchaser    TEXT,
    budget_yuan  INTEGER,
    budget_text  TEXT,
    publish_date TEXT,
    url          TEXT
);

-- 每次运行的记录
CREATE TABLE IF NOT EXISTS crawl_run (
    run_id      TEXT PRIMARY KEY,
    started_at  TEXT,
    finished_at TEXT,
    stage       TEXT,
    pages       INTEGER DEFAULT 0,
    links_found INTEGER DEFAULT 0,
    fetched     INTEGER DEFAULT 0,
    parsed      INTEGER DEFAULT 0,
    failed      INTEGER DEFAULT 0,
    notes       TEXT
);

-- 质量指标快照：每次校验存一份，便于比较不同批次
CREATE TABLE IF NOT EXISTS quality_snapshot (
    run_id TEXT NOT NULL,
    metric TEXT NOT NULL,
    value  REAL,
    note   TEXT,
    PRIMARY KEY (run_id, metric)
);
