"""Who may do what, and when. Views ask here, so that every rule has one place and its own tests."""
from .models import Jam


def may_submit(user, jam, now=None) -> tuple[bool, str]:
    if not user.is_authenticated:
        return False, "Sign in to hand in a game."
    phase = jam.phase(now)
    if phase == Jam.UPCOMING:
        return False, "The jam has not started yet."
    if phase != Jam.RUNNING:
        return False, "Entries are closed."
    return True, ""


def may_rate(user, entry, now=None) -> tuple[bool, str]:
    phase = entry.jam.phase(now)
    if phase == Jam.FINISHED:
        return False, "Voting is over."
    if phase != Jam.VOTING:
        return False, "Voting opens when entries close."
    if not user.is_authenticated:
        return False, "Sign in to rate this game."
    if entry.disqualified:
        return False, "This entry was disqualified."
    if entry.made_by(user):
        return False, "You cannot rate your own game."
    return True, ""


def may_comment(user, entry, now=None) -> tuple[bool, str]:
    if not user.is_authenticated:
        return False, "Sign in to leave feedback."
    if entry.jam.phase(now) == Jam.UPCOMING:
        return False, "The jam has not started yet."
    return True, ""
