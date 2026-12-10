"""The real site in a real browser: Django's live test server, the demo data, and Chrome driven by Playwright.

One visitor signs up, hands in a game, rates another, leaves feedback and reads the results. Pictures of the
pages go to docs/. Skipped when Playwright is not installed (pip install -r requirements-dev.txt).
"""
import os
import unittest
from pathlib import Path

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.management import call_command

from jams.models import Entry, Rating

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None

DOCS = Path(__file__).resolve().parent.parent.parent / "docs"
PASSWORD = "only-for-the-browser-test"       # an account that exists for the seconds this test runs


@unittest.skipUnless(sync_playwright, "Playwright is not installed")
class AVisitorGoesThroughAJam(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"       # Playwright's own event loop is no reason to refuse database calls here
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch(channel="chrome")
        except Exception:
            cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()
        os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)

    def test_sign_up_hand_in_rate_comment_and_read_the_results(self):
        call_command("seed_demo", verbosity=0)
        DOCS.mkdir(exist_ok=True)
        page = self.browser.new_page(viewport={"width": 1200, "height": 900})
        problems = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("console", lambda message: problems.append(message.text) if message.type == "error" else None)
        page.on("response", lambda response: problems.append(f"{response.status} {response.url}") if response.status >= 400 else None)

        page.goto(self.live_server_url)
        page.evaluate("document.fonts.ready")
        expect(page.locator("h2")).to_have_text(["Running now", "Voting now", "Coming up", "Finished"])
        self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.pxl-card')).boxShadow").count("0px 0px"), 7, "the cards are not drawn by Pixel UI")
        page.screenshot(path=str(DOCS / "home.png"))

        # Join.
        page.click("text=Join")
        page.fill("#id_username", "newbie")
        page.fill("#id_password1", PASSWORD)
        page.fill("#id_password2", PASSWORD)
        page.click("text=Create my account")
        expect(page.locator("text=Sign out newbie")).to_be_visible()

        # Hand in a game to the running jam, then change it.
        page.click("text=One Button Jam")
        expect(page.locator("strong", has_text="You have one button")).to_be_visible()
        page.click("text=Hand in a game")
        page.fill("#id_title", "Doorbell")
        page.fill("#id_pitch", "Ring it at the right moment. Only that.")
        page.fill("#id_play_url", "not a link")
        page.click("text=Hand it in")
        expect(page.locator("#id_play_url ~ p[role=alert]")).to_have_text("Enter a valid URL.")
        page.fill("#id_play_url", "https://example.org/doorbell")
        page.fill("#id_teammate_names", "zoe")
        page.click("text=Hand it in")
        expect(page.locator("h1")).to_have_text("Doorbell")
        expect(page.locator("main")).to_contain_text("by newbie with zoe")
        expect(page.locator("svg[aria-label='Cover of Doorbell']")).to_be_visible()
        page.get_by_role("link", name="Change", exact=True).click()       # "text=Change" would also match the message above it
        page.fill("#id_title", "Doorbell Deluxe")
        page.click("text=Save changes")
        expect(page.locator("h1")).to_have_text("Doorbell Deluxe")
        self.assertEqual(Entry.objects.filter(author__username="newbie").count(), 1)

        # Rate the game the voting jam puts first: the one nobody has rated yet.
        page.goto(self.live_server_url)
        page.click("text=Tiny Worlds Jam")
        expect(page.locator("article h3").first).to_have_text("Terrarium Tycoon")
        page.screenshot(path=str(DOCS / "voting.png"))
        page.click("article h3 >> text=Terrarium Tycoon")
        for row, score in zip(page.locator("fieldset").all(), (4, 5, 3, 2)):
            row.get_by_label(str(score), exact=True).check()
        page.screenshot(path=str(DOCS / "rate.png"))
        page.click("text=Save my rating")
        expect(page.locator("text=Rating saved.")).to_be_visible()
        expect(page.locator("button", has_text="Change my rating")).to_be_visible()
        self.assertEqual(sorted(Rating.objects.filter(voter__username="newbie").values_list("criterion__name", "score")),
                         [("Fun", 4), ("Sound", 2), ("Theme", 5), ("Visuals", 3)])
        self.assertNotIn("Place", page.locator("main").inner_text())            # no scores before voting closes

        page.fill("#id_text", "Sold a flat to a ladybird. Ten out of ten.")
        page.click("text=Post feedback")
        expect(page.locator(".pxl-bubble").last).to_contain_text("Sold a flat to a ladybird.")
        page.click("main >> text=Tiny Worlds Jam")
        expect(page.locator("article", has_text="Terrarium Tycoon").locator(".pxl-badge")).to_have_text("Rated")
        expect(page.locator("article h3").first).not_to_have_text("Terrarium Tycoon")      # it has a voter now: another game is first

        # My page.
        page.click("text=My games")
        expect(page.locator("main")).to_contain_text("You rated 1 of 7.")
        expect(page.locator("main")).to_contain_text("Doorbell Deluxe")

        # The finished jam: the ranking, and why "Drip", with fives from only three people, did not win.
        page.goto(self.live_server_url)
        page.click("text=Rainy Weekend Jam")
        first = page.locator("tbody tr").first
        expect(first).to_contain_text("Umbrella Knight")
        expect(first.locator(".pxl-level")).to_have_text("1")
        expect(page.locator("tbody tr").last).to_contain_text("not rated")
        page.screenshot(path=str(DOCS / "results.png"), full_page=True)
        page.click("tbody >> text=Drip")
        expect(page.locator("#scores")).to_contain_text("Place")
        expect(page.locator("main")).to_contain_text("from 3 · counted as")
        page.screenshot(path=str(DOCS / "entry.png"))

        # A phone.
        phone = self.browser.new_page(viewport={"width": 390, "height": 800})
        for path in ("/", "/jams/rainy-weekend-jam/", "/jams/tiny-worlds-jam/"):
            phone.goto(self.live_server_url + path)
            widths = phone.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            self.assertLessEqual(widths[0], widths[1], f"{path} is wider than a phone")
        phone.close()

        # Leave.
        page.click("text=Sign out newbie")
        expect(page.locator("header >> text=Sign in")).to_be_visible()
        self.assertEqual(problems, [])
        page.close()
