# Jam Board

A Django site that runs game jams: people hand in a game on a secret theme, rate each other's games, and get
a ranking that is fair to games with few ratings.

**Read-only snapshot of the demo data: https://lukascs.github.io/jam-board/** (written by `manage.py freeze`
from the real views; signing in and forms need the real site, see "Run it").

![The results of a finished jam](docs/results.png)

| Rating a game | A jam in its voting week |
|---|---|
| ![rate](docs/rate.png) | ![voting](docs/voting.png) |

The pictures were taken by the test suite: it starts the site, opens Chrome, signs up, hands in a game, rates
another one and reads the results.

## What it does

- **A jam has four phases**, told from its three dates: coming up (the theme is a secret), running (hand in
  and change your game), voting (rate from 1 to 5 on the jam's own criteria, leave feedback), finished (the
  ranking). What a visitor may do is decided in one file, `jams/rules.py`.
- **A fair ranking** (`jams/scoring.py`). A plain average lets a game that three friends gave 5 beat a game
  that thirty strangers gave 4.6. Each average is pulled towards the jam's average, strongly with few ratings
  and hardly with many: `(weight * jam average + sum of scores) / (weight + ratings)`, where the weight is the
  median number of ratings a game got. In the demo data "Drip" has only three ratings, nearly all of them fives, and comes
  second with 3.94; its page shows both numbers, for example "5.00 from 3 · counted as 3.95".
- **A rating queue.** In the voting week each person sees first what they can still rate, and inside that the
  games with the fewest voters, in an order that differs from person to person. No game is left without
  ratings because it was at the bottom of everybody's list.
- **Nobody rates their own game**, teammates included; scores stay hidden until voting closes; rating twice
  changes the scores and never adds a vote.
- **Covers without uploads.** Each game gets a small pixel creature drawn from its own id and title
  (`jams/templatetags/jam.py`): nothing to upload, store or moderate.
- **Organisers work in Django's admin**: jams with their criteria, entries with the number of voters, and
  the actions "disqualify" and "let back in" (a disqualified game leaves lists and ranking; its scores are kept).
- **The look** is [Pixel UI](https://github.com/LukasCS/pixel-ui), a Tailwind CSS plugin from the same series
  of projects.

## Decisions

- **The rules that must never break are database constraints**, not only form checks: the dates of a jam are
  in order, one entry per person and jam, one score per voter, entry and criterion, a score is 1 to 5. Tests
  try to break each of them with plain `create()` calls, past every form.
- **Pages cost the same number of queries for 3 games and for 30.** The ranking takes three queries whatever
  the size. Tests count them.
- **`manage.py freeze`** renders every public page through Django's test client with a `FROZEN` switch, under
  the address prefix it will be served at, checks every internal link, and writes plain files. That is how a
  Django site gets a live demo on a static host.
- **Settings come from the environment.** Without `JAM_SECRET_KEY` the site starts only in debug mode or in
  the tests. The Docker image runs as an ordinary user and keeps its database in a volume.
- **Demo people cannot sign in**: they are created without a password.
- **What organisers and players type is shown as text**, never as markup.

## Run it

```
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt          (Linux and macOS: .venv/bin/pip)
set JAM_DEBUG=1                                         (Linux and macOS: export JAM_DEBUG=1)
python manage.py migrate
python manage.py seed_demo                              four jams, one in each phase
python manage.py createsuperuser                        the organiser, for /admin/
python manage.py runserver
```

With Docker: put `JAM_SECRET_KEY=<a long random text>` into a file named `.env`, then `docker compose up --build`
and open http://127.0.0.1:8038. Demo data: `docker compose exec web python manage.py seed_demo`.

The stylesheet `jams/static/jams/jam.css` is built from `web/jam.css` and the templates: `npm install`, `npm run css`.

## How it was checked

- `python manage.py test`: 51 tests in about 4 seconds.
  - Models: phases at their exact boundaries, and each database constraint refused with a plain `create()`.
  - Ranking: the formula, friends against strangers, shared places (1, 2, 2, 4), unrated and disqualified
    games, the best game per criterion, three queries.
  - Views: every action in every phase (hand in, change, rate, change a rating, feedback), own game and
    teammates, visitors, POST-only actions, hidden scores, hidden theme, query counts.
  - Admin, the demo data (same seed, same scores) and the snapshot (every page, links that fit the prefix,
    nothing in it that needs a server).
  - One test in a real browser against Django's live server: the journey in the pictures above, and three
    pages at phone width.
- The Docker image was built and started; home, a jam, the stylesheet, sign-in and the admin answered 200 and a
  missing page 404; the process ran as the user `jam`.
- [A11y Sheriff](https://github.com/LukasCS/a11y-sheriff) went through all 24 pages of the snapshot: 0
  offenders. Its first ride found two: the home page had no `<h1>`, and the skip link was one pixel wide.

Built with Django 6.1 and Python 3.13.

## License

MIT. The pages use the font Press Start 2P by CodeMan38 under the SIL Open Font License (jams/static/jams/fonts/OFL.txt).
