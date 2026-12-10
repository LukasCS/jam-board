import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from jams import scoring
from jams.management.commands.freeze import dead_links
from jams.models import Entry, Jam, Rating

from .base import make_entry, make_jam, rate


class Admin(TestCase):
    def setUp(self):
        self.boss = get_user_model().objects.create_superuser("boss", password="a-long-test-password")
        self.client.force_login(self.boss)

    def test_disqualifying_takes_a_game_out_of_the_ranking_and_keeps_its_scores(self):
        jam = make_jam(Jam.FINISHED)
        good, cheat = make_entry(jam, "ana", "Good"), make_entry(jam, "beto", "Cheat")
        rate(good, "v1", 3, 3)
        rate(cheat, "v1", 5, 5)
        response = self.client.post(reverse("admin:jams_entry_changelist"), {"action": "disqualify", "_selected_action": [cheat.pk]}, follow=True)
        self.assertContains(response, "1 entries disqualified.")
        cheat.refresh_from_db()
        self.assertEqual((cheat.disqualified, cheat.disqualified_reason), (True, "Disqualified by boss."))
        self.assertEqual([row.entry.title for row in scoring.results(jam)], ["Good"])
        self.assertEqual(Rating.objects.filter(entry=cheat).count(), 2)
        self.client.post(reverse("admin:jams_entry_changelist"), {"action": "reinstate", "_selected_action": [cheat.pk]})
        self.assertEqual([row.entry.title for row in scoring.results(jam)], ["Cheat", "Good"])

    def test_the_lists_open_and_show_phase_and_voters(self):
        entry = make_entry(make_jam(Jam.VOTING), "ana")
        rate(entry, "v1", 4, 4)
        rate(entry, "v2", 4, 4)
        self.assertContains(self.client.get(reverse("admin:jams_jam_changelist")), '<td class="field-phase_now">voting</td>', html=True)
        self.assertContains(self.client.get(reverse("admin:jams_entry_changelist")), '<td class="field-voters">2</td>', html=True)
        for name in ("rating", "comment"):
            self.assertEqual(self.client.get(reverse(f"admin:jams_{name}_changelist")).status_code, 200)

    def test_the_admin_is_closed_to_ordinary_accounts(self):
        self.client.logout()
        self.client.force_login(get_user_model().objects.create_user("ana", password="a-long-test-password"))
        self.assertEqual(self.client.get(reverse("admin:jams_entry_changelist")).status_code, 302)


class DemoDataAndSnapshot(TestCase):
    def test_the_demo_data_has_a_jam_in_every_phase_and_people_who_cannot_sign_in(self):
        call_command("seed_demo", verbosity=0)
        self.assertEqual(sorted(jam.phase() for jam in Jam.objects.all()), sorted(Jam.PHASES))
        self.assertFalse(any(person.has_usable_password() for person in get_user_model().objects.all()))
        self.assertFalse(Entry.objects.filter(jam__in=Jam.objects.in_phase(Jam.UPCOMING)).exists())
        self.assertFalse(Rating.objects.filter(entry__jam__in=Jam.objects.in_phase(Jam.RUNNING)).exists())
        self.assertFalse(any(rating.entry.made_by(rating.voter) for rating in Rating.objects.select_related("entry", "voter")), "somebody rated their own game")
        # The game with fives from only three people is not the winner: the reason the ranking is adjusted at all.
        rows = scoring.results(Jam.objects.get(slug="rainy-weekend-jam"))
        drip = next(row for row in rows if row.entry.title == "Drip")
        self.assertEqual((rows[0].entry.title, drip.voters), ("Umbrella Knight", 3))
        self.assertGreater(drip.rank, 1)
        with self.assertRaisesMessage(CommandError, "only into an empty database"):
            call_command("seed_demo", verbosity=0)

    def test_the_same_seed_gives_the_same_scores(self):
        call_command("seed_demo", verbosity=0)
        first = list(Rating.objects.order_by("id").values_list("entry__title", "voter__username", "criterion__name", "score"))
        Jam.objects.all().delete()
        get_user_model().objects.all().delete()
        call_command("seed_demo", verbosity=0)
        self.assertEqual(first, list(Rating.objects.order_by("id").values_list("entry__title", "voter__username", "criterion__name", "score")))

    def test_the_snapshot_holds_every_public_page_with_links_that_fit_its_address_and_nothing_that_needs_a_server(self):
        call_command("seed_demo", verbosity=0)
        with tempfile.TemporaryDirectory() as folder:
            call_command("freeze", out=Path(folder), prefix="jam-board", verbosity=0)
            out = Path(folder)
            pages = sorted(out.rglob("index.html"))
            self.assertEqual(len(pages), 1 + 4 + Entry.objects.count())
            home = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="/jam-board/jams/rainy-weekend-jam/"', home)
            self.assertIn('href="/jam-board/static/jams/jam.css"', home)
            self.assertIn("read-only snapshot", home)
            self.assertTrue((out / "static" / "jams" / "jam.css").exists())
            self.assertIn("There is nothing at this address.", (out / "404.html").read_text(encoding="utf-8"))
            secret = Jam.objects.in_phase(Jam.UPCOMING).get().theme
            for page in pages:
                html = page.read_text(encoding="utf-8")
                self.assertNotIn(secret, html, f"{page} tells the theme of the jam that has not started")
                for needs_a_server in ("<form", "csrfmiddlewaretoken", "/accounts/login", "/signup/", "/submit/"):
                    self.assertNotIn(needs_a_server, html, f"{page}: {needs_a_server}")
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.assertContains(self.client.get(reverse("home")), "Sign in")       # the real site is not frozen afterwards

    def test_a_link_to_a_page_the_snapshot_does_not_hold_is_found(self):
        pages = {"/site/": '<a href="/site/a/">a</a> <a href="/site/static/x.css">css</a> <a href="https://example.org/">out</a> <a href="#top">top</a>',
                 "/site/a/": '<a href="/site/">home</a> <a href="/site/b/?page=2">b</a> <a href="/accounts/login/">in</a>'}
        self.assertEqual(dead_links(pages, "/site"), [("/site/a/", "/site/b/"), ("/site/a/", "/accounts/login/")])

    def test_what_an_organiser_types_is_shown_as_text_in_the_snapshot_too(self):
        jam = make_jam(Jam.RUNNING)
        Jam.objects.filter(pk=jam.pk).update(description='See <a href="/rules/">the rules</a>.')
        with tempfile.TemporaryDirectory() as folder:
            call_command("freeze", out=Path(folder), verbosity=0)
            self.assertIn("&lt;a href=", (Path(folder) / "jams" / jam.slug / "index.html").read_text(encoding="utf-8"))
