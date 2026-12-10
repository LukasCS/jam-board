"""A game jam and what happens in it: people hand in games, then rate each other's, then a ranking is made.

The rules that must never be broken are constraints of the database, not only checks in forms: the dates of
a jam are in order, a person has one entry per jam and one score per entry and criterion, a score is 1 to 5.
"""
from django.conf import settings
from django.db import models
from django.db.models import Count, F, Q
from django.urls import reverse
from django.utils import timezone


class JamQuerySet(models.QuerySet):
    def with_entry_count(self):
        return self.annotate(entry_count=Count("entries", filter=Q(entries__disqualified=False), distinct=True))

    def in_phase(self, phase, now=None):
        now = now or timezone.now()
        return self.filter({
            Jam.UPCOMING: Q(starts_at__gt=now),
            Jam.RUNNING: Q(starts_at__lte=now, submissions_close_at__gt=now),
            Jam.VOTING: Q(submissions_close_at__lte=now, voting_closes_at__gt=now),
            Jam.FINISHED: Q(voting_closes_at__lte=now),
        }[phase])


class Jam(models.Model):
    UPCOMING, RUNNING, VOTING, FINISHED = "upcoming", "running", "voting", "finished"
    PHASES = [UPCOMING, RUNNING, VOTING, FINISHED]

    title = models.CharField(max_length=80)
    slug = models.SlugField(unique=True)
    theme = models.CharField(max_length=80, help_text="Shown to nobody before the jam starts.")
    description = models.TextField(help_text="Public from the moment the jam is created: do not name the theme here.")
    starts_at = models.DateTimeField()
    submissions_close_at = models.DateTimeField()
    voting_closes_at = models.DateTimeField()

    objects = JamQuerySet.as_manager()

    class Meta:
        ordering = ["-starts_at"]
        constraints = [
            models.CheckConstraint(condition=Q(starts_at__lt=F("submissions_close_at")) & Q(submissions_close_at__lt=F("voting_closes_at")),
                                   name="jam_dates_in_order", violation_error_message="A jam starts, then closes for entries, then closes for voting."),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("jam", args=[self.slug])

    def phase(self, now=None):
        now = now or timezone.now()
        if now < self.starts_at:
            return self.UPCOMING
        if now < self.submissions_close_at:
            return self.RUNNING
        return self.VOTING if now < self.voting_closes_at else self.FINISHED

    def next_change(self, now=None):
        """What happens next and when: ("Starts", datetime), or (None, None) when the jam is over."""
        return {self.UPCOMING: ("Starts", self.starts_at), self.RUNNING: ("Entries close", self.submissions_close_at),
                self.VOTING: ("Voting closes", self.voting_closes_at), self.FINISHED: (None, None)}[self.phase(now)]

    def theme_for_the_public(self, now=None):
        return "A secret until the jam starts" if self.phase(now) == self.UPCOMING else self.theme


class Criterion(models.Model):
    jam = models.ForeignKey(Jam, on_delete=models.CASCADE, related_name="criteria")
    name = models.CharField(max_length=30)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        verbose_name_plural = "criteria"
        constraints = [models.UniqueConstraint(fields=["jam", "name"], name="one_criterion_of_a_name_per_jam")]

    def __str__(self):
        return self.name


class Entry(models.Model):
    jam = models.ForeignKey(Jam, on_delete=models.CASCADE, related_name="entries")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entries")
    teammates = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="team_entries")
    title = models.CharField(max_length=60)
    pitch = models.CharField(max_length=140, help_text="One line that makes people want to play.")
    description = models.TextField(blank=True)
    play_url = models.URLField(help_text="Where the game can be played or downloaded.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    disqualified = models.BooleanField(default=False)
    disqualified_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "entries"
        constraints = [models.UniqueConstraint(fields=["jam", "author"], name="one_entry_per_person_per_jam")]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("entry", args=[self.jam.slug, self.pk])

    def made_by(self, user):
        """True for the author and the teammates: the people who may not rate this entry."""
        if not user.is_authenticated:
            return False
        return user.pk == self.author_id or any(mate.pk == user.pk for mate in self.teammates.all())


class Rating(models.Model):
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="ratings")
    voter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings")
    criterion = models.ForeignKey(Criterion, on_delete=models.CASCADE, related_name="ratings")
    score = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["entry", "voter", "criterion"], name="one_score_per_voter_entry_and_criterion"),
            models.CheckConstraint(condition=Q(score__gte=1, score__lte=5), name="score_from_1_to_5"),
        ]

    def __str__(self):
        return f"{self.voter} gave {self.entry} {self.score} for {self.criterion}"


class Comment(models.Model):
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments")
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author} on {self.entry}"
