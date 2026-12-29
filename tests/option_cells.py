"""The options a parser accepts, each with a value it takes: what the generated option tests loop over, so an option
added to a parser is tested without being listed anywhere."""

# A valid value, and a second valid one, for the options whose action alone does not say one.
SAMPLES = {
    'grep': ('f', 'g'), 'name': ('f', 'g'), 'type': ('function', 'class'), 'sort': ('name', 'size'), 'ext': ('py', 'md'),
    'exclude': ('*.js', '*.ts'), 'section': ('H', 'J'), 'since': ('2020-01-01', '2021-01-01'),
    'until': ('2030-01-01', '2031-01-01'), 'validate_schema': ('session', 'hugo'), 'filter': ('function', 'class'),
    'domain': ('x.com', 'y.com'), 'language': ('python', 'bash'), 'fields': ('type', 'source'),
    'server_name': ('x.com', 'y.com'), 'extract': ('domains', 'x'), 'log_path': ('n.log', 'm.log'),
    'select': ('S', 'B'), 'ignore': ('B', 'S'), 'severity': ('low', 'high'), 'range': ('1-1', '2-2'),
    'output': ('json=sink.json', 'text=sink.txt'), 'changed': ('HEAD', 'HEAD~1'), 'profile': ('security', 'maintenance'),
    'around': ('1', '2'), 'depth': ('1', '2'), 'expiring_within': ('7', '30'),
}


def options(parser):
    """(spelling, action) of every option of *parser*, each action once under its first long spelling."""
    for action in parser._actions:
        if action.option_strings and action.dest not in ('help', 'version'):
            yield next((s for s in action.option_strings if s.startswith('--')), action.option_strings[0]), action


def takes_value(action):
    return action.nargs != 0


def takes_text(action):
    """Whether any text reaches the option as typed: no closed set of words, no number."""
    return takes_value(action) and not action.choices and action.metavar != 'on|off' and not takes_number(action)


def takes_number(action):
    return action.type is int or 'count' in getattr(action.type, '__name__', '')


def samples(action):
    """Two different valid values of a value option (one, when its choices hold a single word)."""
    if action.metavar == 'on|off':
        return ('off', 'on')
    if action.dest in SAMPLES:
        return SAMPLES[action.dest]
    if action.choices:
        return tuple(str(word) for word in action.choices if word)[:2]
    return ('1', '2') if takes_number(action) else ('x', 'y')


def verdict(before, after, sink, normal=lambda text: text):
    """What an option did to an answer (two runs, without and with it): 'refused', 'noted', 'read' or 'same'. *sink*: the
    file it may have written; *normal*: what of the text counts."""
    if after.returncode == 2:
        return 'refused'
    if 'has no effect' in after.stdout + after.stderr or 'not supported for URI' in after.stderr:
        return 'noted'
    changed = (after.returncode, normal(after.stdout)) != (before.returncode, normal(before.stdout))
    return 'read' if changed or sink.exists() else 'same'


def words(spelling, action):
    """The option as typed once, with a valid value when it takes one."""
    return [spelling, samples(action)[0]] if takes_value(action) else [spelling]
