from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from jams.models import Criterion, Entry, Jam, Rating

from .base import make_entry, make_jam, make_user, rate


class JamPhases(TestCase):
    def test_a_jam_goes_through_four_phases_and_each_boundary_belongs_to_the_later_one(self):
        jam = make_jam(Jam.RUNNING)
        second = timedelta(seconds=1)
        self.assertEqual(jam.phase(jam.starts_at - second), Jam.UPCOMING)
        self.assertEqual(jam.phase(jam.starts_at), Jam.RUNNING)
        self.assertEqual(jam.phase(jam.submissions_close_at - second), Jam.RUNNING)
        self.assertEqual(jam.phase(jam.submissions_close_at), Jam.VOTING)
        self.assertEqual(jam.phase(jam.voting_closes_at - second), Jam.VOTING)
        self.assertEqual(jam.phase(jam.voting_closes_at), Jam.FINISHED)

    def test_the_database_finds_the_same_phase_as_the_model(self):
        jams = [make_jam(phase) for phase in Jam.PHASES]
        for jam in jams:
            for phase in Jam.PHASES:
                self.assertEqual(Jam.objects.in_phase(phase).filter(pk=jam.pk).exists(), jam.phase() == phase, f"{jam} in {phase}")

    def test_the_theme_is_a_secret_until_the_start(self):
        self.assertNotIn("Secret theme", make_jam(Jam.UPCOMING).theme_for_the_public())
        self.assertEqual(make_jam(Jam.RUNNING).theme_for_the_public(), "Secret theme")

    def test_next_change_names_what_comes_next(self):
        self.assertEqual(make_jam(Jam.UPCOMING).next_change()[0], "Starts")
        self.assertEqual(make_jam(Jam.VOTING).next_change()[0], "Voting closes")
        self.assertEqual(make_jam(Jam.FINISHED).next_change(), (None, None))


class RulesTheDatabaseKeeps(TestCase):
    """These are tried with plain creates, past every form: the database itself must refuse."""

    def refused(self, create):
        with self.assertRaises(IntegrityError), transaction.atomic():
            create()

    def test_the_dates_of_a_jam_must_be_in_order(self):
        now = timezone.now()
        self.refused(lambda: Jam.objects.create(title="Backwards", slug="b", theme="t", description="d", starts_at=now,
                                                submissions_close_at=now - timedelta(days=1), voting_closes_at=now + timedelta(days=1)))
        self.refused(lambda: Jam.objects.create(title="No voting time", slug="n", theme="t", description="d", starts_at=now,
                                                submissions_close_at=now + timedelta(days=1), voting_closes_at=now + timedelta(days=1)))

    def test_one_entry_per_person_and_jam(self):
        jam, other, ana = make_jam(Jam.RUNNING), make_jam(Jam.VOTING), make_user("ana")
        make_entry(jam, ana)
        make_entry(other, ana)                      # another jam is fine
        self.refused(lambda: make_entry(jam, ana, title="A second one"))

    def test_a_score_is_from_1_to_5_and_given_once(self):
        entry = make_entry(make_jam(Jam.VOTING), "ana")
        fun, beto = entry.jam.criteria.first(), make_user("beto")
        for score in (0, 6):
            self.refused(lambda: Rating.objects.create(entry=entry, voter=beto, criterion=fun, score=score))
        Rating.objects.create(entry=entry, voter=beto, criterion=fun, score=5)
        self.refused(lambda: Rating.objects.create(entry=entry, voter=beto, criterion=fun, score=4))

    def test_a_jam_has_each_criterion_once(self):
        jam = make_jam()
        self.refused(lambda: Criterion.objects.create(jam=jam, name="Fun"))

    def test_teammates_count_as_makers(self):
        ana, beto, caro = make_user("ana"), make_user("beto"), make_user("caro")
        entry = make_entry(make_jam(), ana)
        entry.teammates.add(beto)
        entry = Entry.objects.prefetch_related("teammates").get(pk=entry.pk)
        self.assertEqual([entry.made_by(person) for person in (ana, beto, caro)], [True, True, False])

    def test_deleting_a_jam_takes_its_entries_and_scores_with_it(self):
        entry = make_entry(make_jam(Jam.VOTING), "ana")
        rate(entry, "beto", 4, 4)
        entry.jam.delete()
        self.assertEqual((Entry.objects.count(), Rating.objects.count()), (0, 0))
