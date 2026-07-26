import sqlite3
import os
from datetime import date
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from src.utils.project_period_search import project_period_keyword_matches
from src.runtime_paths import data_path, resource_path

DB_PATH = data_path('ledger.db')
SCHEMA_PATH = resource_path('db_schema.sql')
COST_CATEGORIES = ('土地成本', '建安成本', '管理费用', '营销费用', '财务费用')
AREA_FIELDS = (
    'land_area', 'total_building_area', 'above_ground_area', 'underground_area',
    'floor_area', 'saleable_area', 'unsaleable_area',
)


def normalize_area(value, label='面积', required=False):
    text = str(value or '').strip()
    if not text:
        if required:
            raise ValueError(f'{label}不能为空')
        return None
    try:
        amount = Decimal(text).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError(f'{label}必须是有效数字')
    if amount < 0:
        raise ValueError(f'{label}不能小于 0')
    return amount


def validate_area_balance(data, label='指标', require_complete=True):
    values = {field: normalize_area(data.get(field), field, required=require_complete) for field in AREA_FIELDS}
    if not require_complete:
        total = values['total_building_area']
        above, underground = values['above_ground_area'], values['underground_area']
        saleable, unsaleable = values['saleable_area'], values['unsaleable_area']
        if total is not None and above is not None and underground is not None and total != above + underground:
            raise ValueError(f'{label}总建筑面积必须等于地上建筑面积加地下建筑面积')
        if total is not None and saleable is not None and unsaleable is not None and total != saleable + unsaleable:
            raise ValueError(f'{label}总建筑面积必须等于可售面积加不可售面积')
        return values
    total = values['total_building_area']
    if total != values['above_ground_area'] + values['underground_area']:
        raise ValueError(f'{label}总建筑面积必须等于地上建筑面积加地下建筑面积')
    if total != values['saleable_area'] + values['unsaleable_area']:
        raise ValueError(f'{label}总建筑面积必须等于可售面积加不可售面积')
    return values

CONTRACT_EXPORT_FIELDS = (
    {
        'key': 'contract_no',
        'label': '合同编号',
        'expr': 'c.contract_no',
        'default': True,
    },
    {
        'key': 'contract_name',
        'label': '合同名称',
        'expr': 'c.contract_name',
        'default': True,
    },
    {
        'key': 'cost_category',
        'label': '成本科目归属',
        'expr': "COALESCE(c.cost_category, '建安成本')",
        'default': True,
    },
    {
        'key': 'project_name',
        'label': '项目名称',
        'expr': 'p.project_name',
        'default': True,
    },
    {
        'key': 'period_name',
        'label': '分期名称',
        'expr': "COALESCE(p.period_name, '')",
        'default': True,
    },
    {
        'key': 'contract_amount_origin',
        'label': '签约金额',
        'expr': 'c.contract_amount_origin',
        'default': True,
        'kind': 'number',
    },
    {
        'key': 'contract_amount_cost_included',
        'label': '纳入成本金额',
        'expr': '(COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0))',
        'default': True,
        'kind': 'number',
    },
    {
        'key': 'contract_amount_non_cost',
        'label': '不纳入成本金额',
        'expr': 'COALESCE(c.contract_amount_non_cost, 0)',
        'default': False,
        'kind': 'number',
    },
    {
        'key': 'contract_amount_dynamic',
        'label': '动态金额',
        'expr': 'c.contract_amount_dynamic',
        'default': True,
        'kind': 'number',
    },
    {
        'key': 'settlement_amount',
        'label': '结算金额',
        'expr': 'c.settlement_amount',
        'default': True,
        'kind': 'number',
    },
    {
        'key': 'output_amount_confirmed',
        'label': '确认产值',
        'expr': 'c.output_amount_confirmed',
        'default': True,
        'kind': 'number',
    },
    {
        'key': 'paid_amount',
        'label': '已付金额',
        'expr': 'c.paid_amount',
        'default': True,
        'kind': 'number',
    },
    {
        'key': 'contract_party_a',
        'label': '甲方',
        'expr': "COALESCE(c.contract_party_a, '')",
        'default': False,
    },
    {
        'key': 'contract_party_b',
        'label': '乙方',
        'expr': "COALESCE(c.contract_party_b, '')",
        'default': False,
    },
    {
        'key': 'sign_date',
        'label': '签约日期',
        'expr': "COALESCE(c.sign_date, '')",
        'default': False,
        'kind': 'date',
    },
    {
        'key': 'start_date',
        'label': '开始日期',
        'expr': "COALESCE(c.start_date, '')",
        'default': False,
        'kind': 'date',
    },
    {
        'key': 'end_date',
        'label': '结束日期',
        'expr': "COALESCE(c.end_date, '')",
        'default': False,
        'kind': 'date',
    },
    {
        'key': 'is_cross_period_label',
        'label': '是否跨期',
        'expr': "CASE COALESCE(c.is_cross_period, 0) WHEN 1 THEN '是' ELSE '否' END",
        'default': False,
    },
    {
        'key': 'performance_status_label',
        'label': '履约状态',
        'expr': (
            "CASE c.performance_status WHEN 0 THEN '履行中' WHEN 1 THEN '履约结束' "
            "WHEN 2 THEN '违约结束' WHEN 3 THEN '已终止' ELSE '' END"
        ),
        'default': False,
    },
    {
        'key': 'settlement_status_label',
        'label': '结算状态',
        'expr': (
            "CASE c.settlement_status WHEN 0 THEN '未结算' WHEN 1 THEN '结算中' "
            "WHEN 2 THEN '已结算' WHEN 3 THEN '无需结算' ELSE '' END"
        ),
        'default': False,
    },
    {
        'key': 'settlement_required_label',
        'label': '是否需结算',
        'expr': "CASE c.settlement_required WHEN 1 THEN '是' WHEN 0 THEN '否' ELSE '' END",
        'default': False,
    },
    {
        'key': 'created_at',
        'label': '创建时间',
        'expr': "COALESCE(c.created_at, '')",
        'default': False,
    },
    {
        'key': 'updated_at',
        'label': '更新时间',
        'expr': "COALESCE(c.updated_at, '')",
        'default': False,
    },
)

CROSS_ALLOCATION_FIELDS = {
    'supplement': ('allocated_supplement_amount', 'supplement_amount'),
    'change': ('allocated_change_amount', 'change_amount'),
    'settlement': ('allocated_settlement_amount', 'settlement_amount'),
    'application': ('allocated_output_amount', 'application_amount'),
    'confirmed_output': ('allocated_confirmed_output_amount', 'output_amount_confirmed'),
    'paid': ('allocated_paid_amount', 'paid_amount'),
}

class DatabaseManager:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._connection = None
        self._initialized = False

    def connect(self):
        if self._connection is None:
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
            self._connection = sqlite3.connect(self.db_path, check_same_thread=False)
            self._connection.row_factory = sqlite3.Row
            self._connection.execute('PRAGMA foreign_keys = ON')
        if not self._initialized:
            self.initialize_database()
        return self._connection

    def initialize_database(self):
        """Create or migrate the database without deleting existing business data."""
        if self._connection is None:
            self.connect()
            return

        conn = self._connection
        self._migrate_dict_config_if_needed(conn)
        self._ensure_virtual_cross_period_column(conn)
        self._ensure_project_period_code_columns(conn)
        self._ensure_contract_settlement_required_column(conn)
        self._ensure_contract_cost_category_column(conn)
        self._ensure_contract_cost_amount_columns(conn)
        deleted_attachment_paths = self._ensure_contract_settlement_type_column(conn)
        self._ensure_contract_ocr_review_status_column(conn)
        self._ensure_contract_recognition_risk_summary_column(conn)
        self._ensure_contract_change_type_column(conn)
        self._normalize_contract_change_effective_status(conn)

        with open(SCHEMA_PATH, 'r', encoding='utf-8') as schema_file:
            conn.executescript(schema_file.read())

        self._ensure_project_period_hierarchy_columns(conn)
        self._migrate_project_period_codes(conn)
        self._migrate_existing_cross_contract_periods(conn)
        self._migrate_project_hierarchy(conn)
        conn.execute('PRAGMA foreign_keys = ON')
        conn.commit()
        self._initialized = True
        self._remove_unshared_attachment_files(deleted_attachment_paths)

    def _ensure_virtual_cross_period_column(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'project_period'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(project_period)').fetchall()}
        if 'is_virtual_cross_period' not in columns:
            conn.execute(
                'ALTER TABLE project_period ADD COLUMN is_virtual_cross_period INTEGER DEFAULT 0'
            )

    @staticmethod
    def _table_exists_conn(conn, table_name):
        return bool(conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table_name,)
        ).fetchone())

    def _ensure_project_period_code_columns(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'project_period'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(project_period)').fetchall()}
        if 'project_code' not in columns:
            conn.execute('ALTER TABLE project_period ADD COLUMN project_code TEXT')
        if 'period_code' not in columns:
            conn.execute('ALTER TABLE project_period ADD COLUMN period_code TEXT')

    def _ensure_project_period_hierarchy_columns(self, conn):
        """Add hierarchy and area fields to databases created before the project table."""
        if not self._table_exists_conn(conn, 'project_period'):
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(project_period)').fetchall()}
        additions = {
            'project_id': 'INTEGER',
            'land_area': 'DECIMAL(18,2)',
            'total_building_area': 'DECIMAL(18,2)',
            'above_ground_area': 'DECIMAL(18,2)',
            'underground_area': 'DECIMAL(18,2)',
            'floor_area': 'DECIMAL(18,2)',
            'saleable_area': 'DECIMAL(18,2)',
            'unsaleable_area': 'DECIMAL(18,2)',
        }
        for name, definition in additions.items():
            if name not in columns:
                conn.execute(f'ALTER TABLE project_period ADD COLUMN {name} {definition}')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_project_period_project ON project_period(project_id)')

    def _migrate_project_hierarchy(self, conn):
        """Create canonical projects from legacy periods without disturbing business IDs."""
        rows = conn.execute(
            '''SELECT project_period_id, project_name, project_code, period_code,
                      COALESCE(is_virtual_cross_period, 0) AS is_virtual
               FROM project_period ORDER BY project_period_id'''
        ).fetchall()
        ordinary = {}
        for row in rows:
            if not row['is_virtual'] and str(row['project_name'] or '').strip():
                ordinary.setdefault(row['project_name'], row['project_code'])
        for row in rows:
            name = str(row['project_name'] or '').strip()
            if not name:
                continue
            code = ordinary.get(name) or row['project_code'] or self._next_virtual_project_code(conn)
            project = conn.execute('SELECT project_id, project_code FROM project WHERE project_name=?', (name,)).fetchone()
            if not project:
                conflict = conn.execute('SELECT project_name FROM project WHERE project_code=?', (code,)).fetchone()
                if conflict:
                    code = self._next_virtual_project_code(conn)
                cursor = conn.execute(
                    'INSERT INTO project(project_name, project_code) VALUES (?, ?)', (name, code)
                )
                project_id = cursor.lastrowid
                project_code = code
            else:
                project_id, project_code = project['project_id'], project['project_code']
            period_code = 'KQ' if row['is_virtual'] else row['period_code']
            conn.execute(
                '''UPDATE project_period
                   SET project_id=?, project_name=?, project_code=?, period_code=?,
                       project_period_code=? || '-' || COALESCE(?, '')
                   WHERE project_period_id=?''',
                (project_id, name, project_code, period_code, project_code, period_code, row['project_period_id']),
            )

        virtual_contract_ids = [row['contract_id'] for row in conn.execute(
            '''SELECT c.contract_id FROM contract_master c
               JOIN project_period p ON p.project_period_id=c.project_period_id
               WHERE COALESCE(p.is_virtual_cross_period, 0)=1'''
        ).fetchall()]
        if virtual_contract_ids:
            from src.services.app_settings import load_app_settings
            from src.services.contract_numbering import renumber_system_contracts
            renumber_system_contracts(conn, load_app_settings(), virtual_contract_ids)

    def _migrate_project_period_codes(self, conn):
        """Populate split codes once without truncating or overwriting confirmed values."""
        rows = conn.execute(
            '''SELECT project_period_id, project_name, project_period_code,
                      project_code, period_code, COALESCE(is_virtual_cross_period, 0) AS is_virtual
               FROM project_period ORDER BY project_period_id'''
        ).fetchall()
        ordinary_by_project = {}
        for row in rows:
            if not row['is_virtual'] and row['project_code']:
                ordinary_by_project.setdefault(row['project_name'], row['project_code'])
        for row in rows:
            legacy = str(row['project_period_code'] or '').strip()
            if row['is_virtual']:
                project_code = row['project_code'] or ordinary_by_project.get(row['project_name'])
                if not project_code and legacy.upper().endswith(('-CROSS', '-KQ')):
                    project_code = legacy.rsplit('-', 1)[0]
                if not self._is_valid_period_code(project_code):
                    project_code = self._next_virtual_project_code(conn)
                period_code = 'KQ'
                compatibility_code = f'{project_code}-KQ'
                conn.execute(
                    '''UPDATE project_period
                       SET project_code=?, period_code=?, project_period_code=?
                       WHERE project_period_id=?''',
                (project_code or None, period_code, compatibility_code, row['project_period_id']),
                )
                continue
            if row['project_code'] or row['period_code']:
                continue
            if '-' in legacy:
                project_code, period_code = legacy.rsplit('-', 1)
            else:
                project_code, period_code = legacy or None, None
            conn.execute(
                'UPDATE project_period SET project_code=?, period_code=? WHERE project_period_id=?',
                (project_code or None, period_code or None, row['project_period_id']),
            )

    @staticmethod
    def _is_valid_period_code(value):
        return bool(re.fullmatch(r'[A-Z0-9]{1,4}', str(value or '').strip()))

    def _next_virtual_project_code(self, conn):
        """Return an unused 1-4 character code for a virtual-only project."""
        occupied = {
            str(row['project_code'] or '').strip().upper()
            for row in conn.execute('SELECT project_code FROM project_period').fetchall()
        }
        for number in range(1, 4096):
            candidate = f'V{number:03X}'
            if candidate not in occupied:
                return candidate
        raise ValueError('无法为虚拟跨期分期分配项目编码')

    def _ensure_contract_settlement_required_column(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'contract_master'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_master)').fetchall()}
        if 'settlement_required' not in columns:
            conn.execute('ALTER TABLE contract_master ADD COLUMN settlement_required INTEGER')

    def _ensure_contract_cost_category_column(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'contract_master'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_master)').fetchall()}
        if 'cost_category' not in columns:
            conn.execute("ALTER TABLE contract_master ADD COLUMN cost_category TEXT NOT NULL DEFAULT '建安成本'")
        conn.execute("UPDATE contract_master SET cost_category = '建安成本' WHERE cost_category IS NULL OR TRIM(cost_category) = ''")

    def _ensure_contract_cost_amount_columns(self, conn):
        if self._table_exists_conn(conn, 'contract_master'):
            columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_master)').fetchall()}
            if 'contract_amount_non_cost' not in columns:
                conn.execute('ALTER TABLE contract_master ADD COLUMN contract_amount_non_cost DECIMAL(18,2) DEFAULT 0')
            conn.execute('UPDATE contract_master SET contract_amount_non_cost = 0 WHERE contract_amount_non_cost IS NULL')
        if self._table_exists_conn(conn, 'contract_cross_allocation'):
            columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_cross_allocation)').fetchall()}
            if 'allocated_cost_included_amount' not in columns:
                conn.execute('ALTER TABLE contract_cross_allocation ADD COLUMN allocated_cost_included_amount DECIMAL(18,2) DEFAULT 0')
                conn.execute('''UPDATE contract_cross_allocation
                                SET allocated_cost_included_amount = COALESCE(allocated_origin_amount, 0)''')
            else:
                conn.execute('''UPDATE contract_cross_allocation
                                SET allocated_cost_included_amount = COALESCE(allocated_origin_amount, 0)
                                WHERE allocated_cost_included_amount IS NULL''')

    def _ensure_contract_settlement_type_column(self, conn):
        """Migrate legacy settlements once, retaining only the latest final settlement."""
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'contract_settlement'"
        ).fetchone()
        if not table_exists:
            return []
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_settlement)').fetchall()}
        if 'settlement_type' in columns:
            return []

        conn.execute('SAVEPOINT settlement_type_migration')
        try:
            conn.execute(
                'ALTER TABLE contract_settlement ADD COLUMN settlement_type INTEGER NOT NULL DEFAULT 2'
            )
            rows = conn.execute(
                '''SELECT settlement_id, contract_id
                   FROM contract_settlement
                   ORDER BY contract_id, updated_at DESC, created_at DESC, settlement_id DESC'''
            ).fetchall()
            retained_contracts = set()
            duplicate_ids = []
            affected_contract_ids = set()
            for row in rows:
                contract_id = row['contract_id']
                if contract_id in retained_contracts:
                    duplicate_ids.append(row['settlement_id'])
                    affected_contract_ids.add(contract_id)
                else:
                    retained_contracts.add(contract_id)

            deleted_paths = []
            if duplicate_ids:
                placeholders = ', '.join('?' for _ in duplicate_ids)
                attachment_exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'attachment'"
                ).fetchone()
                if attachment_exists:
                    attachment_rows = conn.execute(
                        f'''SELECT attachment_id, file_path FROM attachment
                            WHERE related_table = 'contract_settlement'
                              AND related_id IN ({placeholders})''',
                        tuple(str(item) for item in duplicate_ids),
                    ).fetchall()
                    deleted_paths = [row['file_path'] for row in attachment_rows if row['file_path']]
                    conn.execute(
                        f'''DELETE FROM attachment
                            WHERE related_table = 'contract_settlement'
                              AND related_id IN ({placeholders})''',
                        tuple(str(item) for item in duplicate_ids),
                    )
                conn.execute(
                    f'DELETE FROM contract_settlement WHERE settlement_id IN ({placeholders})',
                    tuple(duplicate_ids),
                )

            for contract_id in affected_contract_ids:
                settlement_amount = conn.execute(
                    '''SELECT COALESCE(SUM(settlement_amount), 0)
                       FROM contract_settlement WHERE contract_id = ?''',
                    (contract_id,),
                ).fetchone()[0]
                conn.execute(
                    '''UPDATE contract_master
                       SET settlement_amount = ?,
                           settlement_status = CASE
                               WHEN settlement_required = 0 THEN 3
                               WHEN EXISTS (
                                   SELECT 1 FROM contract_settlement s
                                   WHERE s.contract_id = contract_master.contract_id
                               ) THEN 2
                               ELSE 0
                           END,
                           updated_at = CURRENT_TIMESTAMP
                       WHERE contract_id = ?''',
                    (settlement_amount, contract_id),
                )
            conn.execute('RELEASE SAVEPOINT settlement_type_migration')
            return deleted_paths
        except Exception:
            conn.execute('ROLLBACK TO SAVEPOINT settlement_type_migration')
            conn.execute('RELEASE SAVEPOINT settlement_type_migration')
            raise

    def _remove_unshared_attachment_files(self, paths):
        for path in set(paths or []):
            try:
                shared = self._connection.execute(
                    'SELECT 1 FROM attachment WHERE file_path = ? LIMIT 1', (path,)
                ).fetchone()
                if not shared and os.path.isfile(path):
                    os.remove(path)
            except OSError:
                continue

    def _ensure_contract_ocr_review_status_column(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'contract_master'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_master)').fetchall()}
        if 'ocr_review_status' not in columns:
            conn.execute('ALTER TABLE contract_master ADD COLUMN ocr_review_status INTEGER')

    def _ensure_contract_recognition_risk_summary_column(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'contract_master'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_master)').fetchall()}
        if 'recognition_risk_summary' not in columns:
            conn.execute('ALTER TABLE contract_master ADD COLUMN recognition_risk_summary TEXT')

    def _ensure_contract_change_type_column(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'contract_change'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_change)').fetchall()}
        if 'change_type' not in columns:
            conn.execute(
                'ALTER TABLE contract_change ADD COLUMN change_type INTEGER NOT NULL DEFAULT 1'
            )

    def _normalize_contract_change_effective_status(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'contract_change'"
        ).fetchone()
        if not table_exists:
            return
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_change)').fetchall()}
        if 'approval_status' not in columns:
            return
        conn.execute(
            '''UPDATE contract_change
               SET approval_status = CASE
                   WHEN approval_status = 2 THEN 2
                   ELSE 0
               END
               WHERE approval_status IS NULL OR approval_status NOT IN (0, 2)'''
        )

    def _ensure_virtual_cross_period_conn(self, conn, project_name):
        project = conn.execute(
            'SELECT project_id, project_code FROM project WHERE project_name=?', (project_name,)
        ).fetchone() if self._table_exists_conn(conn, 'project') else None
        row = conn.execute(
            '''SELECT project_period_id FROM project_period
               WHERE project_name = ? AND COALESCE(is_virtual_cross_period, 0) = 1
               ORDER BY project_period_id LIMIT 1''',
            (project_name,),
        ).fetchone()
        if row:
            return row['project_period_id']
        source = conn.execute(
            '''SELECT project_code FROM project_period
               WHERE project_name=? AND COALESCE(is_virtual_cross_period,0)=0
               AND project_code IS NOT NULL ORDER BY project_period_id LIMIT 1''', (project_name,)
        ).fetchone()
        project_code = project['project_code'] if project else (source['project_code'] if source else None)
        if not self._is_valid_period_code(project_code):
            project_code = self._next_virtual_project_code(conn)
        cursor = conn.execute(
            '''INSERT INTO project_period (
                   project_id, project_name, period_name, project_period_code, project_code, period_code,
                   is_virtual_cross_period, project_period_status, remark
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (project['project_id'] if project else None, project_name, '跨期', f'{project_code}-KQ', project_code, 'KQ',
             1, 1, '系统自动生成的跨期虚拟分期'),
        )
        return cursor.lastrowid

    def _migrate_existing_cross_contract_periods(self, conn):
        rows = conn.execute(
            '''SELECT c.contract_id, c.project_period_id, p.project_name
               FROM contract_master c
               JOIN project_period p ON p.project_period_id = c.project_period_id
               WHERE COALESCE(c.is_cross_period, 0) = 1
                 AND COALESCE(p.is_virtual_cross_period, 0) = 0'''
        ).fetchall()
        for row in rows:
            virtual_period_id = self._ensure_virtual_cross_period_conn(conn, row['project_name'])
            conn.execute(
                'UPDATE contract_master SET project_period_id = ? WHERE contract_id = ?',
                (virtual_period_id, row['contract_id']),
            )
            conn.execute(
                'UPDATE contract_cross_master SET project_period_id = ? WHERE contract_id = ?',
                (virtual_period_id, row['contract_id']),
            )

    def _migrate_dict_config_if_needed(self, conn):
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dict_config'"
        ).fetchone()
        if not table_exists:
            return

        if self._has_dict_group_value_unique(conn):
            return

        conn.executescript('''
            PRAGMA foreign_keys = OFF;

            ALTER TABLE dict_config RENAME TO dict_config_old;

            CREATE TABLE dict_config (
                dict_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                dict_key      TEXT NOT NULL,
                dict_value    INTEGER NOT NULL,
                dict_label    TEXT NOT NULL,
                dict_group    TEXT,
                sort_order    INTEGER DEFAULT 0,
                is_active     INTEGER DEFAULT 1,
                created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(dict_group, dict_value)
            );

            INSERT OR IGNORE INTO dict_config (
                dict_id, dict_key, dict_value, dict_label, dict_group,
                sort_order, is_active, created_at
            )
            SELECT
                dict_id,
                dict_key,
                dict_value,
                dict_label,
                COALESCE(dict_group, dict_key),
                sort_order,
                is_active,
                created_at
            FROM dict_config_old
            ORDER BY dict_id;

            DROP TABLE dict_config_old;
            PRAGMA foreign_keys = ON;
        ''')

    def _has_dict_group_value_unique(self, conn):
        for index in conn.execute('PRAGMA index_list(dict_config)').fetchall():
            if not index['unique']:
                continue
            columns = [
                row['name']
                for row in conn.execute(f"PRAGMA index_info('{index['name']}')").fetchall()
            ]
            if columns == ['dict_group', 'dict_value']:
                return True
        return False

    def close(self):
        if self._connection:
            self._connection.close()
            self._connection = None
            self._initialized = False

    def execute_query(self, sql, params=()):
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return [dict(row) for row in cursor.fetchall()]

    def execute_write(self, sql, params=()):
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(sql, params)
        conn.commit()
        return cursor.lastrowid

    def execute_transaction(self, operations):
        conn = self.connect()
        try:
            for sql, params in operations:
                conn.execute(sql, params)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def get_all_dicts(self):
        return self.execute_query(
            'SELECT dict_key, dict_value, dict_label, dict_group FROM dict_config ORDER BY dict_group, sort_order')

    def get_dict_by_group(self, group):
        return self.execute_query(
            'SELECT dict_value, dict_label FROM dict_config WHERE dict_group = ? ORDER BY sort_order', (group,))

    def get_projects(self):
        return self.execute_query('SELECT * FROM project ORDER BY project_name, project_id')

    def get_project(self, project_id):
        rows = self.execute_query('SELECT * FROM project WHERE project_id=?', (project_id,))
        return rows[0] if rows else None

    def get_project_summary(self, project_id):
        project = self.get_project(project_id)
        if not project:
            return None
        sums = self.execute_query(
            '''SELECT COUNT(*) AS period_count,
                      COALESCE(SUM(land_area), 0) AS land_area,
                      COALESCE(SUM(total_building_area), 0) AS total_building_area,
                      COALESCE(SUM(above_ground_area), 0) AS above_ground_area,
                      COALESCE(SUM(underground_area), 0) AS underground_area,
                      COALESCE(SUM(floor_area), 0) AS floor_area,
                      COALESCE(SUM(saleable_area), 0) AS saleable_area,
                      COALESCE(SUM(unsaleable_area), 0) AS unsaleable_area
               FROM project_period WHERE project_id=?
                 AND COALESCE(is_virtual_cross_period, 0)=0''', (project_id,),
        )[0]
        result = dict(project)
        result['existing'] = {field: Decimal(str(sums[field] or 0)).quantize(Decimal('0.01')) for field in AREA_FIELDS}
        totals_complete = all(project[field] is not None for field in AREA_FIELDS)
        result['totals_complete'] = totals_complete
        result['pending'] = {
            field: (Decimal(str(project[field])).quantize(Decimal('0.01')) - result['existing'][field])
            if totals_complete else None for field in AREA_FIELDS
        }
        land = Decimal(str(project['land_area'] or 0))
        result['far'] = (Decimal(str(project['floor_area'] or 0)) / land).quantize(Decimal('0.0001')) if land else None
        result['period_count'] = sums['period_count']
        return result

    def save_project(self, project_id, data):
        values = validate_area_balance(data, '项目', require_complete=False)
        name = str(data.get('project_name') or '').strip()
        code = str(data.get('project_code') or '').strip().upper()
        if not name:
            raise ValueError('项目名称不能为空')
        if not re.fullmatch(r'[A-Z0-9]{1,4}', code):
            raise ValueError('项目编码只能使用1～4位大写字母或数字')
        conn = self.connect()
        existing = conn.execute('SELECT project_id, project_name, project_code FROM project WHERE project_id=?', (project_id,)).fetchone() if project_id else None
        conflict = conn.execute('SELECT project_id FROM project WHERE (project_name=? OR project_code=?) AND project_id != ?', (name, code, project_id or -1)).fetchone()
        if conflict:
            raise ValueError('项目名称或项目编码已存在')
        if existing:
            summary = self.get_project_summary(project_id)
            for field in AREA_FIELDS:
                if values[field] is not None and values[field] < summary['existing'][field]:
                    raise ValueError(f'项目{field}不能小于已有分期汇总')
        conn.execute('BEGIN')
        try:
            if existing:
                conn.execute(
                    '''UPDATE project SET project_name=?, project_code=?, land_area=?, total_building_area=?,
                       above_ground_area=?, underground_area=?, floor_area=?, saleable_area=?, unsaleable_area=?,
                       remark=?, updated_at=CURRENT_TIMESTAMP WHERE project_id=?''',
                    (name, code, *[str(values[field]) if values[field] is not None else None for field in AREA_FIELDS], data.get('remark', ''), project_id),
                )
                if existing['project_code'] != code or existing['project_name'] != name:
                    conn.execute('''UPDATE project_period SET project_name=?, project_code=?,
                                  project_period_code=? || '-' || COALESCE(period_code, ''), updated_at=CURRENT_TIMESTAMP
                                  WHERE project_id=?''', (name, code, code, project_id))
                    contract_ids = [row['contract_id'] for row in conn.execute(
                        '''SELECT contract_id FROM contract_master WHERE project_period_id IN
                           (SELECT project_period_id FROM project_period WHERE project_id=?)''', (project_id,)
                    ).fetchall()]
                    if contract_ids:
                        from src.services.app_settings import load_app_settings
                        from src.services.contract_numbering import renumber_system_contracts
                        renumber_system_contracts(conn, load_app_settings(), contract_ids)
                saved_id = project_id
            else:
                cursor = conn.execute(
                    '''INSERT INTO project(project_name, project_code, land_area, total_building_area, above_ground_area,
                       underground_area, floor_area, saleable_area, unsaleable_area, remark)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (name, code, *[str(values[field]) if values[field] is not None else None for field in AREA_FIELDS], data.get('remark', '')),
                )
                saved_id = cursor.lastrowid
            conn.commit()
            return saved_id
        except Exception:
            conn.rollback()
            raise

    def delete_project(self, project_id):
        if self.execute_query('SELECT 1 FROM project_period WHERE project_id=? LIMIT 1', (project_id,)):
            raise ValueError('该项目仍有分期，不能删除')
        self.execute_write('DELETE FROM project WHERE project_id=?', (project_id,))

    def validate_period_areas(self, project_id, data, exclude_period_id=None):
        values = validate_area_balance(data, '分期')
        summary = self.get_project_summary(project_id)
        if not summary or not summary['totals_complete']:
            raise ValueError('请先完整维护项目总指标，再保存分期面积')
        sql = '''SELECT COALESCE(SUM(land_area),0) AS land_area,
                        COALESCE(SUM(total_building_area),0) AS total_building_area,
                        COALESCE(SUM(above_ground_area),0) AS above_ground_area,
                        COALESCE(SUM(underground_area),0) AS underground_area,
                        COALESCE(SUM(floor_area),0) AS floor_area,
                        COALESCE(SUM(saleable_area),0) AS saleable_area,
                        COALESCE(SUM(unsaleable_area),0) AS unsaleable_area
                 FROM project_period WHERE project_id=? AND COALESCE(is_virtual_cross_period,0)=0'''
        params = [project_id]
        if exclude_period_id:
            sql += ' AND project_period_id != ?'
            params.append(exclude_period_id)
        existing = self.execute_query(sql, tuple(params))[0]
        for field in AREA_FIELDS:
            if Decimal(str(existing[field] or 0)) + values[field] > Decimal(str(summary[field])):
                raise ValueError(f'分期{field}超过项目待建余额')
        return values

    def get_project_periods(self, include_inactive=True, include_virtual=False, project_name=None):
        """Return project periods for selectors and ledger references."""
        sql = '''
            SELECT project_period_id, project_id, project_name, period_name, project_period_code, project_code, period_code,
                   land_area, total_building_area, above_ground_area, underground_area, floor_area, saleable_area, unsaleable_area,
                   is_virtual_cross_period, project_period_status, remark
            FROM project_period
        '''
        params = []
        where_parts = []
        if not include_inactive:
            where_parts.append('project_period_status != ?')
            params.append(3)
        if not include_virtual:
            where_parts.append('COALESCE(is_virtual_cross_period, 0) = 0')
        if project_name:
            where_parts.append('project_name = ?')
            params.append(project_name)
        if where_parts:
            sql += ' WHERE ' + ' AND '.join(where_parts)
        sql += ' ORDER BY project_name, period_name, project_period_id'
        return self.execute_query(sql, tuple(params))

    def get_project_period(self, project_period_id):
        rows = self.execute_query(
            '''SELECT project_period_id, project_id, project_name, period_name, project_period_code, project_code, period_code,
                      land_area, total_building_area, above_ground_area, underground_area, floor_area, saleable_area, unsaleable_area,
                      is_virtual_cross_period, project_period_status, remark
               FROM project_period
               WHERE project_period_id = ?''',
            (project_period_id,))
        return rows[0] if rows else None

    def get_project_period_options(self, include_inactive=True, include_virtual=False, project_name=None):
        options = []
        for row in self.get_project_periods(
            include_inactive=include_inactive,
            include_virtual=include_virtual,
            project_name=project_name,
        ):
            name_parts = [row['project_name']]
            if row['period_name']:
                name_parts.append(row['period_name'])
            display_name = ' / '.join(name_parts)
            code = row['project_period_code']
            code_text = f' [{code}]' if code else ''
            options.append({
                'id': row['project_period_id'],
                'label': f'{display_name}{code_text} (ID:{row["project_period_id"]})',
                'row': row,
            })
        return options

    def get_project_names(self):
        rows = self.execute_query(
            '''SELECT DISTINCT project_name FROM project_period
               WHERE COALESCE(is_virtual_cross_period, 0) = 0
               ORDER BY project_name'''
        )
        return [row['project_name'] for row in rows if row['project_name']]

    def get_project_code_by_name(self, project_name):
        """Return the established code for an ordinary project, if one exists."""
        rows = self.execute_query(
            '''SELECT project_code FROM project_period
               WHERE project_name = ?
                 AND COALESCE(is_virtual_cross_period, 0) = 0
                 AND TRIM(COALESCE(project_code, '')) <> ''
               ORDER BY project_period_id
               LIMIT 1''',
            (str(project_name or '').strip(),),
        )
        return rows[0]['project_code'] if rows else ''

    def ensure_virtual_cross_period(self, project_name):
        name = str(project_name or '').strip()
        if not name:
            raise ValueError('项目名称不能为空')
        conn = self.connect()
        period_id = self._ensure_virtual_cross_period_conn(conn, name)
        conn.commit()
        return period_id

    def find_contracts_by_name(self, contract_name, exclude_contract_id=None):
        name = str(contract_name or '').strip()
        if not name:
            return []
        sql = '''SELECT contract_id, contract_no, contract_name, sign_date
                 FROM contract_master
                 WHERE contract_name = ?'''
        params = [name]
        if exclude_contract_id is not None:
            sql += ' AND contract_id != ?'
            params.append(exclude_contract_id)
        sql += ' ORDER BY contract_id DESC'
        return self.execute_query(sql, tuple(params))

    def find_contract_import_duplicates(
        self,
        contract_no,
        project_period_id,
        contract_name,
        contract_party_a='',
        contract_party_b='',
        sign_date='',
        contract_amount_origin=None,
    ):
        """Find existing contracts representing the same ledger-import row.

        Imported contract numbers are authoritative when present.  System-numbered
        contracts do not retain an external source number, so they are also matched
        by a stable business fingerprint scoped to their project period.
        """
        number = str(contract_no or '').strip()
        if number:
            matches = self.execute_query(
                '''SELECT contract_id, contract_no, contract_name
                   FROM contract_master WHERE contract_no = ?
                   ORDER BY contract_id DESC''',
                (number,),
            )
            if matches:
                return matches

        name = str(contract_name or '').strip()
        if not name or project_period_id is None:
            return []

        sql = '''SELECT contract_id, contract_no, contract_name
                 FROM contract_master
                 WHERE project_period_id = ? AND contract_name = ?'''
        params = [project_period_id, name]
        for column, value in (
            ('contract_party_a', contract_party_a),
            ('contract_party_b', contract_party_b),
            ('sign_date', sign_date),
        ):
            text = str(value or '').strip()
            if text:
                sql += f" AND COALESCE({column}, '') = ?"
                params.append(text)
        if contract_amount_origin not in (None, ''):
            sql += " AND ABS(COALESCE(contract_amount_origin, 0) - ?) < 0.005"
            params.append(float(contract_amount_origin))
        sql += ' ORDER BY contract_id DESC'
        return self.execute_query(sql, tuple(params))

    def project_period_code_exists(self, code, exclude_id=None):
        if not code:
            return False
        sql = 'SELECT 1 FROM project_period WHERE project_period_code = ?'
        params = [code]
        if exclude_id is not None:
            sql += ' AND project_period_id != ?'
            params.append(exclude_id)
        rows = self.execute_query(sql, tuple(params))
        return bool(rows)

    def table_exists(self, table_name):
        rows = self.execute_query(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        )
        return bool(rows)

    def table_columns(self, table_name):
        conn = self.connect()
        return {row['name'] for row in conn.execute(f'PRAGMA table_info({table_name})').fetchall()}

    def refresh_contract_rollups(self, contract_id=None):
        """Refresh conservative contract master rollups from stable downstream ledgers.

        Rules:
        - Dynamic amount = final settlement amount when a final settlement exists;
          otherwise cost-included amount + supplements that affect amount + changes.
        - Settlement amount = sum of settlement rows. If the business later defines a
          "latest settlement wins" rule, this is the single place to adjust it.
        - Confirmed output = sum of current confirmed output amounts.
        - Paid amount = sum of all recorded current application amounts.
        Missing downstream tables or columns are treated as zero.
        """
        if contract_id is None:
            contract_ids = [
                row['contract_id']
                for row in self.execute_query('SELECT contract_id FROM contract_master')
            ]
        else:
            contract_ids = [contract_id]

        refreshed = 0
        for cid in contract_ids:
            master = self.execute_query(
                '''SELECT contract_amount_origin, contract_amount_non_cost
                   FROM contract_master WHERE contract_id = ?''',
                (cid,),
            )
            if not master:
                continue

            signing_amount = float(master[0]['contract_amount_origin'] or 0)
            non_cost_amount = float(master[0]['contract_amount_non_cost'] or 0)
            cost_included_amount = signing_amount - non_cost_amount
            supplement_amount = self._sum_contract_supplements(cid)
            change_amount = self._sum_contract_changes(cid)
            settlement_amount = self._sum_contract_settlements(cid)
            final_settlement_amount = self._get_final_settlement_amount(cid)
            output_amount = self._sum_contract_confirmed_outputs(cid)
            paid_amount = self._sum_contract_paid_amounts(cid)
            dynamic_amount = (
                final_settlement_amount
                if final_settlement_amount is not None
                else cost_included_amount + supplement_amount + change_amount
            )

            self.execute_write(
                '''
                UPDATE contract_master
                SET contract_amount_dynamic = ?,
                    settlement_amount = ?,
                    output_amount_confirmed = ?,
                    paid_amount = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE contract_id = ?
                ''',
                (dynamic_amount, settlement_amount, output_amount, paid_amount, cid),
            )
            self._sync_downstream_contract_rollups(
                cid,
                supplement_amount,
                change_amount,
                settlement_amount,
                output_amount,
                paid_amount,
                dynamic_amount,
            )
            self.refresh_cross_allocation_rollups(
                cid,
                {
                    'contract_amount_origin': signing_amount,
                    'contract_amount_cost_included': cost_included_amount,
                    'supplement_amount': supplement_amount,
                    'change_amount': change_amount,
                    'settlement_amount': settlement_amount,
                    'final_settlement_amount': final_settlement_amount,
                    'application_amount': self._sum_contract_application_amounts(cid),
                    'output_amount_confirmed': output_amount,
                    'paid_amount': paid_amount,
                },
            )
            refreshed += 1
        return refreshed

    def ensure_cross_allocation_modes(self, cross_master_id):
        for field_key in CROSS_ALLOCATION_FIELDS:
            self.execute_write(
                '''INSERT OR IGNORE INTO contract_cross_allocation_mode
                   (cross_master_id, field_key, allocation_mode)
                   VALUES (?, ?, 'ratio')''',
                (cross_master_id, field_key),
            )

    def get_cross_allocation_modes(self, cross_master_id):
        self.ensure_cross_allocation_modes(cross_master_id)
        rows = self.execute_query(
            '''SELECT field_key, allocation_mode
               FROM contract_cross_allocation_mode
               WHERE cross_master_id = ?''',
            (cross_master_id,),
        )
        return {row['field_key']: row['allocation_mode'] for row in rows}

    def set_cross_allocation_mode(self, cross_master_id, field_key, allocation_mode):
        if field_key not in CROSS_ALLOCATION_FIELDS:
            raise ValueError('未知跨期分摊字段')
        if allocation_mode not in ('ratio', 'manual'):
            raise ValueError('分摊模式必须为 ratio 或 manual')
        self.execute_write(
            '''INSERT INTO contract_cross_allocation_mode
               (cross_master_id, field_key, allocation_mode, updated_at)
               VALUES (?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(cross_master_id, field_key) DO UPDATE SET
                   allocation_mode = excluded.allocation_mode,
                   updated_at = CURRENT_TIMESTAMP''',
            (cross_master_id, field_key, allocation_mode),
        )

    def refresh_cross_allocation_rollups(self, contract_id, source_amounts=None):
        if not self.table_exists('contract_cross_master'):
            return 0
        masters = self.execute_query(
            'SELECT cross_master_id FROM contract_cross_master WHERE contract_id = ?',
            (contract_id,),
        )
        if not masters:
            return 0
        if source_amounts is None:
            detail = self.get_contract_detail(contract_id)
            if not detail:
                return 0
            source_amounts = detail
        refreshed = 0
        for master in masters:
            cross_master_id = master['cross_master_id']
            modes = self.get_cross_allocation_modes(cross_master_id)
            allocations = self.execute_query(
                'SELECT * FROM contract_cross_allocation WHERE cross_master_id = ?',
                (cross_master_id,),
            )
            for allocation in allocations:
                ratio = float(allocation['allocation_ratio'] or 0) / 100
                updates = []
                params = []
                updates.append('allocated_origin_amount = ?')
                params.append(float(source_amounts.get('contract_amount_origin') or 0) * ratio)
                for field_key, (allocation_column, source_column) in CROSS_ALLOCATION_FIELDS.items():
                    if modes.get(field_key, 'ratio') == 'ratio':
                        updates.append(f'{allocation_column} = ?')
                        params.append(float(source_amounts.get(source_column) or 0) * ratio)
                if source_amounts.get('final_settlement_amount') is not None:
                    dynamic_amount = (
                        float(source_amounts['final_settlement_amount'] or 0) * ratio
                        if modes.get('settlement', 'ratio') == 'ratio'
                        else float(allocation['allocated_settlement_amount'] or 0)
                    )
                else:
                    dynamic_amount = (
                        float(allocation['allocated_cost_included_amount'] or 0)
                        + (float(source_amounts.get('supplement_amount') or 0) * ratio
                           if modes.get('supplement', 'ratio') == 'ratio'
                           else float(allocation['allocated_supplement_amount'] or 0))
                        + (float(source_amounts.get('change_amount') or 0) * ratio
                           if modes.get('change', 'ratio') == 'ratio'
                           else float(allocation['allocated_change_amount'] or 0))
                    )
                updates.append('allocated_dynamic_amount = ?')
                params.append(dynamic_amount)
                updates.append('updated_at = CURRENT_TIMESTAMP')
                params.append(allocation['allocation_id'])
                self.execute_write(
                    f'''UPDATE contract_cross_allocation
                        SET {', '.join(updates)}
                        WHERE allocation_id = ?''',
                    tuple(params),
                )
                refreshed += 1
        return refreshed

    def get_contract_detail(self, contract_id):
        """Return one contract with the read-only amounts used by the master view."""
        rows = self.execute_query(
            '''
            SELECT
                c.*,
                (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0))
                    AS contract_amount_cost_included,
                COALESCE(p.project_name, '') AS project_name,
                COALESCE(p.period_name, '') AS period_name,
                COALESCE(p.project_period_code, '') AS project_period_code,
                COALESCE(s.supplement_amount, 0) AS supplement_amount,
                COALESCE(ch.change_amount, 0) AS change_amount,
                COALESCE(pay.application_amount, 0) AS application_amount,
                CASE COALESCE(c.is_cross_period, 0) WHEN 1 THEN '是' ELSE '否' END
                    AS is_cross_period_label,
                CASE c.performance_status WHEN 0 THEN '履行中' WHEN 1 THEN '履约结束'
                    WHEN 2 THEN '违约结束' WHEN 3 THEN '已终止' ELSE '' END
                    AS performance_status_label,
                CASE c.settlement_status WHEN 0 THEN '未结算' WHEN 1 THEN '结算中'
                    WHEN 2 THEN '已结算' WHEN 3 THEN '无需结算' ELSE '' END AS settlement_status_label,
                CASE c.settlement_required WHEN 1 THEN '是' WHEN 0 THEN '否' ELSE '' END
                    AS settlement_required_label,
                CASE c.recognition_status WHEN 0 THEN '待识别' WHEN 1 THEN '识别中'
                    WHEN 2 THEN '识别成功' WHEN 3 THEN '识别失败' ELSE '' END
                    AS recognition_status_label,
                CASE c.ocr_review_status WHEN 0 THEN '待人工复核' WHEN 1 THEN '已复核完成' ELSE '' END
                    AS ocr_review_status_label,
                CASE c.data_source WHEN 1 THEN '人工录入' WHEN 2 THEN '自动识别' ELSE '' END
                    AS data_source_label
            FROM contract_master c
            LEFT JOIN project_period p ON p.project_period_id = c.project_period_id
            LEFT JOIN (
                SELECT contract_id, SUM(supplement_amount) AS supplement_amount
                FROM contract_supplement
                WHERE COALESCE(affects_origin_amount, 1) = 1
                GROUP BY contract_id
            ) s ON s.contract_id = c.contract_id
            LEFT JOIN (
                SELECT contract_id, SUM(change_amount) AS change_amount
                FROM contract_change
                GROUP BY contract_id
            ) ch ON ch.contract_id = c.contract_id
            LEFT JOIN (
                SELECT contract_id, SUM(current_application_amount) AS application_amount
                FROM contract_payment
                GROUP BY contract_id
            ) pay ON pay.contract_id = c.contract_id
            WHERE c.contract_id = ?
            ''',
            (contract_id,),
        )
        return rows[0] if rows else None

    def get_contract_master_list_rows(self):
        """Return the persisted master-list projection without recalculating rollups.

        Contract saves already refresh their affected contract's rollups.  Keeping this
        read path side-effect free is important: opening the ledger is a navigation
        action and must not turn into one full write transaction per contract.
        """
        return self.execute_query(
            '''SELECT c.contract_id, c.contract_no, c.contract_name, c.contract_party_b,
                      COALESCE(p.project_name, '') AS project_name,
                      COALESCE(p.period_name, '') AS period_name,
                      COALESCE(p.project_name, '') || CASE WHEN COALESCE(p.period_name, '') = '' THEN '' ELSE ' / ' || p.period_name END AS project_period,
                      COALESCE(c.cost_category, '建安成本') AS cost_category,
                      c.sign_date, c.contract_amount_origin,
                      (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
                      c.contract_amount_dynamic,
                      CASE c.performance_status WHEN 0 THEN '履行中' WHEN 1 THEN '履约结束'
                        WHEN 2 THEN '违约结束' WHEN 3 THEN '已终止' ELSE '' END AS performance_status,
                      c.created_at, c.updated_at, c.ocr_review_status, c.recognition_risk_summary
               FROM contract_master c
               LEFT JOIN project_period p ON p.project_period_id = c.project_period_id
               ORDER BY c.contract_id DESC'''
        )

    def get_contract_statistics_rows(
        self,
        statistics_scope='project_period',
        project_period_id=None,
        project_name=None,
        period_name=None,
        performance_status=None,
        settlement_status=None,
        cost_category=None,
        refresh_rollups=True,
    ):
        """Return normalized contract rows for contract- or project-period statistics."""
        if refresh_rollups:
            self.refresh_contract_rollups()
        if statistics_scope not in ('contract', 'project_period'):
            raise ValueError('统计口径必须为 contract 或 project_period')

        filters = []
        params = []
        def add_filter(column, value, cast=None):
            if value is None:
                return
            values = list(value) if isinstance(value, (list, tuple, set)) else [value]
            if not values:
                return
            placeholders = ', '.join('?' for _ in values)
            filters.append(f'{column} IN ({placeholders})')
            params.extend(cast(item) if cast else item for item in values)

        add_filter('c.performance_status', performance_status, int)
        add_filter('c.settlement_status', settlement_status, int)
        add_filter("COALESCE(c.cost_category, '建安成本')", cost_category)
        contract_where = (' AND ' + ' AND '.join(filters)) if filters else ''

        project_filters = []
        project_params = []
        def add_project_filter(column, value):
            if value is None:
                return
            values = list(value) if isinstance(value, (list, tuple, set)) else [value]
            if not values:
                return
            placeholders = ', '.join('?' for _ in values)
            project_filters.append(f'{column} IN ({placeholders})')
            project_params.extend(values)

        add_project_filter('p.project_name', project_name)
        add_project_filter('COALESCE(p.period_name, \'\')', period_name)
        project_where = (' AND ' + ' AND '.join(project_filters)) if project_filters else ''
        period_filter = ''
        period_id_params = []
        if project_period_id not in (None, '', 'all'):
            period_filter = ' AND p.project_period_id = ?'
            period_id_params.append(int(project_period_id))

        if statistics_scope == 'contract':
            rows = self.execute_query(
                f'''SELECT c.contract_id, c.contract_no, c.contract_name, c.project_period_id,
                           p.project_name, p.period_name,
                           c.contract_amount_origin,
                           COALESCE(c.contract_amount_non_cost, 0) AS contract_amount_non_cost,
                           (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
                           c.contract_amount_dynamic,
                           COALESCE(c.cost_category, '建安成本') AS cost_category,
                           c.settlement_amount, c.output_amount_confirmed, c.paid_amount,
                           c.performance_status, c.settlement_required, c.settlement_status,
                           c.contract_party_a, c.contract_party_b, c.sign_date,
                           c.start_date, c.end_date, c.created_at, c.updated_at,
                           COALESCE(c.is_cross_period, 0) AS is_cross_period
                    FROM contract_master c
                    JOIN project_period p ON p.project_period_id = c.project_period_id
                    WHERE 1 = 1 {contract_where}{project_where}
                    ORDER BY c.updated_at DESC, c.contract_id DESC''',
                tuple(params + project_params),
            )
            normalized = []
            for row in rows:
                detail = self.get_contract_detail(row['contract_id']) or {}
                normalized.append({
                    **row,
                    'supplement_amount': detail.get('supplement_amount', 0),
                    'change_amount': detail.get('change_amount', 0),
                    'application_amount': detail.get('application_amount', 0),
                })
            return normalized

        period_params = list(params + project_params + period_id_params)

        non_cross = self.execute_query(
            f'''SELECT c.contract_id, c.contract_no, c.contract_name, c.project_period_id,
                       p.project_name, p.period_name,
                       c.contract_amount_origin,
                       COALESCE(c.contract_amount_non_cost, 0) AS contract_amount_non_cost,
                       (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
                       c.contract_amount_dynamic,
                       COALESCE(c.cost_category, '建安成本') AS cost_category,
                       c.settlement_amount, c.output_amount_confirmed, c.paid_amount,
                       c.performance_status, c.settlement_required, c.settlement_status,
                       c.contract_party_a, c.contract_party_b, c.sign_date,
                       c.start_date, c.end_date, c.created_at, c.updated_at,
                       0 AS is_cross_period
                FROM contract_master c
                JOIN project_period p ON p.project_period_id = c.project_period_id
                WHERE COALESCE(c.is_cross_period, 0) = 0
                  AND COALESCE(p.is_virtual_cross_period, 0) = 0
                  {contract_where}{project_where}{period_filter}''',
            tuple(period_params),
        )
        normalized = []
        for row in non_cross:
            detail = self.get_contract_detail(row['contract_id']) or {}
            normalized.append({
                **row,
                'supplement_amount': detail.get('supplement_amount', 0),
                'change_amount': detail.get('change_amount', 0),
                'application_amount': detail.get('application_amount', 0),
            })

        cross_rows = self.execute_query(
            f'''SELECT c.contract_id, c.contract_no, c.contract_name,
                       a.project_period_id, p.project_name, p.period_name,
                       COALESCE(c.cost_category, '建安成本') AS cost_category,
                       a.allocated_origin_amount AS contract_amount_origin,
                       (COALESCE(a.allocated_origin_amount, 0) - COALESCE(a.allocated_cost_included_amount, 0)) AS contract_amount_non_cost,
                       COALESCE(a.allocated_cost_included_amount, 0) AS contract_amount_cost_included,
                       a.allocated_dynamic_amount AS contract_amount_dynamic,
                       a.allocated_settlement_amount AS settlement_amount,
                       a.allocated_confirmed_output_amount AS output_amount_confirmed,
                       a.allocated_paid_amount AS paid_amount,
                       a.allocated_supplement_amount AS supplement_amount,
                       a.allocated_change_amount AS change_amount,
                       a.allocated_output_amount AS application_amount,
                       c.performance_status, c.settlement_required, c.settlement_status,
                       c.contract_party_a, c.contract_party_b, c.sign_date,
                       c.start_date, c.end_date, c.created_at, c.updated_at,
                       1 AS is_cross_period
                FROM contract_cross_allocation a
                JOIN contract_cross_master m ON m.cross_master_id = a.cross_master_id
                JOIN contract_master c ON c.contract_id = m.contract_id
                JOIN project_period p ON p.project_period_id = a.project_period_id
                WHERE COALESCE(c.is_cross_period, 0) = 1
                  AND COALESCE(p.is_virtual_cross_period, 0) = 0
                  {contract_where}{project_where}{period_filter}''',
            tuple(period_params),
        )
        return normalized + cross_rows

    def _sum_optional(self, table_name, amount_column, contract_id, where='1 = 1', params=()):
        if not self.table_exists(table_name):
            return 0.0
        columns = self.table_columns(table_name)
        if 'contract_id' not in columns or amount_column not in columns:
            return 0.0
        rows = self.execute_query(
            f'''
            SELECT COALESCE(SUM({amount_column}), 0) AS total
            FROM {table_name}
            WHERE contract_id = ? AND {where}
            ''',
            (contract_id,) + tuple(params),
        )
        return float(rows[0]['total'] or 0)

    def _sum_contract_supplements(self, contract_id):
        if not self.table_exists('contract_supplement'):
            return 0.0
        columns = self.table_columns('contract_supplement')
        where_parts = []
        if 'affects_origin_amount' in columns:
            where_parts.append('COALESCE(affects_origin_amount, 1) = 1')
        where = ' AND '.join(where_parts) if where_parts else '1 = 1'
        return self._sum_optional('contract_supplement', 'supplement_amount', contract_id, where)

    def _sum_contract_changes(self, contract_id):
        if not self.table_exists('contract_change'):
            return 0.0
        return self._sum_optional('contract_change', 'change_amount', contract_id)

    def _sum_contract_settlements(self, contract_id):
        return self._sum_optional('contract_settlement', 'settlement_amount', contract_id)

    def _get_final_settlement_amount(self, contract_id):
        """Return the final-settlement amount, preserving zero as a valid result."""
        if not self.table_exists('contract_settlement'):
            return None
        columns = self.table_columns('contract_settlement')
        if 'settlement_type' not in columns:
            return None
        rows = self.execute_query(
            '''SELECT settlement_amount
               FROM contract_settlement
               WHERE contract_id = ? AND settlement_type = 2
               LIMIT 1''',
            (contract_id,),
        )
        return float(rows[0]['settlement_amount'] or 0) if rows else None

    def _sum_contract_confirmed_outputs(self, contract_id):
        return self._sum_optional(
            'contract_payment',
            'current_confirmed_output_amount',
            contract_id,
        )

    def _sum_contract_application_amounts(self, contract_id):
        return self._sum_optional(
            'contract_payment',
            'current_application_amount',
            contract_id,
        )

    def _sum_contract_paid_amounts(self, contract_id):
        if not self.table_exists('contract_payment'):
            return 0.0
        return self._sum_optional(
            'contract_payment',
            'current_application_amount',
            contract_id,
        )

    def _sync_downstream_contract_rollups(
        self,
        contract_id,
        supplement_amount,
        change_amount,
        settlement_amount,
        output_amount,
        paid_amount,
        dynamic_amount,
    ):
        if self.table_exists('contract_non_cross'):
            self.execute_write(
                '''
                UPDATE contract_non_cross
                SET supplement_amount = ?,
                    change_amount = ?,
                    calculated_settlement_amount = ?,
                    calculated_confirmed_output_amount = ?,
                    calculated_paid_amount = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE contract_id = ?
                ''',
                (
                    supplement_amount,
                    change_amount,
                    settlement_amount,
                    output_amount,
                    paid_amount,
                    contract_id,
                ),
            )
        if self.table_exists('contract_cross_master'):
            self.execute_write(
                '''
                UPDATE contract_cross_master
                SET dynamic_contract_amount = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE contract_id = ?
                ''',
                (dynamic_amount, contract_id),
            )

    def search_contracts(self, keyword, limit=100):
        text = str(keyword or '').strip()
        if not text:
            return []
        like = f'%{text}%'
        return self.execute_query(
            '''
            SELECT
                c.contract_id,
                c.contract_no,
                c.contract_name,
                p.project_name,
                p.period_name,
                c.contract_amount_origin,
                COALESCE(c.contract_amount_non_cost, 0) AS contract_amount_non_cost,
                (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
                c.contract_amount_dynamic,
                c.settlement_amount,
                c.output_amount_confirmed,
                c.paid_amount
            FROM contract_master c
            JOIN project_period p ON p.project_period_id = c.project_period_id
            WHERE c.contract_no LIKE ?
               OR c.contract_name LIKE ?
               OR p.project_name LIKE ?
               OR COALESCE(p.period_name, '') LIKE ?
            ORDER BY c.contract_id DESC
            LIMIT ?
            ''',
            (like, like, like, like, int(limit)),
        )

    def get_contract_export_rows(self):
        return self.execute_query(
            '''
            SELECT
                c.contract_id,
                c.contract_no,
                c.contract_name,
                p.project_name,
                p.period_name,
                c.contract_amount_origin,
                c.contract_amount_dynamic,
                c.settlement_amount,
                c.output_amount_confirmed,
                c.paid_amount,
                c.contract_party_a,
                c.contract_party_b,
                c.sign_date,
                c.start_date,
                c.end_date
            FROM contract_master c
            JOIN project_period p ON p.project_period_id = c.project_period_id
            ORDER BY c.contract_id DESC
            '''
        )

    def get_contract_export_field_catalog(self):
        """Return selectable contract export fields without exposing SQL internals."""
        return [
            {
                'key': field['key'],
                'label': field['label'],
                'default': field['default'],
                'kind': field.get('kind', 'text'),
            }
            for field in CONTRACT_EXPORT_FIELDS
        ]

    def build_contract_export_preview(self, selected_fields, filters=None, rollup_options=None):
        """Build a contract summary export preview from selected fields and filters.

        The first export center version intentionally keeps the rollup options
        conservative and aligned with refresh_contract_rollups().
        """
        del rollup_options
        self.refresh_contract_rollups()
        selected_fields = list(selected_fields or [])
        field_map = {field['key']: field for field in CONTRACT_EXPORT_FIELDS}
        unknown_fields = [key for key in selected_fields if key not in field_map]
        if unknown_fields:
            raise ValueError(f'未知导出字段: {", ".join(unknown_fields)}')
        if not selected_fields:
            raise ValueError('请至少选择一个导出字段')

        select_parts = [
            f'{field_map[key]["expr"]} AS {key}'
            for key in selected_fields
        ]
        where_parts = []
        params = []
        filters = filters or {}

        contract_keyword = str(filters.get('contract_keyword') or '').strip()
        if contract_keyword:
            where_parts.append('(c.contract_no LIKE ? OR c.contract_name LIKE ?)')
            like = f'%{contract_keyword}%'
            params.extend([like, like])

        project_keyword = str(filters.get('project_keyword') or '').strip()
        if project_keyword:
            where_parts.append('(p.project_name LIKE ? OR COALESCE(p.period_name, "") LIKE ?)')
            like = f'%{project_keyword}%'
            params.extend([like, like])

        cost_category = str(filters.get('cost_category') or '').strip()
        if cost_category:
            where_parts.append("COALESCE(c.cost_category, '建安成本') = ?")
            params.append(cost_category)

        project_name = str(filters.get('project_name') or '').strip()
        if project_name:
            where_parts.append('p.project_name = ?')
            params.append(project_name)

        project_period_id = filters.get('project_period_id')
        if project_period_id not in (None, '', 'all'):
            where_parts.append('p.project_period_id = ?')
            params.append(int(project_period_id))

        party_a_keyword = str(filters.get('party_a_keyword') or '').strip()
        if party_a_keyword:
            where_parts.append("COALESCE(c.contract_party_a, '') LIKE ?")
            params.append(f'%{party_a_keyword}%')

        party_b_keyword = str(filters.get('party_b_keyword') or '').strip()
        if party_b_keyword:
            where_parts.append("COALESCE(c.contract_party_b, '') LIKE ?")
            params.append(f'%{party_b_keyword}%')

        sign_date_from = str(filters.get('sign_date_from') or '').strip()
        sign_date_to = str(filters.get('sign_date_to') or '').strip()
        try:
            parsed_date_from = date.fromisoformat(sign_date_from) if sign_date_from else None
            parsed_date_to = date.fromisoformat(sign_date_to) if sign_date_to else None
        except ValueError as exc:
            raise ValueError('签约日期格式应为 YYYY-MM-DD') from exc
        if parsed_date_from and parsed_date_to and parsed_date_from > parsed_date_to:
            raise ValueError('签约日期起始日期不能晚于结束日期')
        if sign_date_from:
            where_parts.append('date(c.sign_date) >= date(?)')
            params.append(sign_date_from)
        if sign_date_to:
            where_parts.append('date(c.sign_date) <= date(?)')
            params.append(sign_date_to)

        is_cross_period = filters.get('is_cross_period')
        if is_cross_period not in (None, '', 'all'):
            where_parts.append('COALESCE(c.is_cross_period, 0) = ?')
            params.append(int(is_cross_period))

        performance_status = filters.get('performance_status')
        if performance_status not in (None, '', 'all'):
            where_parts.append('c.performance_status = ?')
            params.append(int(performance_status))

        settlement_status = filters.get('settlement_status')
        if settlement_status not in (None, '', 'all'):
            where_parts.append('c.settlement_status = ?')
            params.append(int(settlement_status))

        settlement_required = filters.get('settlement_required')
        if settlement_required == 'unset':
            where_parts.append('c.settlement_required IS NULL')
        elif settlement_required not in (None, '', 'all'):
            where_parts.append('c.settlement_required = ?')
            params.append(int(settlement_required))

        statistics_scope = filters.get('statistics_scope')
        if statistics_scope in ('contract', 'project_period'):
            statistic_rows = self.get_contract_statistics_rows(
                statistics_scope=statistics_scope,
                project_period_id=project_period_id if statistics_scope == 'project_period' else None,
                performance_status=performance_status if performance_status not in (None, '', 'all') else None,
                settlement_status=settlement_status if settlement_status not in (None, '', 'all') else None,
            )
            filtered_rows = []
            for row in statistic_rows:
                if contract_keyword and contract_keyword.lower() not in (
                    f'{row.get("contract_no", "")} {row.get("contract_name", "")}'.lower()
                ):
                    continue
                if project_keyword and not project_period_keyword_matches(
                    row.get('project_name'), row.get('period_name'), project_keyword
                ):
                    continue
                if cost_category and (row.get('cost_category') or '建安成本') != cost_category:
                    continue
                if project_name and row.get('project_name') != project_name:
                    continue
                if party_a_keyword and party_a_keyword.lower() not in str(row.get('contract_party_a') or '').lower():
                    continue
                if party_b_keyword and party_b_keyword.lower() not in str(row.get('contract_party_b') or '').lower():
                    continue
                if settlement_required == 'unset' and row.get('settlement_required') is not None:
                    continue
                if settlement_required not in (None, '', 'all', 'unset') and int(
                    row.get('settlement_required') or 0
                ) != int(settlement_required):
                    continue
                if is_cross_period not in (None, '', 'all') and int(row.get('is_cross_period') or 0) != int(is_cross_period):
                    continue
                if sign_date_from and str(row.get('sign_date') or '') < sign_date_from:
                    continue
                if sign_date_to and str(row.get('sign_date') or '') > sign_date_to:
                    continue
                row = {
                    **row,
                    'is_cross_period_label': '是' if row.get('is_cross_period') else '否',
                    'performance_status_label': {0: '履行中', 1: '履约结束', 2: '违约结束', 3: '已终止'}.get(row.get('performance_status'), ''),
                    'settlement_status_label': {0: '未结算', 1: '结算中', 2: '已结算', 3: '无需结算'}.get(row.get('settlement_status'), ''),
                    'settlement_required_label': {1: '是', 0: '否'}.get(row.get('settlement_required'), ''),
                }
                filtered_rows.append({key: row.get(key, '') for key in selected_fields})
            fields = [
                {
                    'key': field_map[key]['key'],
                    'label': field_map[key]['label'],
                    'default': field_map[key]['default'],
                    'kind': field_map[key].get('kind', 'text'),
                }
                for key in selected_fields
            ]
            return {'fields': fields, 'rows': filtered_rows}

        where_sql = f'WHERE {" AND ".join(where_parts)}' if where_parts else ''
        rows = self.execute_query(
            f'''
            SELECT {", ".join(select_parts)}
            FROM contract_master c
            JOIN project_period p ON p.project_period_id = c.project_period_id
            {where_sql}
            ORDER BY c.contract_id DESC
            ''',
            tuple(params),
        )
        fields = [
            {
                'key': field_map[key]['key'],
                'label': field_map[key]['label'],
                'default': field_map[key]['default'],
                'kind': field_map[key].get('kind', 'text'),
            }
            for key in selected_fields
        ]
        return {'fields': fields, 'rows': rows}


db = DatabaseManager()
