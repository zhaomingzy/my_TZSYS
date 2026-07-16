"""Searchable navigation entries shared by the application toolbar and pages."""

from src.views.project_period_suggestions import find_project_period_suggestions


def build_navigation_suggestions(keyword, project_period_rows, entries):
    """Return project, help, and settings targets matching a toolbar keyword."""
    query = str(keyword or '').strip().casefold()
    if not query:
        return []

    suggestions = list(find_project_period_suggestions(project_period_rows, keyword))
    for entry in entries:
        searchable = ' '.join(
            str(entry.get(key, '')) for key in ('label', 'keywords', 'category', 'detail')
        ).casefold()
        if query not in searchable:
            continue
        suggestion = dict(entry)
        suggestion['search_text'] = str(keyword).strip()
        suggestions.append(suggestion)
    return suggestions


def navigation_sources_for_view(view_key, project_period_rows, help_entries, settings_entries):
    """Return only the navigation sources appropriate for the active page."""
    if view_key in {'dashboard', 'export_center'}:
        return project_period_rows, ()
    if view_key == 'help':
        return (), help_entries
    if view_key == 'settings':
        return (), settings_entries
    return (), ()
