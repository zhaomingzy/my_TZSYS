import os
import shutil
from datetime import datetime

from src.models.db_manager import db as default_db


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DEFAULT_UPLOAD_DIR = os.path.join(PROJECT_ROOT, 'data', 'files')

FILE_TYPE_MAP = {
    '.pdf': 'PDF',
    '.doc': 'Word',
    '.docx': 'Word',
    '.xls': 'Excel',
    '.xlsx': 'Excel',
    '.txt': '文本',
    '.jpg': '图片',
    '.jpeg': '图片',
    '.png': '图片',
    '.tif': '图片',
    '.tiff': '图片',
}


def get_file_metadata(source_path):
    """Return normalized metadata for an upload source file."""
    file_name = os.path.basename(source_path)
    ext = os.path.splitext(file_name)[1].lower()
    return {
        'file_name': file_name,
        'file_type': FILE_TYPE_MAP.get(ext, ext.upper()[1:] if ext else ''),
        'file_size': os.path.getsize(source_path),
    }


def build_dated_upload_dir(base_dir=DEFAULT_UPLOAD_DIR, now=None):
    current = now or datetime.now()
    return os.path.join(base_dir, current.strftime('%Y%m%d'))


def make_unique_target_path(target_dir, file_name):
    """Return a non-existing path in target_dir, suffixing duplicate names."""
    target_path = os.path.join(target_dir, file_name)
    if not os.path.exists(target_path):
        return target_path

    base, ext = os.path.splitext(file_name)
    counter = 1
    while True:
        candidate = os.path.join(target_dir, f'{base}_{counter}{ext}')
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def create_attachment_record(
    source_path,
    related_table,
    related_id=None,
    description='',
    upload_dir=DEFAULT_UPLOAD_DIR,
    database=default_db,
    now=None,
):
    """Copy a file into managed storage and insert its attachment row."""
    if not source_path:
        raise ValueError('source_path is required')
    if not os.path.isfile(source_path):
        raise FileNotFoundError(source_path)
    if not related_table:
        raise ValueError('related_table is required')

    metadata = get_file_metadata(source_path)
    target_dir = build_dated_upload_dir(upload_dir, now=now)
    os.makedirs(target_dir, exist_ok=True)

    target_path = make_unique_target_path(target_dir, metadata['file_name'])
    shutil.copy2(source_path, target_path)

    stored_metadata = get_file_metadata(target_path)
    attachment_id = database.execute_write(
        '''INSERT INTO attachment
           (file_path, file_name, file_type, file_size, related_table, related_id, description)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (
            target_path,
            stored_metadata['file_name'],
            stored_metadata['file_type'],
            stored_metadata['file_size'],
            related_table,
            related_id,
            description,
        ),
    )

    return {
        'attachment_id': attachment_id,
        'file_path': target_path,
        'file_name': stored_metadata['file_name'],
        'file_type': stored_metadata['file_type'],
        'file_size': stored_metadata['file_size'],
        'related_table': related_table,
        'related_id': related_id,
        'description': description,
    }


def bind_attachment(attachment_id, related_table, related_id, database=default_db):
    if not attachment_id:
        raise ValueError('attachment_id is required')
    if not related_table:
        raise ValueError('related_table is required')
    database.execute_write(
        '''UPDATE attachment
           SET related_table = ?, related_id = ?
           WHERE attachment_id = ?''',
        (related_table, related_id, attachment_id),
    )


def list_attachments(related_table, related_id, database=default_db):
    if not related_table:
        raise ValueError('related_table is required')
    if related_id in (None, ''):
        return []
    return database.execute_query(
        '''SELECT attachment_id, file_path, file_name, file_type, file_size,
                  related_table, related_id, uploaded_at, description
           FROM attachment
           WHERE related_table = ? AND related_id = ?
           ORDER BY uploaded_at DESC, attachment_id DESC''',
        (related_table, related_id),
    )


def get_attachment(attachment_id, database=default_db):
    if not attachment_id:
        return None
    rows = database.execute_query(
        '''SELECT attachment_id, file_path, file_name, file_type, file_size,
                  related_table, related_id, uploaded_at, description
           FROM attachment
           WHERE attachment_id = ?''',
        (attachment_id,),
    )
    return rows[0] if rows else None


def delete_attachment_record(attachment_id, database=default_db, remove_file=True):
    """Delete an attachment row and its managed file when no row still uses it."""
    attachment = get_attachment(attachment_id, database=database)
    if not attachment:
        return None

    database.execute_write('DELETE FROM attachment WHERE attachment_id = ?', (attachment_id,))
    file_removed = False
    if remove_file and attachment['file_path']:
        shared_rows = database.execute_query(
            'SELECT 1 FROM attachment WHERE file_path = ? LIMIT 1',
            (attachment['file_path'],),
        )
        if not shared_rows and os.path.isfile(attachment['file_path']):
            os.remove(attachment['file_path'])
            file_removed = True

    return {**attachment, 'file_removed': file_removed}
