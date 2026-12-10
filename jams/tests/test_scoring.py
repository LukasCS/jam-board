from django.test import TestCase

from jams import scoring
from jams.models import Jam

from .base import make_entry, make_jam, make_user, rate


class Ranking(TestCase):
    def setUp(self):
        self.jam = make_jam(Jam.FINISHED, criteria=("Fun",))

    def row(self, title):
        return next(row for row in scoring.results(self.jam) if row.entry.title == title)

    def test_the_formula(self):
        # weight 4, jam average 3.0: two fives are counted as (4*3 + 10) / (4 + 2)
        self.assertAlmostEqual(scoring.adjusted(total=10, n=2, jam_average=3.0, weight=4), 22 / 6)
        self.assertEqual(scoring.adjusted(total=0, n=0, jam_average=3.0, weight=4), 3.0)

    def test_three_kind_friends_do_not_beat_thirty_honest_strangers(self):
        loved, hyped = make_entry(self.jam, "ana", "Loved by many"), make_entry(self.jam, "beto", "Hyped by three")
        fillers = [make_entry(self.jam, f"maker{i}", f"Filler {i}") for i in range(3)]
        voters = [make_user(f"voter{i}") for i in range(30)]
        for i, voter in enumerate(voters):
            rate(loved, voter, 5 if i % 5 else 4)                    # 24 fives and 6 fours: 4.8
            for filler in fillers:
                rate(filler, voter, 3)
        for voter in voters[:3]:
            rate(hyped, voter, 5)                                     # 5.0 from three people
        loved_row, hyped_row = self.row("Loved by many"), self.row("Hyped by three")
        fun = self.jam.criteria.get().pk
        self.assertEqual((hyped_row.scores[fun]["average"], round(loved_row.scores[fun]["average"], 2)), (5.0, 4.8))
        self.assertEqual((loved_row.rank, hyped_row.rank), (1, 2))
        self.assertLess(hyped_row.overall, loved_row.overall)
        self.assertGreater(hyped_row.overall, self.row("Filler 0").overall, "still far better than an average game")

    def test_equal_scores_share_a_place_and_the_next_place_is_skipped(self):
        for name, score in (("a", 5), ("b", 4), ("c", 4), ("d", 2)):
            entry = make_entry(self.jam, name, f"Game {name}")
            for voter in ("v1", "v2"):
                rate(entry, voter, score)
        self.assertEqual([(row.entry.title, row.rank) for row in scoring.results(self.jam)],
                         [("Game a", 1), ("Game b", 2), ("Game c", 2), ("Game d", 4)])

    def test_a_game_nobody_rated_is_listed_last_without_a_place(self):
        rate(make_entry(self.jam, "ana", "Rated"), "v1", 3)
        make_entry(self.jam, "beto", "Unrated")
        rows = scoring.results(self.jam)
        self.assertEqual([(row.entry.title, row.rank, row.overall) for row in rows], [("Rated", 1, 3.0), ("Unrated", None, None)])

    def test_a_disqualified_game_is_not_in_the_ranking_and_does_not_move_the_average(self):
        good, cheat = make_entry(self.jam, "ana", "Good"), make_entry(self.jam, "beto", "Cheat", disqualified=True)
        rate(good, "v1", 4)
        for voter in ("v1", "v2", "v3"):
            rate(cheat, voter, 5)
        rows = scoring.results(self.jam)
        self.assertEqual([row.entry.title for row in rows], ["Good"])
        self.assertEqual(rows[0].overall, 4.0)

    def test_each_criterion_has_its_own_best_game(self):
        jam = make_jam(Jam.FINISHED, slug="two", criteria=("Fun", "Sound"))
        fun_game, loud_game = make_entry(jam, "ana", "Fun one"), make_entry(jam, "beto", "Loud one")
        for voter in ("v1", "v2"):
            rate(fun_game, voter, 5, 2)
            rate(loud_game, voter, 3, 5)
        best = {row.entry.title: row.best_in for row in scoring.results(jam)}
        self.assertEqual(best, {"Fun one": ["Fun"], "Loud one": ["Sound"]})

    def test_the_ranking_costs_three_queries_whatever_the_size(self):
        voters = [make_user(f"voter{i}") for i in range(6)]
        for i in range(12):
            entry = make_entry(self.jam, f"maker{i}", f"Game {i}")
            for voter in voters[: i % 6 + 1]:
                rate(entry, voter, 1 + i % 5)
        with self.assertNumQueries(3):
            rows = scoring.results(self.jam)
            [(row.entry.author.username, row.overall) for row in rows]
        self.assertEqual(len(rows), 12)


class RatingQueue(TestCase):
    def test_games_with_the_fewest_voters_come_first(self):
        jam = make_jam(Jam.VOTING)
        many, few, none = make_entry(jam, "ana", "Many"), make_entry(jam, "beto", "Few"), make_entry(jam, "caro", "None")
        for voter in ("v1", "v2", "v3"):
            rate(many, voter, 4, 4)
        rate(few, "v1", 4, 4)
        self.assertEqual([entry.title for entry in scoring.rating_queue(jam, make_user("dario"))], ["None", "Few", "Many"])

    def test_what_somebody_rated_already_goes_behind_and_their_own_game_last(self):
        jam, ana = make_jam(Jam.VOTING), make_user("ana")
        mine, rated, fresh, busy = make_entry(jam, ana, "Mine"), make_entry(jam, "beto", "Rated"), make_entry(jam, "caro", "Fresh"), make_entry(jam, "dario", "Busy")
        rate(rated, ana, 4, 4)
        for voter in ("v1", "v2"):
            rate(busy, voter, 3, 3)
            rate(fresh, voter, 3, 3)
        rate(busy, "v3", 3, 3)
        self.assertEqual([entry.title for entry in scoring.rating_queue(jam, ana, rated={rated.pk})], ["Fresh", "Busy", "Rated", "Mine"])

    def test_among_equals_the_order_differs_between_people_and_is_stable_for_one(self):
        jam = make_jam(Jam.VOTING)
        for i in range(8):
            make_entry(jam, f"maker{i}", f"Game {i}")
        people = [make_user(f"p{i}") for i in range(6)]
        orders = [tuple(entry.title for entry in scoring.rating_queue(jam, person)) for person in people]
        self.assertGreater(len(set(orders)), 1, "everybody got the same order: the first game would get all the ratings")
        self.assertEqual(orders[0], tuple(entry.title for entry in scoring.rating_queue(jam, people[0])))
