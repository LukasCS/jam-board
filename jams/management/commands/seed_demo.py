"""Fills an empty database with four jams, one in each phase, so that every page has something to show.

The same seed gives the same games, people and ratings. Demo people cannot sign in: they have no password.
"""
import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.text import slugify

from jams.models import Comment, Criterion, Entry, Jam, Rating

PEOPLE = ["ana", "beto", "caro", "dario", "elisa", "fede", "gabi", "hugo", "ines", "javi", "karla", "leo", "maite", "nico", "olga", "pablo",
          "quique", "rosa", "santi", "tere", "ulises", "vale", "willy", "ximena", "yago", "zoe"]
CRITERIA = ["Fun", "Theme", "Visuals", "Sound"]
JAMS = [
    # title, theme, days from now of (start, entries close, voting closes), games as (title, pitch, quality 1-5, voters)
    ("Rainy Weekend Jam", "It never stops raining", (-30, -27, -20), [
        ("Umbrella Knight", "Parry the storm with the only shield you have.", 4.5, 21),
        ("Puddle Hopper", "A frog, a street, and forty puddles that are deeper than they look.", 4.1, 18),
        ("Drip", "One drop falls through a whole house. You are the drop.", 5.0, 3),
        ("Gutter Racer", "Paper boats, storm drains, no brakes.", 3.8, 16),
        ("Cloud Shepherd", "Herd the clouds away from the picnic before lunch is ruined.", 3.6, 14),
        ("The Last Dry Sock", "Stealth game. The floor is wet. All of it.", 3.3, 12),
        ("Storm Cellar", "Card game for two about who gets the last candle.", 2.9, 9),
        ("Rain Check", "Run a ticket booth while every show gets cancelled.", 2.4, 8),
        ("Leak!", "Ten buckets, eleven holes in the roof.", 3.0, 0),
    ]),
    ("Tiny Worlds Jam", "Everything fits in your hand", (-6, -3, 4), [
        ("Jar Planet", "Keep a whole climate alive inside a jam jar.", 4.4, 9),
        ("Antlight", "An ant carries a lantern through the dark under the fridge.", 4.0, 7),
        ("Moss Kingdom", "A strategy game played on one wet stone.", 3.7, 6),
        ("Pocket Ocean", "Sail a matchbox across a bathtub in a gale.", 3.5, 4),
        ("Crumb Quest", "Role-playing game on a kitchen table after breakfast.", 3.2, 3),
        ("Snowglobe Siege", "Shake the world to defend it.", 3.9, 1),
        ("Terrarium Tycoon", "Sell real estate to beetles.", 3.0, 0),
    ]),
    ("One Button Jam", "You have one button", (-1, 2, 9), [
        ("Hop", "A platformer where the only verb is in the title.", 0, 0),
        ("Blink Twice", "A dialogue game answered with the space bar.", 0, 0),
        ("Lever", "Pull it or do not pull it. Forty levels.", 0, 0),
    ]),
    ("Night Shift Jam", "The building is closed", (5, 8, 15), []),
]
PRAISE = ["The first minute hooked me.", "Great idea, I wanted three more levels.", "The sound made it for me.", "Hard, but fair. I finished it.",
          "The controls fought me a little, the idea is lovely.", "Best use of the theme I played today.", "I laughed out loud at the ending.",
          "Could not get past the second room, will try again.", "The colours are perfect for it."]


class Command(BaseCommand):
    help = "Fill an empty database with demo jams (one upcoming, one running, one in voting, one finished)."

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=38)

    def handle(self, *args, seed, verbosity=1, **options):
        if Jam.objects.exists():
            raise CommandError("There are jams already. The demo data goes only into an empty database.")
        dice, now = random.Random(seed), timezone.now().replace(minute=0, second=0, microsecond=0)
        User = get_user_model()
        people = []
        for name in PEOPLE:
            person = User(username=name)
            person.set_unusable_password()
            people.append(person)
        people = User.objects.bulk_create(people)
        for title, theme, (start, close, end), games in JAMS:
            jam = Jam.objects.create(title=title, slug=slugify(title), theme=theme, starts_at=now + timedelta(days=start),
                                     submissions_close_at=now + timedelta(days=close), voting_closes_at=now + timedelta(days=end),
                                     # The description never names the theme: it is public before the jam starts.
                                     description="Make a game on the theme in three days. Alone or as a team, any engine, any size. "
                                                 "Then everybody plays and rates the others for a week.")
            criteria = [Criterion.objects.create(jam=jam, name=name, position=position) for position, name in enumerate(CRITERIA)]
            authors = dice.sample(people, len(games))
            ratings = []
            for author, (game, pitch, quality, voters) in zip(authors, games):
                entry = Entry.objects.create(jam=jam, author=author, title=game, pitch=pitch, play_url=f"https://example.org/games/{slugify(game)}",
                                             description=f"{pitch}\n\nMade for {title} in three days. Arrow keys or WASD to move, space for everything else.")
                if dice.random() < 0.4:
                    entry.teammates.add(dice.choice([person for person in people if person not in authors]))
                mates = {author.pk, *entry.teammates.values_list("pk", flat=True)}
                lean = {criterion.pk: dice.uniform(-0.5, 0.5) for criterion in criteria}        # a game is better at some things than others
                judges = dice.sample([person for person in people if person.pk not in mates], voters)
                for judge in judges:
                    for criterion in criteria:
                        score = round(dice.gauss(quality + lean[criterion.pk], 0.7))
                        ratings.append(Rating(entry=entry, voter=judge, criterion=criterion, score=max(1, min(5, score))))
                for judge in judges[:dice.randint(0, min(3, len(judges)))]:
                    Comment.objects.create(entry=entry, author=judge, text=dice.choice(PRAISE))
            Rating.objects.bulk_create(ratings)
        if verbosity:
            self.stdout.write(f"{Jam.objects.count()} jams, {Entry.objects.count()} games, {Rating.objects.count()} scores, {len(people)} people.")
