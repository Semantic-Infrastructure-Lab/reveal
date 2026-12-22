"""The few nginx configuration grammar rules reveal's two nginx readers must share.

``analyzers/nginx.py`` reads a config line by line and ``adapters/nginx/adapter.py`` reads
it with regexes over the whole text. Each had its own idea of what a comment, a quoted
string and a block are, so a commented-out ``# server {`` became a server in one, a
``"}"`` inside a quoted value closed a block early in the other, and the two disagreed on
which locations exist (BACK-1725). They now route through the functions here, as does the
http{}-level lookup the N002/N008/N009 rules share (``top_level_statements``, BACK-2280).

The grammar: ``#`` starts a comment unless inside a quoted string; a string is quoted with
``'`` or ``"`` and ``\\`` escapes the next character; a directive ends at ``;`` and a block
opens at ``{`` and closes at the matching ``}``; braces and ``;`` inside a quoted string are
text. (An unquoted ``{`` in a regex location is not valid nginx; the config must quote it.)
"""
from typing import Iterator, List, NamedTuple, Optional, Tuple


CODE, QUOTE, COMMENT = 'code', 'quote', 'comment'


class ConfBlock(NamedTuple):
    """One ``name header { body }`` block; lines are 1-based in the text it was read from."""
    header: str
    body: str        # comments kept, so a suppression marker in the block can be read
    line: int        # of the block's name
    body_line: int   # of its ``{``, where the body starts
    body_start: int  # offset of the body in that text


class ConfDirective(NamedTuple):
    """One ``name args;`` directive; ``line`` is 0-based in the text it was read from."""
    name: str
    args: str
    line: int
    depth: int       # 0 is outside every block of that text


def _scan(text: str) -> Iterator[Tuple[int, str, str]]:
    """Yield ``(index, char, state)`` for every character: ``CODE``, ``QUOTE`` (text no brace or
    ``;`` in which is structure: a quoted string, quotes included, or the braces of ``${var}``) or
    ``COMMENT`` (a ``#`` through the end of the line). As in nginx, a quote or a ``#`` means that
    only where a word starts: ``it's`` and ``a#b`` are plain text (BACK-3089)."""
    quote = ''
    previous = ''
    variable = False
    in_comment = False
    escaped = False
    for i, ch in enumerate(text):
        word_start = not previous or previous.isspace() or previous in ';{}'
        previous = ch
        if in_comment:
            if ch == '\n':
                in_comment = False
                yield i, ch, CODE
            else:
                yield i, ch, COMMENT
        elif quote:
            yield i, ch, QUOTE
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == quote:
                quote = ''
        elif ch in '\'"' and word_start:
            quote = ch
            yield i, ch, QUOTE
        elif ch == '{' and text[i - 1:i] == '$':
            variable = True
            yield i, ch, QUOTE
        elif ch == '}' and variable:
            variable = False
            yield i, ch, QUOTE
        elif ch == '#' and word_start:
            in_comment = True
            yield i, ch, COMMENT
        else:
            yield i, ch, CODE


def strip_comments(text: str) -> str:
    """*text* without comments, newlines kept so line numbers do not move. A ``#`` inside a
    quoted string stays."""
    return ''.join(ch for _, ch, state in _scan(text) if state != COMMENT)


def brace_delta(line: str) -> int:
    """Opening minus closing braces on *line*, ignoring comments and quoted strings."""
    return sum((ch == '{') - (ch == '}') for _, ch, state in _scan(line) if state == CODE)


def block_header(line: str, name: str) -> Optional[str]:
    """The arguments of a ``name ... {`` block opened on *line* (text between the keyword
    and the first unquoted ``{``), or None when *line* does not open one."""
    code = strip_comments(line).strip()
    if not code.startswith(name) or code[len(name):len(name) + 1] not in (' ', '\t', '{'):
        return None
    for i, ch, state in _scan(code):
        if ch == '{' and state == CODE:
            return code[len(name):i].strip()
    return None


def iter_blocks(text: str, name: str) -> List[ConfBlock]:
    """Every outermost ``name ... { ... }`` block in *text*, in order. Blocks nested in another ``name``
    block are part of that block's body; a ``name`` block inside a different block (a ``location`` in a ``server``)
    is found. A block that is never closed is not one."""
    found: List[ConfBlock] = []
    depth = 0
    stmt_start = 0       # start of the current statement at the current depth
    opened: Optional[Tuple[int, str, int, int]] = None  # (body start, header, lines from name to {, depth)
    for i, ch, state in _scan(text):
        if state != CODE:
            continue
        if ch == ';':
            stmt_start = i + 1
        elif ch == '{':
            code = strip_comments(text[stmt_start:i])
            words = code.split(None, 1)
            if words and words[0] == name and not opened:
                # Counted from the end: a comment before the name may hold the same word.
                lines_after = code[code.index(name):].count('\n')
                opened = (i + 1, words[1].strip() if len(words) > 1 else '', lines_after, depth)
            depth += 1
            stmt_start = i + 1
        elif ch == '}':
            depth -= 1
            if opened and opened[3] == depth:
                body_start, header, lines_after, _ = opened
                opened = None
                body_line = text.count('\n', 0, body_start) + 1
                found.append(ConfBlock(header, text[body_start:i], body_line - lines_after, body_line,
                                       body_start))
            stmt_start = i + 1
    return found


def find_blocks(text: str, name: str) -> List[Tuple[str, str]]:
    """``(header, body)`` of every outermost ``name ... { ... }`` block in *text*, comments
    ignored (`iter_blocks`)."""
    return [(block.header, block.body) for block in iter_blocks(strip_comments(text), name)]


def directives(text: str) -> List[ConfDirective]:
    """Every directive of *text* at any depth, in order, comments ignored."""
    code = strip_comments(text)
    found: List[ConfDirective] = []
    depth = start = 0
    for i, ch, state in _scan(code):
        if state != CODE or ch not in '{};':
            continue
        statement = code[start:i]
        words = statement.split(None, 1)
        if ch == ';' and words:
            offset = start + len(statement) - len(statement.lstrip())
            found.append(ConfDirective(words[0], words[1].strip() if len(words) > 1 else '',
                                       code.count('\n', 0, offset), depth))
        depth += (ch == '{') - (ch == '}')
        start = i + 1
    return found


def _statement_events(code: str) -> Iterator[Tuple[str, str]]:
    """``('{', '')``, ``('}', '')`` and ``(';', text)`` for the unquoted braces and directives of
    *code* (comments already stripped), in order. A directive's text runs from the previous ``;``,
    ``{`` or ``}`` to its ``;``, so ``location /x/ { root /srv/a; }`` yields ``{``,
    ``(';', 'root /srv/a')``, ``}``: the header before ``{`` is not a directive."""
    start = 0
    for i, ch, state in _scan(code):
        if state != CODE or ch not in '{};':
            continue
        yield (ch, code[start:i].strip() if ch == ';' else '')
        start = i + 1


def line_statements(line: str) -> List[str]:
    """The directives that end on *line*, without their ``;``: ``['root /srv/a']`` for
    ``location /x/ { root /srv/a; }`` as for ``root /srv/a;`` (BACK-2246). A directive continued
    from an earlier line yields only its last line's text."""
    return [text for kind, text in _statement_events(strip_comments(line)) if kind == ';' and text]


def block_statements(lines: List[str], start: int) -> Iterator[Tuple[int, int, str]]:
    """``(index, depth, text)`` for every directive inside the first block that opens at or after
    ``lines[start]``, until that block closes; depth 1 is a direct child of the block. The block
    may open and close on one line (``location /x/ { root /srv/a; }``, BACK-2246) and a directive
    of the next block is never read as this one's."""
    depth = 0
    opened = False
    for index in range(start, len(lines)):
        for kind, text in _statement_events(strip_comments(lines[index])):
            if kind == '{':
                depth += 1
                opened = True
            elif kind == '}':
                depth -= 1
                if opened and depth <= 0:
                    return
            elif opened and text:
                yield index, depth, text


def top_level_statements(text: str) -> List[str]:
    """The directives of *text* outside every block, without their ``;``. For the body of an
    ``http`` block (``find_blocks(text, 'http')``) these are the http-level directives every
    server inherits; those of its ``server``, ``location`` and ``map`` blocks are not
    (BACK-2280). Comments are ignored and braces inside quoted strings are text."""
    found: List[str] = []
    depth = 0
    for kind, statement in _statement_events(strip_comments(text)):
        if kind == '{':
            depth += 1
        elif kind == '}':
            depth -= 1
        elif depth == 0 and statement:
            found.append(statement)
    return found
