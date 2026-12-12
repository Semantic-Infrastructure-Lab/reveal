#!/usr/bin/env python3
"""Generate the capability x language tier scorecard from reveal.capabilities (BACK-1900).

Usage:
    python scripts/generate_scorecard.py              # print Markdown table to stdout
    python scripts/generate_scorecard.py --update PATH # update BEGIN/END GENERATED block in PATH
    python scripts/generate_scorecard.py --check PATH  # exit 1 if PATH's generated block drifted
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from reveal.capabilities import render_capability_scorecard_markdown

BEGIN_MARKER = '<!-- BEGIN GENERATED: BACK-1900 -->'
END_MARKER = '<!-- END GENERATED: BACK-1900 -->'


def _replace_block(text: str, rendered: str) -> str:
    if BEGIN_MARKER not in text or END_MARKER not in text:
        raise ValueError(f'Missing {BEGIN_MARKER} / {END_MARKER} markers')
    start = text.index(BEGIN_MARKER) + len(BEGIN_MARKER)
    end = text.index(END_MARKER)
    return text[:start] + '\n' + rendered + text[end:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Generate capability x language tier scorecard from live registry.')
    parser.add_argument('--update', type=Path, help='Update the generated block in this Markdown file')
    parser.add_argument('--check', type=Path, help='Fail (exit 1) if the generated block in this file drifted')
    args = parser.parse_args(argv)

    rendered = render_capability_scorecard_markdown()
    if args.update:
        current = args.update.read_text(encoding='utf-8')
        updated = _replace_block(current, rendered)
        args.update.write_text(updated, encoding='utf-8')
        print(f'Updated {args.update}')
        return 0
    if args.check:
        current = args.check.read_text(encoding='utf-8')
        expected = _replace_block(current, rendered)
        if current != expected:
            print(f'DRIFT: {args.check} generated capability table is out of date; run generate_scorecard.py --update',
                  file=sys.stderr)
            return 1
        print(f'OK: {args.check} matches live capability_tier_table()')
        return 0
    sys.stdout.write(rendered)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
