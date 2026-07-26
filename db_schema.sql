-- ============================================================
-- 地产成本台账管理系统 - SQLite 数据库 Schema
-- 版本: 1.0
-- 日期: 2026-07-06
-- 说明: 合同主档 + 项目分期台账 + 6类业务台账
-- ============================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ============================================================
-- 1. 项目主数据
-- ============================================================
CREATE TABLE IF NOT EXISTS project (
    project_id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_name TEXT NOT NULL UNIQUE,
    project_code TEXT NOT NULL UNIQUE,
    land_area DECIMAL(18,2),
    total_building_area DECIMAL(18,2),
    above_ground_area DECIMAL(18,2),
    underground_area DECIMAL(18,2),
    floor_area DECIMAL(18,2),
    saleable_area DECIMAL(18,2),
    unsaleable_area DECIMAL(18,2),
    remark TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_project_code ON project(project_code);

-- ============================================================
-- 2. 项目分期台账
-- ============================================================
CREATE TABLE IF NOT EXISTS project_period (
    project_period_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id          INTEGER REFERENCES project(project_id),
    project_name        TEXT    NOT NULL,
    period_name         TEXT,
    project_period_code TEXT,
    project_code        TEXT,
    period_code         TEXT,
    land_area DECIMAL(18,2),
    total_building_area DECIMAL(18,2),
    above_ground_area DECIMAL(18,2),
    underground_area DECIMAL(18,2),
    floor_area DECIMAL(18,2),
    saleable_area DECIMAL(18,2),
    unsaleable_area DECIMAL(18,2),
    is_virtual_cross_period INTEGER DEFAULT 0,  -- 1=系统生成的跨期虚拟分期
    project_period_status INTEGER DEFAULT 1,  -- 1=在建, 2=完工, 3=终止
    remark              TEXT,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_project_period_code ON project_period(project_period_code);
CREATE INDEX IF NOT EXISTS idx_project_period_split_code
ON project_period(project_code, period_code);

-- 永久编号登记：删除业务记录后仍保留号码，以支持占位/补位策略。
CREATE TABLE IF NOT EXISTS number_registry (
    registry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    number_type    TEXT NOT NULL CHECK(number_type IN ('contract', 'supplement')),
    prefix         TEXT NOT NULL,
    sequence_no    INTEGER NOT NULL CHECK(sequence_no > 0),
    record_id      INTEGER,
    status         TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'deleted')),
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(number_type, prefix, sequence_no)
);
CREATE INDEX IF NOT EXISTS idx_number_registry_record
ON number_registry(number_type, record_id);
CREATE INDEX IF NOT EXISTS idx_project_period_virtual ON project_period(is_virtual_cross_period);
CREATE UNIQUE INDEX IF NOT EXISTS idx_project_period_virtual_project
ON project_period(project_name)
WHERE is_virtual_cross_period = 1;

-- ============================================================
-- 2. 合同主档 (系统主线)
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_master (
    contract_id               INTEGER PRIMARY KEY AUTOINCREMENT,
    project_period_id         INTEGER NOT NULL,
    contract_no               TEXT    NOT NULL,
    contract_name             TEXT    NOT NULL,
    cost_category             TEXT    NOT NULL DEFAULT '建安成本',
    is_cross_period           INTEGER DEFAULT 0,  -- 0=非跨期, 1=跨期
    contract_amount_origin    DECIMAL(18,2),
    contract_amount_non_cost  DECIMAL(18,2) DEFAULT 0,
    contract_amount_dynamic   DECIMAL(18,2) DEFAULT 0,  -- 自动计算
    settlement_amount         DECIMAL(18,2) DEFAULT 0,  -- 汇总
    output_amount_confirmed   DECIMAL(18,2) DEFAULT 0,  -- 汇总
    paid_amount               DECIMAL(18,2) DEFAULT 0,  -- 汇总
    contract_party_a          TEXT,
    contract_party_b          TEXT,
    sign_date                 DATE,
    start_date                DATE,
    end_date                  DATE,
    performance_status        INTEGER DEFAULT 0,  -- 0=履行中, 1=履约结束, 2=违约结束, 3=已终止
    settlement_required       INTEGER,            -- NULL=未选择, 0=否, 1=是
    settlement_status         INTEGER DEFAULT 0,  -- 0=未结算, 1=结算中, 2=已结算, 3=无需结算
    payment_method_desc       TEXT,
    file_id                   TEXT,
    recognition_status        INTEGER DEFAULT 0,  -- 0=待识别, 1=识别中, 2=识别成功, 3=识别失败
    recognition_confidence    DECIMAL(5,2),
    ocr_review_status         INTEGER,            -- NULL=不适用, 0=待人工复核, 1=已复核
    recognition_risk_summary  TEXT,               -- 自动识别风险摘要，供人工复核提示使用
    data_source               INTEGER DEFAULT 1,  -- 1=人工录入, 2=自动识别
    created_at                DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at                DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_contract_master_no ON contract_master(contract_no);
CREATE INDEX IF NOT EXISTS idx_contract_master_name ON contract_master(contract_name);
CREATE INDEX IF NOT EXISTS idx_contract_master_period ON contract_master(project_period_id);
CREATE INDEX IF NOT EXISTS idx_contract_master_cross ON contract_master(is_cross_period);

-- ============================================================
-- 3. 非跨期合同台账 (业务视图)
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_non_cross (
    non_cross_id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_id                       INTEGER NOT NULL UNIQUE,
    project_period_id                 INTEGER NOT NULL,
    calculated_settlement_amount      DECIMAL(18,2) DEFAULT 0,
    calculated_output_amount          DECIMAL(18,2) DEFAULT 0,
    calculated_confirmed_output_amount DECIMAL(18,2) DEFAULT 0,
    calculated_paid_amount            DECIMAL(18,2) DEFAULT 0,
    change_amount                     DECIMAL(18,2) DEFAULT 0,
    supplement_amount                 DECIMAL(18,2) DEFAULT 0,
    created_at                        DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at                        DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (contract_id) REFERENCES contract_master(contract_id),
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_non_cross_period ON contract_non_cross(project_period_id);

-- ============================================================
-- 4. 跨期合同主档
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_cross_master (
    cross_master_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_id             INTEGER NOT NULL,
    project_period_id       INTEGER NOT NULL,
    allocation_mode         TEXT,  -- 产值及付款分摊方式
    contract_no             TEXT NOT NULL,
    contract_name           TEXT NOT NULL,
    origin_contract_amount  DECIMAL(18,2),
    dynamic_contract_amount DECIMAL(18,2) DEFAULT 0,
    settlement_status       INTEGER DEFAULT 0,
    created_at              DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at              DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (contract_id) REFERENCES contract_master(contract_id),
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_cross_master_contract ON contract_cross_master(contract_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_cross_master_contract_unique ON contract_cross_master(contract_id);

-- ============================================================
-- 5. 跨期分摊明细
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_cross_allocation (
    allocation_id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    cross_master_id                  INTEGER NOT NULL,
    project_period_id                INTEGER NOT NULL,
    allocation_ratio                 DECIMAL(5,2) DEFAULT 100.00,
    allocated_origin_amount          DECIMAL(18,2),
    allocated_cost_included_amount   DECIMAL(18,2) DEFAULT 0,
    allocated_supplement_amount      DECIMAL(18,2) DEFAULT 0,
    allocated_change_amount          DECIMAL(18,2) DEFAULT 0,
    allocated_dynamic_amount         DECIMAL(18,2) DEFAULT 0,
    allocated_settlement_amount      DECIMAL(18,2) DEFAULT 0,
    allocated_output_amount          DECIMAL(18,2) DEFAULT 0,
    allocated_confirmed_output_amount DECIMAL(18,2) DEFAULT 0,
    allocated_paid_amount            DECIMAL(18,2) DEFAULT 0,
    created_at                       DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at                       DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (cross_master_id) REFERENCES contract_cross_master(cross_master_id),
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_allocation_cross ON contract_cross_allocation(cross_master_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_allocation_cross_period_unique
ON contract_cross_allocation(cross_master_id, project_period_id);

-- 跨期合同各金额字段的分摊模式：ratio=按比例，manual=手工填报
CREATE TABLE IF NOT EXISTS contract_cross_allocation_mode (
    allocation_mode_id INTEGER PRIMARY KEY AUTOINCREMENT,
    cross_master_id    INTEGER NOT NULL,
    field_key          TEXT NOT NULL,
    allocation_mode    TEXT NOT NULL DEFAULT 'ratio',
    created_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(cross_master_id, field_key),
    FOREIGN KEY (cross_master_id) REFERENCES contract_cross_master(cross_master_id) ON DELETE CASCADE
);

-- ============================================================
-- 6. 补充合同台账
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_supplement (
    supplement_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_id              INTEGER NOT NULL,
    project_period_id        INTEGER NOT NULL,
    supplement_no            TEXT,
    supplement_name          TEXT,
    supplement_type          INTEGER,
    supplement_amount        DECIMAL(18,2),
    sign_date                DATE,
    effective_date           DATE,
    affects_origin_amount    INTEGER DEFAULT 1,  -- 0=否, 1=是
    file_id                  TEXT,
    status                   INTEGER DEFAULT 1,  -- 1=生效, 0=失效
    remark                   TEXT,
    created_at               DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at               DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (contract_id) REFERENCES contract_master(contract_id),
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_supplement_contract ON contract_supplement(contract_id);

-- ============================================================
-- 7. 变更签证台账
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_change (
    change_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_id     INTEGER NOT NULL,
    project_period_id INTEGER NOT NULL,
    change_no       TEXT,
    change_name     TEXT,
    change_type     INTEGER NOT NULL DEFAULT 1,  -- 1=设计变更, 2=工程签证
    change_content  TEXT,
    change_amount   DECIMAL(18,2),  -- 正数=增, 负数=减
    sign_date       DATE,
    approval_status INTEGER DEFAULT 0,  -- 生效状态：0=预估待生效, 2=已生效
    file_id         TEXT,
    remark          TEXT,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (contract_id) REFERENCES contract_master(contract_id),
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_change_contract ON contract_change(contract_id);

-- ============================================================
-- 8. 结算台账
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_settlement (
    settlement_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_id         INTEGER NOT NULL,
    project_period_id   INTEGER NOT NULL,
    settlement_no       TEXT,
    settlement_name     TEXT,
    settlement_amount   DECIMAL(18,2),
    settlement_date     DATE,
    settlement_status   INTEGER DEFAULT 0,  -- 0=未结算, 1=结算中, 2=已结算, 3=无需结算
    settlement_type     INTEGER NOT NULL DEFAULT 2,  -- 1=阶段结算, 2=最终结算
    settlement_basis    TEXT,
    file_id             TEXT,
    remark              TEXT,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (contract_id) REFERENCES contract_master(contract_id),
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_settlement_contract ON contract_settlement(contract_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_settlement_one_final_contract
    ON contract_settlement(contract_id) WHERE settlement_type = 2;

-- ============================================================
-- 9. 产值付款台账 (双口径)
-- ============================================================
CREATE TABLE IF NOT EXISTS contract_payment (
    payment_application_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_id                       INTEGER NOT NULL,
    project_period_id                 INTEGER NOT NULL,
    payment_batch_no                  TEXT,
    before_payment_confirmed_output_amount DECIMAL(18,2) DEFAULT 0,
    before_payment_paid_amount        DECIMAL(18,2) DEFAULT 0,
    current_application_amount        DECIMAL(18,2),
    current_confirmed_output_amount   DECIMAL(18,2),
    payment_date                      DATE,
    payment_method                    TEXT,
    payment_status                    INTEGER DEFAULT 0,  -- 0=待审核, 1=审核中, 2=已付款, 3=已驳回
    file_id                           TEXT,
    remark                            TEXT,
    created_at                        DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at                        DATETIME DEFAULT CURRENT_TIMESTAMP,
    CHECK (COALESCE(before_payment_confirmed_output_amount, 0) >= 0),
    CHECK (COALESCE(before_payment_paid_amount, 0) >= 0),
    CHECK (COALESCE(current_application_amount, 0) >= 0),
    CHECK (COALESCE(current_confirmed_output_amount, 0) >= 0),
    FOREIGN KEY (contract_id) REFERENCES contract_master(contract_id),
    FOREIGN KEY (project_period_id) REFERENCES project_period(project_period_id)
);

CREATE INDEX IF NOT EXISTS idx_payment_contract ON contract_payment(contract_id);

-- ============================================================
-- 10. 附件表 (统一管理所有文件引用)
-- ============================================================
CREATE TABLE IF NOT EXISTS attachment (
    attachment_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path       TEXT NOT NULL,
    file_name       TEXT NOT NULL,
    file_type       TEXT,
    file_size       BIGINT,
    related_table   TEXT NOT NULL,  -- 关联表名
    related_id      INTEGER,       -- 关联记录ID
    uploaded_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    description     TEXT
);

CREATE INDEX IF NOT EXISTS idx_attachment_related ON attachment(related_table, related_id);

-- ============================================================
-- 字典表 (可选，用于枚举值管理)
-- ============================================================
CREATE TABLE IF NOT EXISTS dict_config (
    dict_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    dict_key      TEXT NOT NULL,
    dict_value    INTEGER NOT NULL,
    dict_label    TEXT NOT NULL,
    dict_group    TEXT,  -- 分组: performance_status, payment_status 等
    sort_order    INTEGER DEFAULT 0,
    is_active     INTEGER DEFAULT 1,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(dict_group, dict_value)
);

-- 预置字典数据
INSERT INTO dict_config (dict_key, dict_value, dict_label, dict_group, sort_order) VALUES
('performance_status', 0, '履行中', 'performance_status', 1),
('performance_status', 1, '履约结束', 'performance_status', 2),
('performance_status', 2, '违约结束', 'performance_status', 3),
('performance_status', 3, '已终止', 'performance_status', 4),
('settlement_status', 0, '未结算', 'settlement_status', 1),
('settlement_status', 1, '结算中', 'settlement_status', 2),
('settlement_status', 2, '已结算', 'settlement_status', 3),
('settlement_status', 3, '无需结算', 'settlement_status', 4),
('payment_status', 0, '待审核', 'payment_status', 1),
('payment_status', 1, '审核中', 'payment_status', 2),
('payment_status', 2, '已付款', 'payment_status', 3),
('payment_status', 3, '已驳回', 'payment_status', 4),
('approval_status', 0, '待审批', 'approval_status', 1),
('approval_status', 1, '审批中', 'approval_status', 2),
('approval_status', 2, '已通过', 'approval_status', 3),
('approval_status', 3, '已驳回', 'approval_status', 4),
('recognition_status', 0, '待识别', 'recognition_status', 1),
('recognition_status', 1, '识别中', 'recognition_status', 2),
('recognition_status', 2, '识别成功', 'recognition_status', 3),
('recognition_status', 3, '识别失败', 'recognition_status', 4),
('data_source', 1, '人工录入', 'data_source', 1),
('data_source', 2, '自动识别', 'data_source', 2),
('project_period_status', 1, '在建', 'project_period_status', 1),
('project_period_status', 2, '完工', 'project_period_status', 2),
('project_period_status', 3, '终止', 'project_period_status', 3)
ON CONFLICT(dict_group, dict_value) DO UPDATE SET
    dict_key = excluded.dict_key,
    dict_label = excluded.dict_label,
    sort_order = excluded.sort_order,
    is_active = 1;

