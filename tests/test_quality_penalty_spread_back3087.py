"""BACK-3087: past the cap on the findings penalty, more findings still lower the score."""
import pytest

from reveal.adapters.stats.metrics import calculate_quality_score


def score(medium):
    return calculate_quality_score(5, 10, 0, 0, 10, {}, {'medium': medium})


@pytest.mark.parametrize('medium,expected', [(0, 100), (5, 90), (20, 60)])
def test_scores_up_to_the_cap_are_unchanged(medium, expected):
    assert score(medium) == expected


def test_files_past_the_cap_no_longer_tie():
    assert 60 > score(30) > score(60) > score(600) > 40
