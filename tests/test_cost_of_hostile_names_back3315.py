"""What a message costs does not grow with the number of hostile names a folder holds (BACK-3315).

Each message was searched for every name, so 3,000 names and a message for each took ``ast`` from 0.55 s to 13.9 s. Steps
are counted, not seconds: the calls and generator steps of one message, among ten names and among three thousand.
"""
import sys

from reveal.utils import shown_names


def steps_of_a_message(names):
    shown_names.forget_names()
    for number in range(names):
        shown_names.noted_name(f'src/m\x1b{number:04}.py')
    steps = 0

    def count(frame, event, argument):
        nonlocal steps
        steps += 1

    sys.setprofile(count)
    try:
        said = shown_names.names_quoted_in('Warning: could not read src/m\x1b0003.py: PermissionError')
    finally:
        sys.setprofile(None)
    assert said == r'Warning: could not read "src/m\0330003.py": PermissionError'
    return steps


def test_a_message_costs_the_same_among_ten_names_and_three_thousand():
    assert steps_of_a_message(3000) <= steps_of_a_message(10) * 2


def test_control_a_message_is_still_searched():
    assert steps_of_a_message(10) > 10
