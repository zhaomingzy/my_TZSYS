import argparse
import os
import sys


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DB_PATH, DatabaseManager


EXPECTED_TABLES = {
    'project',
    'project_period',
    'number_registry',
    'contract_master',
    'contract_cross_master',
    'contract_cross_allocation',
    'contract_cross_allocation_mode',
    'contract_supplement',
    'contract_change',
    'contract_settlement',
    'contract_payment',
    'attachment',
    'dict_config',
}

EXPECTED_DICT_COUNTS = {
    'approval_status': 4,
    'data_source': 2,
    'payment_status': 4,
    'performance_status': 4,
    'project_period_status': 3,
    'recognition_status': 4,
    'settlement_status': 4,
}


def fail(message):
    print(f'[FAIL] {message}')
    return 1


def ok(message):
    print(f'[ OK ] {message}')


def main():
    parser = argparse.ArgumentParser(description='Validate ledger database schema and seed data.')
    parser.add_argument('--db', default=DB_PATH, help='SQLite database path')
    args = parser.parse_args()

    db = DatabaseManager(args.db)
    try:
        conn = db.connect()

        foreign_keys = conn.execute('PRAGMA foreign_keys').fetchone()[0]
        if foreign_keys != 1:
            return fail('foreign key enforcement is disabled')
        ok('foreign key enforcement is enabled')

        tables = {
            row['name']
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        missing_tables = sorted(EXPECTED_TABLES - tables)
        if missing_tables:
            return fail('missing tables: ' + ', '.join(missing_tables))
        ok(f'all expected tables exist ({len(EXPECTED_TABLES)})')

        duplicate_dicts = conn.execute(
            '''
            SELECT COUNT(*) AS cnt
            FROM (
                SELECT dict_group, dict_value, COUNT(*) AS row_count
                FROM dict_config
                GROUP BY dict_group, dict_value
                HAVING row_count > 1
            )
            '''
        ).fetchone()['cnt']
        if duplicate_dicts:
            return fail(f'dict_config has duplicate group/value rows: {duplicate_dicts}')
        ok('dict_config has no duplicate group/value rows')

        actual_counts = {
            row['dict_group']: row['cnt']
            for row in conn.execute(
                '''
                SELECT dict_group, COUNT(*) AS cnt
                FROM dict_config
                GROUP BY dict_group
                '''
            ).fetchall()
        }
        if actual_counts != EXPECTED_DICT_COUNTS:
            return fail(f'dict counts mismatch: expected {EXPECTED_DICT_COUNTS}, got {actual_counts}')
        ok(f'dictionary seed data is complete ({sum(actual_counts.values())} rows)')

        index_rows = conn.execute('PRAGMA index_list(dict_config)').fetchall()
        has_group_value_unique = False
        has_dict_key_unique = False
        for index in index_rows:
            if not index['unique']:
                continue
            columns = [
                row['name']
                for row in conn.execute(f"PRAGMA index_info('{index['name']}')").fetchall()
            ]
            if columns == ['dict_group', 'dict_value']:
                has_group_value_unique = True
            if columns == ['dict_key']:
                has_dict_key_unique = True
        if not has_group_value_unique:
            return fail('dict_config is missing UNIQUE(dict_group, dict_value)')
        ok('dict_config has UNIQUE(dict_group, dict_value)')

        if has_dict_key_unique:
            return fail('dict_config still has legacy UNIQUE(dict_key)')
        ok('dict_config does not have legacy UNIQUE(dict_key)')

        print(f'Database validated: {os.path.abspath(args.db)}')
        return 0
    finally:
        db.close()


if __name__ == '__main__':
    raise SystemExit(main())
