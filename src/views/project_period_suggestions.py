"""Project and period suggestion helpers for the shared global search box."""


def find_project_period_suggestions(rows, keyword, limit=12):
    """Return distinct project and period suggestions matching *keyword*.

    The function intentionally accepts plain mappings so it can be shared by
    Tk views and covered without creating a GUI root window.
    """
    text = str(keyword or '').strip().casefold()
    if not text:
        return []

    suggestions = []
    seen_projects = set()
    seen_periods = set()
    for row in rows:
        project_name = str(row.get('project_name') or '').strip()
        period_name = str(row.get('period_name') or '').strip()
        if project_name and text in project_name.casefold() and project_name not in seen_projects:
            seen_projects.add(project_name)
            suggestions.append({
                'kind': 'project',
                'label': f'项目：{project_name}',
                'keyword': project_name,
                'search_text': project_name,
                'project_name': project_name,
                'project_period_id': None,
            })
        period_text = f'{project_name} {period_name}'.casefold()
        period_key = (project_name, period_name, row.get('project_period_id'))
        if (
            period_name
            and not row.get('is_virtual_cross_period')
            and text in period_text
            and period_key not in seen_periods
        ):
            seen_periods.add(period_key)
            code = str(row.get('project_period_code') or '').strip()
            code_text = f' [{code}]' if code else ''
            suggestions.append({
                'kind': 'period',
                'label': f'分期：{project_name} / {period_name}{code_text}',
                'keyword': period_name,
                'search_text': f'{project_name} / {period_name}',
                'project_name': project_name,
                'period_name': period_name,
                'project_period_id': row.get('project_period_id'),
            })
        if len(suggestions) >= limit:
            return suggestions[:limit]
    return suggestions[:limit]


def move_suggestion_index(current_index, direction, count):
    """Return a valid suggestion index after one keyboard navigation step."""
    if count <= 0:
        return None
    if current_index is None:
        return 0 if direction >= 0 else count - 1
    return max(0, min(current_index + direction, count - 1))
