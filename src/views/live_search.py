"""Shared non-destructive highlighting for visible ledger rows."""


SEARCH_MATCH_TAG = 'global_search_match'


def row_matches_keyword(values, keyword):
    """Return whether any visible row value contains the keyword."""
    text = str(keyword or '').strip().casefold()
    if not text:
        return False
    return text in ' '.join(str(value or '') for value in values).casefold()


def highlight_treeview_matches(tree, keyword):
    """Highlight matched Treeview rows without changing selection or row order."""
    tree.tag_configure(
        SEARCH_MATCH_TAG,
        background='#FFF3CD',
        foreground='#6B4F00',
    )
    matched_items = []
    for item_id in tree.get_children():
        item = tree.item(item_id)
        tags = tuple(tag for tag in item.get('tags', ()) if tag != SEARCH_MATCH_TAG)
        if row_matches_keyword(item.get('values', ()), keyword):
            tags += (SEARCH_MATCH_TAG,)
            matched_items.append(item_id)
        tree.item(item_id, tags=tags)
    if matched_items:
        tree.see(matched_items[0])
    return matched_items
