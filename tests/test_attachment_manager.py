import os
import sys
import tempfile
import unittest
from datetime import datetime


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.attachment_manager import (
    create_attachment_record,
    delete_attachment_record,
    get_file_metadata,
    list_attachments,
)
from src.models.db_manager import DatabaseManager


class AttachmentManagerTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.upload_dir = os.path.join(self.temp_dir.name, 'files')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def write_source_file(self, file_name, content):
        path = os.path.join(self.temp_dir.name, file_name)
        with open(path, 'wb') as f:
            f.write(content)
        return path

    def get_attachment(self, attachment_id):
        rows = self.db.execute_query(
            'SELECT * FROM attachment WHERE attachment_id = ?',
            (attachment_id,),
        )
        return rows[0] if rows else None

    def test_file_metadata_is_extracted_from_source_file(self):
        source_path = self.write_source_file('contract.pdf', b'abc123')

        metadata = get_file_metadata(source_path)

        self.assertEqual(metadata['file_name'], 'contract.pdf')
        self.assertEqual(metadata['file_type'], 'PDF')
        self.assertEqual(metadata['file_size'], 6)

    def test_attachment_is_copied_and_inserted(self):
        source_path = self.write_source_file('contract.docx', b'doc-content')

        result = create_attachment_record(
            source_path,
            related_table='contract_master',
            related_id=12,
            description='合同主档附件',
            upload_dir=self.upload_dir,
            database=self.db,
            now=datetime(2026, 7, 9),
        )

        row = self.get_attachment(result['attachment_id'])
        self.assertIsNotNone(row)
        self.assertEqual(row['file_name'], 'contract.docx')
        self.assertEqual(row['file_type'], 'Word')
        self.assertEqual(row['file_size'], len(b'doc-content'))
        self.assertEqual(row['related_table'], 'contract_master')
        self.assertEqual(row['related_id'], 12)
        self.assertEqual(row['description'], '合同主档附件')
        self.assertTrue(os.path.exists(row['file_path']))
        self.assertIn(os.path.join('files', '20260709'), row['file_path'])

    def test_unrelated_upload_allows_empty_related_id(self):
        source_path = self.write_source_file('pending.txt', b'pending')

        result = create_attachment_record(
            source_path,
            related_table='unlinked_upload',
            related_id=None,
            upload_dir=self.upload_dir,
            database=self.db,
            now=datetime(2026, 7, 9),
        )

        row = self.get_attachment(result['attachment_id'])
        self.assertEqual(row['related_table'], 'unlinked_upload')
        self.assertIsNone(row['related_id'])

    def test_duplicate_file_names_are_suffixed(self):
        source_path = self.write_source_file('same.pdf', b'first')

        first = create_attachment_record(
            source_path,
            related_table='unlinked_upload',
            upload_dir=self.upload_dir,
            database=self.db,
            now=datetime(2026, 7, 9),
        )
        second = create_attachment_record(
            source_path,
            related_table='unlinked_upload',
            upload_dir=self.upload_dir,
            database=self.db,
            now=datetime(2026, 7, 9),
        )

        self.assertEqual(first['file_name'], 'same.pdf')
        self.assertEqual(second['file_name'], 'same_1.pdf')
        self.assertNotEqual(first['file_path'], second['file_path'])
        self.assertTrue(os.path.exists(first['file_path']))
        self.assertTrue(os.path.exists(second['file_path']))

    def test_list_attachments_returns_rows_for_related_record(self):
        first_path = self.write_source_file('a.pdf', b'a')
        second_path = self.write_source_file('b.pdf', b'bb')
        create_attachment_record(
            first_path,
            related_table='contract_master',
            related_id=9,
            upload_dir=self.upload_dir,
            database=self.db,
            now=datetime(2026, 7, 9),
        )
        create_attachment_record(
            second_path,
            related_table='contract_master',
            related_id=9,
            upload_dir=self.upload_dir,
            database=self.db,
            now=datetime(2026, 7, 9),
        )

        attachments = list_attachments('contract_master', 9, database=self.db)

        self.assertEqual(len(attachments), 2)
        self.assertEqual({row['file_name'] for row in attachments}, {'a.pdf', 'b.pdf'})

    def test_delete_attachment_removes_record_and_managed_file(self):
        source_path = self.write_source_file('remove-me.pdf', b'remove')
        created = create_attachment_record(
            source_path,
            related_table='contract_master',
            related_id=9,
            upload_dir=self.upload_dir,
            database=self.db,
            now=datetime(2026, 7, 9),
        )

        deleted = delete_attachment_record(created['attachment_id'], database=self.db)

        self.assertIsNotNone(deleted)
        self.assertTrue(deleted['file_removed'])
        self.assertIsNone(self.get_attachment(created['attachment_id']))
        self.assertFalse(os.path.exists(created['file_path']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
