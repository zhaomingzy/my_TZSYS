"""Shared matching rules for project and project-period keywords."""


def project_period_keyword_matches(project_name, period_name, keyword):
    """Match a keyword against a project, a period, or their combined name."""
    keyword_text = _compact(keyword)
    if not keyword_text:
        return True
    project_text = _compact(project_name)
    period_text = _compact(period_name)
    return (
        keyword_text in project_text
        or keyword_text in period_text
        or keyword_text in f'{project_text}{period_text}'
    )


def _compact(value):
    return ''.join(character for character in str(value or '').casefold() if character.isalnum())
