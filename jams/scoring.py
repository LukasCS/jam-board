"""The ranking of a finished jam, and the order in which entries are offered for rating.

A plain average is unfair in a jam: an entry that three friends gave 5 would beat an entry that thirty
strangers gave 4.6. So each average is pulled towards the jam's own average, strongly when an entry has few
ratings and hardly at all when it has many:

    adjusted = (weight * jam_average + sum_of_scores) / (weight + number_of_ratings)

where weight is the median number of ratings an entry got in that jam (at least 1). An entry with exactly the
median number of ratings is pulled half way.
"""
import hashlib
from dataclasses import dataclass, field
from statistics import median

from django.db.models import Count, Sum

from .models import Rating


@dataclass
class Row:
    entry: object
    scores: dict = field(default_factory=dict)      # criterion id -> {"n", "average", "adjusted"}
    voters: int = 0
    overall: float | None = None                    # None: nobody rated it, it is listed without a rank
    rank: int | None = None
    best_in: list = field(default_factory=list)     # names of the criteria this entry leads


def adjusted(total: float, n: int, jam_average: float, weight: float) -> float:
    return (weight * jam_average + total) / (weight + n)


def results(jam) -> list[Row]:
    """The ranking, best first. Three queries, however many entries and ratings there are."""
    criteria = list(jam.criteria.all())
    entries = list(jam.entries.filter(disqualified=False).select_related("author"))
    sums = {(r["entry_id"], r["criterion_id"]): r for r in
            Rating.objects.filter(entry__jam=jam, entry__disqualified=False).values("entry_id", "criterion_id").annotate(n=Count("id"), total=Sum("score"))}
    rows = [Row(entry) for entry in entries]
    for criterion in criteria:
        counts = [sums.get((entry.pk, criterion.pk), {"n": 0})["n"] for entry in entries]
        given = sum(counts)
        if not given:
            continue
        jam_average = sum(r["total"] for (_, c), r in sums.items() if c == criterion.pk) / given
        weight = max(1, median(counts))
        for row in rows:
            got = sums.get((row.entry.pk, criterion.pk))
            if got:
                row.scores[criterion.pk] = {"n": got["n"], "average": got["total"] / got["n"], "adjusted": adjusted(got["total"], got["n"], jam_average, weight)}
                row.voters = max(row.voters, got["n"])
    for row in rows:
        if row.scores:
            row.overall = round(sum(score["adjusted"] for score in row.scores.values()) / len(row.scores), 2)
    ranked = sorted((row for row in rows if row.overall is not None), key=lambda row: (-row.overall, row.entry.title.lower()))
    for position, row in enumerate(ranked, 1):
        # Two entries that show the same score share the place; the next one skips a place (1, 2, 2, 4).
        row.rank = ranked[position - 2].rank if position > 1 and ranked[position - 2].overall == row.overall else position
    for criterion in criteria:
        scored = [row for row in ranked if criterion.pk in row.scores]
        if scored:
            max(scored, key=lambda row: row.scores[criterion.pk]["adjusted"]).best_in.append(criterion.name)
    return ranked + sorted((row for row in rows if row.overall is None), key=lambda row: row.entry.title.lower())


def rating_queue(jam, user, rated=frozenset()) -> list:
    """The entries of a jam in the order they are offered to this person for rating.

    First what this person can still rate, then what they rated already (ids in `rated`), then their own.
    Inside each group the games with the fewest voters come first, so that no game is left without ratings.
    Games with equally many voters come in an order that differs from person to person but is always the same
    for one person: otherwise the game at the top of everybody's list would get all the ratings."""
    entries = list(jam.entries.filter(disqualified=False).select_related("author").prefetch_related("teammates")
                   .annotate(voter_count=Count("ratings__voter", distinct=True)))
    shuffle = lambda entry: hashlib.sha256(f"{user.pk}:{entry.pk}".encode()).hexdigest()
    done = lambda entry: 2 if entry.made_by(user) else 1 if entry.pk in rated else 0
    return sorted(entries, key=lambda entry: (done(entry), entry.voter_count, shuffle(entry)))
