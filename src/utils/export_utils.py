import csv


def export_dict_rows_to_csv(file_path, rows, headers=None):
    """Export dictionaries to CSV with UTF-8 BOM for spreadsheet compatibility."""
    rows = list(rows or [])
    if headers is None:
        headers = list(rows[0].keys()) if rows else []

    with open(file_path, 'w', newline='', encoding='utf-8-sig') as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=headers, extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, '') for key in headers})
    return len(rows)


def export_treeview_to_csv(file_path, tree):
    columns = list(tree['columns'])
    headings = {
        col: tree.heading(col).get('text') or col
        for col in columns
    }
    rows = []
    for item_id in tree.get_children():
        values = tree.item(item_id).get('values', ())
        rows.append({
            headings[col]: values[index] if index < len(values) else ''
            for index, col in enumerate(columns)
        })
    return export_dict_rows_to_csv(file_path, rows, list(headings.values()))
