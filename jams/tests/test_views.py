"""The site as a visitor meets it, through Django's test client: who may do what in which phase."""
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from jams.models import Comment, Entry, Jam, Rating

from .base import make_entry, make_jam, make_user, rate

GAME = {"title": "Umbrella Knight", "pitch": "Parry the storm.", "description": "", "play_url": "https://example.org/uk", "teammate_names": ""}


class HandingIn(TestCase):
    def setUp(self):
        self.jam, self.ana = make_jam(Jam.RUNNING), make_user("ana")

    def test_a_visitor_is_sent_to_sign_in_and_comes_back_to_the_form(self):
        url = reverse("entry-edit", args=[self.jam.slug])
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_handing_in_and_changing_keeps_one_entry(self):
        self.client.force_login(self.ana)
        url = reverse("entry-edit", args=[self.jam.slug])
        response = self.client.post(url, GAME, follow=True)
        entry = Entry.objects.get()
        self.assertRedirects(response, entry.get_absolute_url())
        self.assertContains(response, "Your game is in.")
        self.assertContains(self.client.get(url), 'value="Umbrella Knight"')          # the form now shows the entry
        self.client.post(url, GAME | {"title": "Umbrella Knight II"})
        self.assertEqual([entry.title for entry in Entry.objects.all()], ["Umbrella Knight II"])

    def test_teammates_are_checked_by_name(self):
        self.client.force_login(self.ana)
        make_user("beto")
        url = reverse("entry-edit", args=[self.jam.slug])
        self.assertContains(self.client.post(url, GAME | {"teammate_names": "beto, nobody"}), "No such user: nobody.")
        self.assertContains(self.client.post(url, GAME | {"teammate_names": "ana"}), "You are the author already")
        self.assertEqual(Entry.objects.count(), 0)
        self.client.post(url, GAME | {"teammate_names": " beto ,"})
        self.assertEqual([mate.username for mate in Entry.objects.get().teammates.all()], ["beto"])

    def test_a_form_with_mistakes_says_which(self):
        self.client.force_login(self.ana)
        response = self.client.post(reverse("entry-edit", args=[self.jam.slug]), GAME | {"title": "", "play_url": "not a link"})
        self.assertContains(response, "This field is required.")
        self.assertContains(response, "Enter a valid URL.")

    def test_no_entries_before_the_start_or_after_the_close(self):
        self.client.force_login(self.ana)
        for phase, reason in ((Jam.UPCOMING, "The jam has not started yet."), (Jam.VOTING, "Entries are closed."), (Jam.FINISHED, "Entries are closed.")):
            jam = make_jam(phase)
            response = self.client.post(reverse("entry-edit", args=[jam.slug]), GAME, follow=True)
            self.assertContains(response, reason)
        self.assertEqual(Entry.objects.count(), 0)


class Rating_(TestCase):
    def setUp(self):
        self.jam = make_jam(Jam.VOTING)
        self.entry, self.beto = make_entry(self.jam, "ana"), make_user("beto")
        self.fun, self.theme = self.jam.criteria.all()
        self.url = reverse("rate", args=[self.jam.slug, self.entry.pk])

    def scores(self, fun, theme):
        return {f"criterion_{self.fun.pk}": fun, f"criterion_{self.theme.pk}": theme}

    def test_rating_and_changing_the_rating_never_makes_a_second_vote(self):
        self.client.force_login(self.beto)
        self.assertContains(self.client.post(self.url, self.scores(5, 4), follow=True), "Rating saved.")
        self.client.post(self.url, self.scores(2, 3))
        self.assertEqual(sorted(Rating.objects.values_list("criterion__name", "score")), [("Fun", 2), ("Theme", 3)])
        page = self.client.get(self.entry.get_absolute_url())
        self.assertContains(page, "Change my rating")
        self.assertContains(page, f'<input type="radio" name="criterion_{self.fun.pk}" value="2" class="pxl-radio" required id="id_criterion_{self.fun.pk}_1" checked>', html=True)

    def test_every_criterion_needs_a_score_from_1_to_5(self):
        self.client.force_login(self.beto)
        for bad in (self.scores(5, ""), self.scores(6, 3), self.scores(0, 3), self.scores("many", 3), {}):
            self.assertContains(self.client.post(self.url, bad, follow=True), "Give a score from 1 to 5 for every criterion.")
        self.assertEqual(Rating.objects.count(), 0)

    def test_nobody_rates_their_own_game_teammates_included(self):
        self.entry.teammates.add(make_user("caro"))
        for maker in ("ana", "caro"):
            self.client.login(username=maker, password="a-long-test-password")
            self.assertContains(self.client.post(self.url, self.scores(5, 5), follow=True), "You cannot rate your own game.")
            self.assertNotContains(self.client.get(self.entry.get_absolute_url()), "Save my rating")
        self.assertEqual(Rating.objects.count(), 0)

    def test_rating_only_while_voting_is_open(self):
        self.client.force_login(self.beto)
        for phase, reason in ((Jam.RUNNING, "Voting opens when entries close."), (Jam.FINISHED, "Voting is over.")):
            entry = make_entry(make_jam(phase), f"maker-{phase}")
            fun, theme = entry.jam.criteria.all()
            response = self.client.post(reverse("rate", args=[entry.jam.slug, entry.pk]), {f"criterion_{fun.pk}": 5, f"criterion_{theme.pk}": 5}, follow=True)
            self.assertContains(response, reason)
        self.assertEqual(Rating.objects.count(), 0)

    def test_a_disqualified_game_cannot_be_rated(self):
        Entry.objects.filter(pk=self.entry.pk).update(disqualified=True, disqualified_reason="Made before the jam.")
        self.client.force_login(self.beto)
        self.assertContains(self.client.post(self.url, self.scores(5, 5), follow=True), "This entry was disqualified.")
        self.assertContains(self.client.get(self.entry.get_absolute_url()), "Made before the jam.")

    def test_visitors_cannot_rate_and_rating_is_never_done_by_a_link(self):
        self.assertRedirects(self.client.post(self.url, self.scores(5, 5)), f"{reverse('login')}?next={self.url}")
        self.client.force_login(self.beto)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(Rating.objects.count(), 0)

    def test_scores_stay_hidden_until_voting_closes(self):
        rate(self.entry, "caro", 5, 5)
        for page in (self.jam.get_absolute_url(), self.entry.get_absolute_url()):
            response = self.client.get(page)
            self.assertNotContains(response, "5.00")
            self.assertNotContains(response, "Place 1")


class Pages(TestCase):
    def test_home_groups_the_jams_by_phase_with_the_running_ones_first(self):
        for phase in Jam.PHASES:
            make_entry(make_jam(phase), f"maker-{phase}")
        html = self.client.get(reverse("home")).content.decode()
        order = [html.index(title) for title in ("Running now", "Voting now", "Coming up", "Finished")]
        self.assertEqual(order, sorted(order))
        self.assertIn("A secret until the jam starts", html)
        self.assertEqual(html.count("Secret theme"), 3)                 # the upcoming jam does not tell

    def test_an_upcoming_jam_shows_neither_theme_nor_entries(self):
        jam = make_jam(Jam.UPCOMING)
        entry = make_entry(jam, "ana")                                   # cannot happen through the site; even so it stays hidden
        self.assertNotContains(self.client.get(jam.get_absolute_url()), "Secret theme")
        self.assertEqual(self.client.get(entry.get_absolute_url()).status_code, 404)

    def test_a_finished_jam_shows_the_ranking_and_each_game_its_scores(self):
        jam = make_jam(Jam.FINISHED)
        winner, second = make_entry(jam, "ana", "Winner"), make_entry(jam, "beto", "Second")
        for voter in ("v1", "v2"):
            rate(winner, voter, 5, 4)
            rate(second, voter, 3, 3)
        html = self.client.get(jam.get_absolute_url()).content.decode()
        self.assertLess(html.index("Winner"), html.index("Second"))
        self.assertIn("Best Fun", html)
        page = self.client.get(winner.get_absolute_url())
        self.assertContains(page, "Place 1 with")
        self.assertContains(page, "5.00 from 2")
        self.assertNotContains(page, "Save my rating")

    def test_an_entry_of_another_jam_is_not_found_under_this_jam(self):
        entry, other = make_entry(make_jam(Jam.RUNNING), "ana"), make_jam(Jam.VOTING)
        self.assertEqual(self.client.get(reverse("entry", args=[other.slug, entry.pk])).status_code, 404)

    def test_the_jam_page_costs_the_same_number_of_queries_for_3_and_for_30_games(self):
        def queries(jam, games):
            voters = [make_user(f"{jam.slug}-voter{i}") for i in range(4)]
            for i in range(games):
                entry = make_entry(jam, f"{jam.slug}-maker{i}")
                for voter in voters[: i % 4 + 1]:
                    rate(entry, voter, 3, 4)
            with CaptureQueriesContext(connection) as captured:
                self.assertEqual(self.client.get(jam.get_absolute_url()).status_code, 200)
            return len(captured)
        for phase in (Jam.RUNNING, Jam.VOTING, Jam.FINISHED):
            small, large = queries(make_jam(phase, slug=f"{phase}-small"), 3), queries(make_jam(phase, slug=f"{phase}-large"), 30)
            self.assertEqual(small, large, f"{phase}: {small} queries for 3 games, {large} for 30")
            self.assertLessEqual(large, 8)


class Feedback(TestCase):
    def test_feedback_needs_an_account_and_some_words(self):
        entry = make_entry(make_jam(Jam.VOTING), "ana")
        url = reverse("comment", args=[entry.jam.slug, entry.pk])
        self.assertRedirects(self.client.post(url, {"text": "Nice"}), f"{reverse('login')}?next={url}")
        self.client.force_login(make_user("beto"))
        self.assertContains(self.client.post(url, {"text": "   "}, follow=True), "Write something first")
        self.assertContains(self.client.post(url, {"text": "x" * 1001}, follow=True), "Write something first")
        response = self.client.post(url, {"text": "The <b>ending</b> got me."}, follow=True)
        self.assertContains(response, "The &lt;b&gt;ending&lt;/b&gt; got me.")      # shown as text, never as markup
        self.assertEqual(Comment.objects.count(), 1)


class Accounts(TestCase):
    def test_signing_up_signs_in(self):
        response = self.client.post(reverse("signup"), {"username": "newbie", "password1": "a-long-test-password", "password2": "a-long-test-password"}, follow=True)
        self.assertContains(response, "Sign out newbie")

    def test_a_weak_password_is_refused(self):
        response = self.client.post(reverse("signup"), {"username": "newbie", "password1": "12345678", "password2": "12345678"})
        self.assertContains(response, "This password is too common.")

    def test_signing_out_needs_a_post(self):
        self.client.force_login(make_user("ana"))
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertContains(self.client.post(reverse("logout"), follow=True), "Sign in")

    def test_my_page_counts_what_is_left_to_rate_without_my_own_game(self):
        jam, ana = make_jam(Jam.VOTING), make_user("ana")
        make_entry(jam, ana, "Mine")
        others = [make_entry(jam, name) for name in ("beto", "caro", "dario")]
        rate(others[0], ana, 4, 4)
        self.client.force_login(ana)
        response = self.client.get(reverse("me"))
        self.assertContains(response, "You rated 1 of 3.")
        self.assertContains(response, "Mine")
