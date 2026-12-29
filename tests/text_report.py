"""The text report ``reveal check`` builds, and the rows of its JSON, composed as ``file_checker._check_views`` composes them."""

from reveal.cli import file_checker


def text_report(files, directory, select, ignore, severity=None, limit=50, max_items=None):
    checked = file_checker._check_json(files, directory, select, ignore, severity)
    return file_checker._build_text_report(checked, limit, max_items)


def json_rows(files, directory, select=None, ignore=None):
    """(issues, files with issues, the ``files[]`` entries, files that failed, whether a cap cut a finding)."""
    checked = file_checker._check_json(files, directory, select, ignore, None)
    tally = file_checker._tally(checked)
    entries, caps = file_checker._json_file_entries(checked)
    return tally.total_issues, tally.files_with_issues, entries, tally.files_errored, caps.truncated
