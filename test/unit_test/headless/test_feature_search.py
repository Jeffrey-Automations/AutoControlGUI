"""What a few typed letters find on the home page and in the command palette."""
import pytest

from je_auto_control.gui.feature_search import ELSEWHERE, IN_TITLE, STARTS, WORDS_IN_TITLE, match_rank


@pytest.mark.parametrize("query, title, more, rank", [
    ("sch", "Scheduler", (), STARTS),
    ("SCHED", "Scheduler", (), STARTS),
    ("desk", "Remote Desktop", (), IN_TITLE),
    ("desktop remote", "Remote Desktop", (), WORDS_IN_TITLE),
    ("inbox", "Email Triggers", ("Run a script when the inbox gets a message.",), ELSEWHERE),
    ("email inbox", "Email Triggers", ("Run a script when the inbox gets a message.",), ELSEWHERE),
    ("inbox zebra", "Email Triggers", ("Run a script when the inbox gets a message.",), None),
    ("zebra", "Scheduler", ("cron",), None),
])
def test_a_hit_in_the_title_outranks_one_in_the_description(query, title, more, rank):
    assert match_rank(query, title, more) == rank


def test_an_empty_search_leaves_everything():
    assert match_rank("  ", "Anything") is not None
