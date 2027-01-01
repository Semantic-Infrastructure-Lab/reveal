"""The few nginx configuration grammar rules reveal's two nginx readers must share.

``analyzers/nginx.py`` and ``adapters/nginx/adapter.py`` each had their own idea of what a comment,
a quoted string and a block are, so a commented-out ``# server {`` became a server in one, a ``"}"``
inside a quoted value closed a block early in the other, and the two disagreed on which locations
exist (BACK-1725). They now route through the functions here, as do the N rules; the analyzer's rows
and directives are ``conf_blocks`` and ``directives`` (BACK-3279), and the http{}-level lookup the
N002/N008/N009 rules share is ``top_level_statements`` (BACK-2280).

The grammar: ``#`` starts a comment unless inside a quoted string; a string is quoted with
``'`` or ``"`` and ``\\`` escapes the next character; a directive ends at ``;`` and a block
opens at ``{`` and closes at the matching ``}``; braces and ``;`` inside a quoted string are
text. (An unquoted ``{`` in a regex location is not valid nginx; the config must quote it.)
The body of an OpenResty ``*_by_lua_block`` is Lua, with strings and comments of its own.
"""
import re
from bisect import bisect_left
from typing import Iterator, List, NamedTuple, Optional, Set, Tuple


CODE, QUOTE, COMMENT, LUA = 'code', 'quote', 'comment', 'lua'


class ConfBlock(NamedTuple):
    """One ``name header { body }`` block; lines are 1-based in the text it was read from."""
    header: str
    body: str        # comments kept, so a suppression marker in the block can be read
    line: int        # of the block's name
    body_line: int   # of its ``{``, where the body starts
    body_start: int  # offset of the body in that text
    name: str
    end_line: int    # of its ``}``; the last line of the text when it is never closed
    closed: bool


class ConfDirective(NamedTuple):
    """One ``name args;`` directive; ``line`` is 0-based in the text it was read from."""
    name: str
    args: str
    line: int
    depth: int       # 0 is outside every block of that text


_VARIABLE = re.compile(r'\$\{\w+\}|\{\{.*?\}\}')  # its braces open no block, nor do a template's ``{{ name }}``


# What only steers a template: Jinja's and Liquid's {% if x %} and {# note #}, Template Toolkit's [% IF x %], a line of Kong's
# > if x then, and a line of nothing but {{ name }} or [% name %], which another file's text takes the place of
_TEMPLATE_TAG = re.compile(r'\{%.*?%\}|\{#.*?#\}|\[%[-+]?\s*[A-Z]{2,}\b.*?%\]|^[ \t]*(?:(?:(?:\[%[^%]*%\]|\{\{[^{}]*\}\})[ \t\r]*)+|>.*)$', re.MULTILINE)


_BLOCK_LINE = re.compile(r'^[ \t]*(?=(?:http|server|location|upstream|map)\b)', re.MULTILINE)


_LUA_BLOCK = re.compile(r'\b\w+_by_lua_block(?:\s+\$\w+)?\s*\{')  # set_by_lua_block names its variable first
_LUA_TOKEN = re.compile(r'''--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|[{}]''', re.DOTALL)


def _lua_end(text: str, start: int) -> int:
    """Where the Lua body that starts at *start* ends: the index of the ``}`` that closes its block, or the end of
    *text*. A brace in a Lua string or comment closes nothing (BACK-3162)."""
    depth = 0
    for token in _LUA_TOKEN.finditer(text, start):
        depth += (token.group() == '{') - (token.group() == '}')
        if depth < 0:
            return token.start()
    return len(text)


_WORD_BREAKS = frozenset(' \t\r\n;{}')  # what a new word follows
_PLAIN = re.compile(r'[^\s;{}"\'#\[]+')   # none of it breaks a word, or starts a comment, a string or a template's tag


_QUOTED = re.compile(r'''(["'])(?:\\.|(?!\1)[^\\])*(?:\1|\\?\Z)''', re.DOTALL)  # to its closing quote, else to the end of the text


def _literal_braces(text: str) -> Set[int]:
    """Where a brace or ``;`` of *text* is part of a variable or a placeholder (``_VARIABLE``)."""
    return {at for found in _VARIABLE.finditer(text) for at in range(*found.span()) if text[at] in '{};'}


def _runs(text: str) -> Iterator[Tuple[int, int, str]]:
    """``(start, end, state)`` of the stretches of *text*, in order: ``QUOTE`` (text no brace or
    ``;`` in which is structure: a quoted string, quotes included, or a brace of ``${var}``),
    ``COMMENT`` (a ``#`` through the end of the line, a template's tag), ``LUA`` (the body of a ``*_by_lua_block``) or
    ``CODE``. As in nginx, a quote or a ``#`` means that only where a word starts: ``it's`` and
    ``a#b`` are plain text (BACK-3089)."""
    literal = _literal_braces(text)
    tags = {found.start(): found.end() for found in _TEMPLATE_TAG.finditer(text)}
    lua_blocks = {found.start(): found.end() for found in _LUA_BLOCK.finditer(text)}
    at = 0
    while at < len(text):
        word_start = at == 0 or text[at - 1] in _WORD_BREAKS
        plain = _PLAIN.match(text, at)
        end, state = plain.end() if plain else at + 1, QUOTE if at in literal else CODE
        if at in tags:
            end, state = tags[at], COMMENT
        elif word_start and at in lua_blocks:
            yield at, lua_blocks[at], CODE
            at = lua_blocks[at]
            end, state = _lua_end(text, at), LUA
        elif word_start and text[at] == '#':
            newline = text.find('\n', at)
            end, state = len(text) if newline == -1 else newline, COMMENT
        elif word_start and (quoted := _QUOTED.match(text, at)):
            end, state = quoted.end(), QUOTE
        yield at, end, state
        at = end


def _scan(text: str) -> Iterator[Tuple[int, str, str]]:
    """``(index, char, state)`` for every character of *text* (:func:`_runs`)."""
    for start, end, state in _runs(text):
        for i in range(start, end):
            yield i, text[i], state


def strip_comments(text: str) -> str:
    """*text* without comments, newlines kept so line numbers do not move. A ``#`` inside a
    quoted string stays."""
    return ''.join(text[start:end] for start, end, state in _runs(text) if state != COMMENT)


def without_lua(text: str) -> str:
    """*text* with the Lua in its ``*_by_lua_block`` bodies blanked, every line and column kept: for a reader that takes
    one line at a time, which cannot see that a line is Lua."""
    if '_by_lua_block' not in text:
        return text
    return ''.join(' ' if state == LUA and ch != '\n' else ch for _, ch, state in _scan(text))


def is_balanced(text: str) -> bool:
    """True when every block and quoted string of *text* closes, read as one: a quoted string may
    span lines, so no line can be judged alone (BACK-3089)."""
    depth, state = 0, CODE
    for _, ch, state in _scan(text + '\n;'):  # the added ';' is code unless a string is still open
        if state == CODE:
            depth += (ch == '{') - (ch == '}')
            if depth < 0:
                return False
    return depth == 0 and state == CODE


def _one_line(text: str) -> str:
    """A header's or a directive's *text* with each newline, and the indent after it, one space: to nginx they are the same."""
    return re.sub(r'\s*\n\s*', ' ', text.strip())


_WORD = re.compile(r'(?:\{\{.*?\}\}|\[%.*?%\]|\S)+')


def conf_words(args: str) -> List[str]:
    """The words of a directive's *args*; a template's ``{{ name }}`` or ``[% name %]`` is part of one."""
    return _WORD.findall(args)


def is_placeholder(word: str) -> bool:
    """Whether *word* holds a template's ``{{ name }}`` or ``[% name %]``, so what it will be is not known."""
    return '{{' in word or '[%' in word


def conf_blocks(text: str) -> List[ConfBlock]:
    """Every ``name ... { ... }`` block of *text* at any depth, in the order they open."""
    newlines = [i for i, ch in enumerate(text) if ch == '\n']
    opened: List[Tuple[int, str, str, int]] = []  # (body start, name, header, lines from name to {)
    found: List[ConfBlock] = []
    stmt_start = 0       # start of the current statement

    def close(end: int, closed: bool) -> None:
        body_start, name, header, lines_after = opened.pop()
        body_line = bisect_left(newlines, body_start) + 1
        found.append(ConfBlock(header, text[body_start:end], body_line - lines_after, body_line, body_start, name,
                               bisect_left(newlines, end) + 1, closed))

    for i, ch, state in _scan(text):
        if state != CODE or ch not in '{};':
            continue
        if ch == '{':
            code = strip_comments(text[stmt_start:i])
            # What stands above the line of a server, location, ... lacks its ``;`` or is no nginx
            code = code[max((line.start() for line in _BLOCK_LINE.finditer(code)), default=0):]
            words = code.split(None, 1) or ['']
            # Counted from the end: a comment before the name may hold the same word.
            opened.append((i + 1, words[0], _one_line(''.join(words[1:])), code[code.index(words[0]):].count('\n')))
        elif ch == '}' and opened:
            close(i, True)
        stmt_start = i + 1
    while opened:
        close(len(text.rstrip()), False)
    return sorted(found, key=lambda block: block.body_start)


# What stands between the name of nginx's own blocks and their ``{``; another format's ``http = {`` or ``server 10.0.0.1 {`` has other words
_VAR = r'"?\$\w+"?'
_OPENERS = {name: re.compile(header) for name, header in {
    **dict.fromkeys(('events', 'http', 'mail', 'server', 'stream', 'types'), ''),
    'upstream': r'[^\s=]+',
    'location': r'(?:(?:=|~\*?|\^~)\s*)?[^\s=].*',
    'map': rf'.+ {_VAR}', 'split_clients': rf'.+ {_VAR}', 'geo': rf'(?:{_VAR} )?{_VAR}',
}.items()}


_ASSIGNED = re.compile(r'^\s*[\w.-]+\s*[=:]', re.MULTILINE)  # ``port = 80``, which HOCON has in an ``http {`` of its own


_OWN_DIRECTIVES = frozenset(('listen', 'proxy_pass', 'ssl_certificate', 'ssl_certificate_key'))  # a file nginx includes may have no block


_UNREAD_LINE = re.compile(r'^[ \t]*(?:#.*)?\n', re.MULTILINE)  # a blank line or a comment
_WINDOW = 4096


def reads_as_nginx(text: str) -> bool:
    """Whether *text*, which may be cut short, is an nginx config: it has a block of nginx's (``_OPENERS``), wherever its ``{``
    stands, or a directive no other format ends with ``;``. A word in a comment or an INI value says nothing. Only the first
    4 KB are read, blank lines and lines of comment not counted: a header may be longer than that (BACK-3279)."""
    text = _UNREAD_LINE.sub('', text)[:_WINDOW]
    return any(
        block.name in _OPENERS and _OPENERS[block.name].fullmatch(block.header)
        and (directives(block.body) or not _ASSIGNED.search(block.body))
        for block in conf_blocks(text)
    ) or any(found.name in _OWN_DIRECTIVES and not found.args.startswith('=') for found in directives(text))


def iter_blocks(text: str, name: str) -> List[ConfBlock]:
    """Every outermost ``name ... { ... }`` block in *text*, in order. Blocks nested in another ``name``
    block are part of that block's body; a ``name`` block inside a different block (a ``location`` in a ``server``)
    is found. A block that is never closed is not one."""
    found: List[ConfBlock] = []
    end = 0
    for block in conf_blocks(text):
        if block.name == name and block.body_start >= end:
            end = block.body_start + len(block.body) if block.closed else len(text) + 1
            found.append(block)
    return [block for block in found if block.closed]


def own_body(block: ConfBlock) -> str:
    """The body of *block* without the bodies of the ``name`` blocks in it, every line kept: a location answers for its own
    directives, not for a nested location's."""
    own, end = '', 0
    for inner in iter_blocks(block.body, block.name):
        own += block.body[end:inner.body_start] + '\n' * inner.body.count('\n')
        end = inner.body_start + len(inner.body)
    return own + block.body[end:]


def find_blocks(text: str, name: str) -> List[Tuple[str, str]]:
    """``(header, body)`` of every outermost ``name ... { ... }`` block in *text*, comments
    ignored (`iter_blocks`)."""
    return [(block.header, block.body) for block in iter_blocks(strip_comments(text), name)]


def directives(text: str) -> List[ConfDirective]:
    """Every directive of *text* at any depth, in order, comments ignored."""
    code = strip_comments(text)
    found: List[ConfDirective] = []
    depth = start = line = counted = 0  # *line* is that of the offset *counted*
    for i, ch, state in _scan(code):
        if state != CODE or ch not in '{};':
            continue
        statement = code[start:i]
        words = statement.split(None, 1)
        if ch == ';' and words:
            offset = start + len(statement) - len(statement.lstrip())
            line, counted = line + code.count('\n', counted, offset), offset
            found.append(ConfDirective(words[0], _one_line(words[1]) if len(words) > 1 else '', line, depth))
        depth += (ch == '{') - (ch == '}')
        start = i + 1
    return found


_PORT = re.compile(r'([0-9]+)(?:-[0-9]+)?')
_ADDRESS = re.compile(r'\*|[A-Za-z0-9.-]+|\[[0-9A-Fa-f:.]+\]')  # every address, IPv4 or a host name, IPv6


def listen_port(address: str) -> Optional[int]:
    """The port of a ``listen`` directive's first argument: the number after the last colon of ``address:port``, the first
    of a range (``8443-8450``). An address alone listens on 80; a unix socket has none, nor has text that is neither, such
    as a template's placeholder (``${PORT}``, ``@PORT@``; BACK-3556)."""
    address = address.strip('"\'')
    if address.startswith('unix:'):
        return None
    port = _PORT.fullmatch(address if address.startswith('[') and address.endswith(']') else address.rpartition(':')[2])
    if port:
        return int(port.group(1))
    return 80 if _ADDRESS.fullmatch(address) else None


class NginxListen(NamedTuple):
    """One `listen` directive of a server block."""
    args: str
    line: int              # 1-based in the file
    port: Optional[int]    # None for a unix socket or a placeholder
    options: List[str]

    @property
    def tls(self) -> bool:
        """The one rule for "this is an HTTPS listener": the `ssl` option, or port 443 (BACK-3080)."""
        return 'ssl' in self.options or self.port == 443


def read_listen(args: str, line: int = 0) -> NginxListen:
    """The ``listen`` directive whose arguments are *args*."""
    address, *options = conf_words(args) or ['']
    return NginxListen(args, line, listen_port(address), [word.lower() for word in options])


def nginx_listens(block: ConfBlock) -> List[NginxListen]:
    """The server's `listen` directives."""
    return [read_listen(directive.args, block.body_line + directive.line) for directive in directives(block.body)
            if directive.name == 'listen' and not directive.depth and directive.args]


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
