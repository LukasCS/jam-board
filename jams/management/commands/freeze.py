"""Writes every public page of the site into a folder of plain files: a read-only snapshot that any static
host can serve (the live demo on GitHub Pages is made this way).

The pages are rendered by the real views and templates through Django's test client, with FROZEN switched on,
so they leave out what needs a server (signing in, forms). Every link inside the snapshot is checked: a link
to a page that was not written stops the command.
"""
import re
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import Client, override_settings
from django.urls import reverse, set_script_prefix

import jams
from jams.models import Entry, Jam


def dead_links(pages: dict[str, str], prefix: str = "") -> list[tuple[str, str]]:
    """(page, link) for every link inside the site that leads to a page the snapshot does not hold."""
    return [(address, link) for address, html in pages.items() for link in re.findall(r'href="(/[^"#?]*)', html)
            if link not in pages and not link.startswith(f"{prefix}/static/")]


class Command(BaseCommand):
    help = "Write a read-only snapshot of all public pages into a folder."

    def add_arguments(self, parser):
        parser.add_argument("--out", type=Path, default=settings.BASE_DIR / "site")
        parser.add_argument("--prefix", default="", help='the path the snapshot is served under, for example "/jam-board"')

    def handle(self, *args, out, prefix, verbosity=1, **options):
        prefix = "/" + prefix.strip("/") if prefix.strip("/") else ""
        paths = [reverse("home")] + [jam.get_absolute_url() for jam in Jam.objects.all()]
        paths += [entry.get_absolute_url() for entry in Entry.objects.select_related("jam") if entry.jam.phase() != Jam.UPCOMING]
        shutil.rmtree(out, ignore_errors=True)
        written = {}
        with override_settings(FROZEN=True, FORCE_SCRIPT_NAME=prefix or None, STATIC_URL=f"{prefix}/static/", ALLOWED_HOSTS=["testserver"]):
            set_script_prefix(f"{prefix}/")
            try:
                client = Client()
                for path in paths:
                    response = client.get(path)
                    if response.status_code != 200:
                        raise CommandError(f"{path} answered {response.status_code}")
                    written[f"{prefix}{path}"] = response.content.decode()
                missing = client.get("/no-such-page/")
            finally:
                set_script_prefix("/")
        for address, link in dead_links(written, prefix):
            raise CommandError(f"{address} links to {link}, which is not in the snapshot")
        for address, html in written.items():
            target = out / address[len(prefix):].strip("/") / "index.html"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(html, encoding="utf-8")
        (out / "404.html").write_text(missing.content.decode(), encoding="utf-8")
        (out / ".nojekyll").write_text("", encoding="utf-8")
        shutil.copytree(Path(jams.__file__).parent / "static", out / "static")
        if verbosity:
            self.stdout.write(f"{len(written)} pages written to {out}")
