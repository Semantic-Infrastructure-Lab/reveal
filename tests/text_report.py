"""The text report ``reveal check`` builds, composed as ``file_checker._check_views`` composes it."""

from reveal.cli import file_checker


def text_report(files, directory, select, ignore, severity=None, limit=50, max_items=None):
    checked = file_checker._check_json(files, directory, select, ignore, severity)
    return file_checker._build_text_report(checked, limit, max_items)
