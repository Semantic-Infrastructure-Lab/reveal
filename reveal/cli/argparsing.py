"""The one argument-parser class every reveal command line is parsed with (BACK-2705)."""

import argparse
import sys

from ..utils.query_binding import ScalarOnceAction


class AppendListAction(argparse.Action):
    """A comma-separated selection given again adds to it, as a repeated ``--exclude`` does (COMMAND_MODEL "Conflicting
    values": selections repeat and combine; BACK-3241). The value stays one comma-joined string, as its readers split it."""

    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, ','.join(filter(None, (getattr(namespace, self.dest, None), values))))


def comma_list(value: str) -> str:
    """argparse ``type`` of an option holding a comma-separated list: the text as typed. A list that names nothing
    (``,``) is a blank value (BACK-3246)."""
    return value


def _is_blank(action: argparse.Action, value: str) -> bool:
    """Whether *value* says nothing for *action*: empty, whitespace, or a list of nothing."""
    return not (value.replace(',', ' ') if action.type is comma_list else value).strip()


class RevealArgumentParser(argparse.ArgumentParser):
    """A long option is spelled in full: argparse's unique-prefix expansion is off on every parser reveal builds (the
    main parser, each subcommand's, their subparsers, the global options parent, ``reveal-mcp``), so an abbreviation
    (``--lim``, ``--no-git``) is an unknown option with the same refusal as any other, never a second, undeclared
    spelling of a flag (COMMAND_MODEL "Spellings"). Subparsers made with ``add_subparsers`` inherit the class.

    An option that takes a value is a setting: given twice with different values it is an invalid request naming both, not
    last-wins (COMMAND_MODEL "Conflicting values", BACK-2654); a repeatable option declares ``append`` or
    ``AppendListAction``. A blank value (``--changed "$RANGE"`` with RANGE unset) is an invalid request, not an option
    left out (BACK-3246), and so is a blank positional: ``reveal imports "$DIR"`` scanned the current folder, and a lone
    space names it on Windows (BACK-3540)."""

    def __init__(self, *args, **kwargs):
        kwargs['allow_abbrev'] = False
        super().__init__(*args, **kwargs)
        self.register('action', None, ScalarOnceAction)  # an add_argument with no action names None
        self.register('action', 'store', ScalarOnceAction)

    def judges_blank(self, action: argparse.Action) -> bool:
        """Whether this parser refuses a blank value of *action*; a declared noun's binder judges its own controls, and
        a positional says so itself when a blank is an answer there (``accept_blank``)."""
        return not getattr(action, 'accepts_blank', False)

    def _get_values(self, action, arg_strings):
        """argparse's one conversion of what an option was given. An option with its own words for a blank (a level, a
        number, a choice) has refused it here already."""
        values = super()._get_values(action, arg_strings)
        if self.judges_blank(action) and any(_is_blank(action, value) for value in arg_strings):
            word = action.metavar or action.dest.upper()
            if not action.option_strings:
                raise argparse.ArgumentError(None, f'{word} is blank: give it a value')
            option = next((name for name in action.option_strings if name.startswith('--')), action.option_strings[0])
            raise argparse.ArgumentError(None, f'{option} needs a value: {option} {word}')
        return values

    def _print_message(self, message, file=None):
        """argparse drops an error in writing help or the version, so a full disk read as success (BACK-3164)."""
        if message:
            (file or sys.stderr).write(message)
