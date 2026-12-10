from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from jams.models import Criterion, Entry, Jam, Rating

# Days from now of (start, entries close, voting closes) that put a jam into each phase.
DAYS = {Jam.UPCOMING: (2, 5, 12), Jam.RUNNING: (-1, 2, 9), Jam.VOTING: (-5, -2, 5), Jam.FINISHED: (-20, -17, -10)}


def make_jam(phase=Jam.RUNNING, slug=None, criteria=("Fun", "Theme")):
    start, close, end = (timezone.now() + timedelta(days=days) for days in DAYS[phase])
    jam = Jam.objects.create(title=f"{phase.title()} Jam", slug=slug or f"{phase}-jam", theme="Secret theme", description="About it.",
                             starts_at=start, submissions_close_at=close, voting_closes_at=end)
    for position, name in enumerate(criteria):
        Criterion.objects.create(jam=jam, name=name, position=position)
    return jam


def make_user(name):
    return get_user_model().objects.create_user(username=name, password="a-long-test-password")


def make_entry(jam, author, title=None, **fields):
    author = author if not isinstance(author, str) else make_user(author)
    return Entry.objects.create(jam=jam, author=author, title=title or f"Game of {author.username}", pitch="A pitch.", play_url="https://example.org/game", **fields)


def rate(entry, voter, *scores):
    """One score per criterion of the jam, in their order."""
    voter = voter if not isinstance(voter, str) else (get_user_model().objects.filter(username=voter).first() or make_user(voter))
    for criterion, score in zip(entry.jam.criteria.all(), scores):
        Rating.objects.create(entry=entry, voter=voter, criterion=criterion, score=score)
    return voter
