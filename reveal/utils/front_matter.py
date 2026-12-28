"""Whether a markdown page's leading ``---`` opens front matter or is a horizontal rule: one answer for the reader
(``analyzers/markdown``) and for the rule that asks for front matter (F001)."""
import re

# The first line of a YAML mapping, list or flow collection: ``key:``, ``- item``, ``{a: 1}``, ``[a``, ``? key``.
_YAML_LINE = re.compile(r'\s*(?:[^\s:].*?:(?:\s|$)|[-?](?:\s|$)|[\[{])')


def opens_front_matter(content: str) -> bool:
    """Whether *content* starts with front matter, readable or not. A ``---`` followed by prose or by a heading and
    prose is a horizontal rule (BACK-3263); blank lines and YAML comments after it decide nothing."""
    first, *rest = content.split('\n')
    if first.rstrip('\r') != '---':
        return False
    for line in rest:
        text = line.strip()
        if text and not text.startswith('#'):
            return text == '---' or _YAML_LINE.match(line) is not None
    return False
