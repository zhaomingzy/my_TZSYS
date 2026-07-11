import sqlite3
import os
from datetime import date

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DB_PATH = os.path.join(PROJECT_ROOT, 'data', 'ledger.db')
SCHEMA_PATH = os.path.join(PROJECT_ROOT, 'db_schema.sql')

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
        'label': '原始金额',
        'expr': 'c.contract_amount_origin',
        'default': True,
    },
    {
        'key': 'contract_amount_dynamic',
        'label': '动态金额',
        'expr': 'c.contract_amount_dynamic',
        'default': True,
    },
    {
        'key': 'settlement_amount',
        'label': '结算金额',
        'expr': 'c.settlement_amount',
        'default': True,
    },
    {
        'key': 'output_amount_confirmed',
        'label': '确认产值',
        'expr': 'c.output_amount_confirmed',
        'default': True,
    },
    {
        'key': 'paid_amount',
        'label': '已付金额',
        'expr': 'c.paid_amount',
        'default': True,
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
    },
    {
        'key': 'start_date',
        'label': '开始日期',
        'expr': "COALESCE(c.start_date, '')",
        'default': False,
    },
    {
        'key': 'end_date',
        'label': '结束日期',
        'expr': "COALESCE(c.end_date, '')",
        'default': False,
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
            "WHEN 2 THEN '已结算' ELSE '' END"
        ),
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

        with open(SCHEMA_PATH, 'r', encoding='utf-8') as schema_file:
            conn.executescript(schema_file.read())

        conn.execute('PRAGMA foreign_keys = ON')
        conn.commit()
        self._initialized = True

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

    def get_project_periods(self, include_inactive=True):
        """Return project periods for selectors and ledger references."""
        sql = '''
            SELECT project_period_id, project_name, period_name, project_period_code,
                   project_period_status, remark
            FROM project_period
        '''
        params = ()
        if not include_inactive:
            sql += ' WHERE project_period_status != ?'
            params = (3,)
        sql += ' ORDER BY project_name, period_name, project_period_id'
        return self.execute_query(sql, params)

    def get_project_period(self, project_period_id):
        rows = self.execute_query(
            '''SELECT project_period_id, project_name, period_name, project_period_code,
                      project_period_status, remark
               FROM project_period
               WHERE project_period_id = ?''',
            (project_period_id,))
        return rows[0] if rows else None

    def get_project_period_options(self, include_inactive=True):
        options = []
        for row in self.get_project_periods(include_inactive=include_inactive):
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
        - Dynamic amount = original amount + effective supplements that affect amount
          + approved changes.
        - Settlement amount = sum of settlement rows. If the business later defines a
          "latest settlement wins" rule, this is the single place to adjust it.
        - Confirmed output = sum of current confirmed output amounts.
        - Paid amount = sum of current application amounts with payment_status = 2.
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
                'SELECT contract_amount_origin FROM contract_master WHERE contract_id = ?',
                (cid,),
            )
            if not master:
                continue

            origin_amount = float(master[0]['contract_amount_origin'] or 0)
            supplement_amount = self._sum_contract_supplements(cid)
            change_amount = self._sum_contract_changes(cid)
            settlement_amount = self._sum_contract_settlements(cid)
            output_amount = self._sum_contract_confirmed_outputs(cid)
            paid_amount = self._sum_contract_paid_amounts(cid)
            dynamic_amount = origin_amount + supplement_amount + change_amount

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
            refreshed += 1
        return refreshed

    def get_contract_detail(self, contract_id):
        """Return one contract with the read-only amounts used by the master view."""
        rows = self.execute_query(
            '''
            SELECT
                c.*,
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
                    WHEN 2 THEN '已结算' ELSE '' END AS settlement_status_label,
                CASE c.recognition_status WHEN 0 THEN '待识别' WHEN 1 THEN '识别中'
                    WHEN 2 THEN '识别成功' WHEN 3 THEN '识别失败' ELSE '' END
                    AS recognition_status_label,
                CASE c.data_source WHEN 1 THEN '人工录入' WHEN 2 THEN '自动识别' ELSE '' END
                    AS data_source_label
            FROM contract_master c
            LEFT JOIN project_period p ON p.project_period_id = c.project_period_id
            LEFT JOIN (
                SELECT contract_id, SUM(supplement_amount) AS supplement_amount
                FROM contract_supplement
                WHERE COALESCE(status, 1) = 1 AND COALESCE(affects_origin_amount, 1) = 1
                GROUP BY contract_id
            ) s ON s.contract_id = c.contract_id
            LEFT JOIN (
                SELECT contract_id, SUM(change_amount) AS change_amount
                FROM contract_change
                WHERE approval_status = 2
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
        if 'status' in columns:
            where_parts.append('COALESCE(status, 1) = 1')
        if 'affects_origin_amount' in columns:
            where_parts.append('COALESCE(affects_origin_amount, 1) = 1')
        where = ' AND '.join(where_parts) if where_parts else '1 = 1'
        return self._sum_optional('contract_supplement', 'supplement_amount', contract_id, where)

    def _sum_contract_changes(self, contract_id):
        if not self.table_exists('contract_change'):
            return 0.0
        columns = self.table_columns('contract_change')
        where = 'approval_status = 2' if 'approval_status' in columns else '1 = 1'
        return self._sum_optional('contract_change', 'change_amount', contract_id, where)

    def _sum_contract_settlements(self, contract_id):
        return self._sum_optional('contract_settlement', 'settlement_amount', contract_id)

    def _sum_contract_confirmed_outputs(self, contract_id):
        return self._sum_optional(
            'contract_payment',
            'current_confirmed_output_amount',
            contract_id,
        )

    def _sum_contract_paid_amounts(self, contract_id):
        if not self.table_exists('contract_payment'):
            return 0.0
        columns = self.table_columns('contract_payment')
        where = 'payment_status = 2' if 'payment_status' in columns else '1 = 1'
        return self._sum_optional(
            'contract_payment',
            'current_application_amount',
            contract_id,
            where,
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

        project_name = str(filters.get('project_name') or '').strip()
        if project_name:
            where_parts.append('p.project_name = ?')
            params.append(project_name)

        project_period_id = filters.get('project_period_id')
        if project_period_id not in (None, '', 'all'):
            where_parts.append('p.project_period_id = ?')
            params.append(int(project_period_id))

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
            }
            for key in selected_fields
        ]
        return {'fields': fields, 'rows': rows}


db = DatabaseManager()
