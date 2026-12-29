"""The one argument-parser class every reveal command line is parsed with (BACK-2705)."""

import argparse
import sys

from ..utils.query_binding import ScalarOnceAction

# The action of an option given twice that keeps the last value: only ``check``'s and ``health``'s --select and --ignore,
# until it is ruled whether a repeated rule selection combines or is refused (BACK-3241).
KEEPS_LAST = argparse._StoreAction


def _is_blank(option: str, value: str) -> bool:
    """Whether *value* says nothing for *option*: empty or whitespace. A single space is still a pattern of --grep and
    --name, and a blank --fields still selects every field, until those are ruled on (BACK-3246); an empty --ignore
    ignores nothing (BACK-2886)."""
    if option in ('--fields', '--ignore'):
        return False
    return not value if option in ('--grep', '--name') else not value.strip()


class RevealArgumentParser(argparse.ArgumentParser):
    """A long option is spelled in full: argparse's unique-prefix expansion is off on every parser reveal builds (the
    main parser, each subcommand's, their subparsers, the global options parent, ``reveal-mcp``), so an abbreviation
    (``--lim``, ``--no-git``) is an unknown option with the same refusal as any other, never a second, undeclared
    spelling of a flag (COMMAND_MODEL "Spellings"). Subparsers made with ``add_subparsers`` inherit the class.

    An option that takes a value is a setting: given twice with different values it is an invalid request naming both, not
    last-wins (COMMAND_MODEL "Conflicting values", BACK-2654); a repeatable option declares ``append``. A blank value
    (``--changed "$RANGE"`` with RANGE unset) is an invalid request, not an option left out (BACK-3246)."""

    def __init__(self, *args, **kwargs):
        kwargs['allow_abbrev'] = False
        super().__init__(*args, **kwargs)
        self.register('action', None, ScalarOnceAction)  # an add_argument with no action names None
        self.register('action', 'store', ScalarOnceAction)

    def judges_blank(self, action: argparse.Action) -> bool:
        """Whether this parser refuses a blank value of *action*; a declared noun's binder judges its own controls."""
        return bool(action.option_strings)

    def _get_values(self, action, arg_strings):
        """argparse's one conversion of what an option was given. An option with its own words for a blank (a level, a
        number, a choice) has refused it here already."""
        values = super()._get_values(action, arg_strings)
        if self.judges_blank(action):
            option = next((name for name in action.option_strings if name.startswith('--')), action.option_strings[0])
            if any(_is_blank(option, value) for value in arg_strings):
                raise argparse.ArgumentError(None, f'{option} needs a value: {option} {action.metavar or action.dest.upper()}')
        return values

    def _print_message(self, message, file=None):
        """argparse drops an error in writing help or the version, so a full disk read as success (BACK-3164)."""
        if message:
            (file or sys.stderr).write(message)
