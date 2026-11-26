# Kalorientracker

**English** · [Deutsch](README.de.md)

A small, self-hosted calorie and workout tracker for your phone, built for a handful of people (friends and family).
Python + SQLite + Starlette. No JS framework, no build step, nothing loaded from third-party servers.

> The user interface is in **German**. Code identifiers and comments are German as well.

<p align="center">
  <img src="docs/bilder/tag.png" width="250" alt="Day view: calorie ring, macros and meals">
  <img src="docs/bilder/eintragen.png" width="250" alt="Adding food in portions or grams">
  <img src="docs/bilder/training.png" width="250" alt="Workout of the day with supersets and progress">
</p>
<p align="center">
  <img src="docs/bilder/uebung.png" width="250" alt="Exercise sheet: sets, last time, personal best">
  <img src="docs/bilder/verlauf.png" width="250" alt="History of the last 14 days">
  <img src="docs/bilder/freunde.png" width="250" alt="Friends: who tracked today, streaks">
</p>

<details>
<summary>Dark mode</summary>
<p align="center">
  <img src="docs/bilder/tag-dark.png" width="250" alt="Day view in dark mode">
  <img src="docs/bilder/training-dark.png" width="250" alt="Workout in dark mode">
  <img src="docs/bilder/uebung-dark.png" width="250" alt="Exercise sheet in dark mode">
</p>
</details>

*Screenshots show made-up demo data.*

## Features

**Food diary**
- Daily goal as a ring, protein / carbs / fat, four meals per day
- Enter amounts in grams or portions („1 slice“, „½ bowl“), with typical portions suggested (a kebab ≈ 400 g)
- Edit or move entries, history with bars and a net average, body weight
- Optional photos per meal (private, EXIF data stripped)

**Shared food database**
- Base data from the German food composition database **BLS 4.0** (≈ 7,000 foods)
- **Barcode scanner** (native `BarcodeDetector`, ZXing fallback for iPhone) and search via **Open Food Facts**
- Whatever one person adds, scans or picks is available to everyone; duplicates are detected

**Workouts**
- Exercises from **wger.de** (≈ 900) plus cardio, sets with weight × reps, RIR, warm-up / drop / failure sets
- Planned sets, supersets, swapping, templates, „same as last time“, rest timer with vibration and sound
- Comparison with last time, personal bests, estimated 1RM, progress chart, weekly volume per muscle,
  plate calculator, suggestion for the next session, CSV export
- Rough calorie estimate for training, added to the daily goal

**Friends**
- See who tracked and trained today, what they ate and their streak (read-only)

**Claude connector (MCP)**
- Each user can create a personal link and add it to Claude as a connector: Claude can then read that user's diary,
  look at meal photos, estimate calories and log food or sets. Only for that one account.

**Works like an app**
- Installable on the home screen, light and dark mode, swipe between days, pages prefetched for speed

## Security and privacy

- Accounts only by invitation (the very first account becomes admin)
- Passwords hashed with scrypt; login lockout after 5 failed attempts for 15 minutes; sessions last 30 days,
  changing the password logs out other devices; one-time reset links valid for 48 hours
- Strict Content Security Policy (no inline scripts or styles), origin check on forms, all user input escaped
- Each user can only change their own data; tests check that „the other one can't see or change it“
- The browser never contacts third-party servers. Only the server talks to Open Food Facts / wger, and it only
  sends a barcode or search text, never anything about the user
- Backups with rotation via `kt backup` (keeps 7 days + one per month for 12 months, photos included);
  schedule it daily with cron or the Windows Task Scheduler

This is a hobby project for a small, trusted group. If you run it on the internet, put it behind HTTPS
(reverse proxy or tunnel) and keep it updated.

## Getting started

Requirements: Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```
uv sync
```

Create a `.env` file in the project folder (it is git-ignored):

```
DB_PATH=data/kalorien.sqlite
BACKUP_DIR=data/backups
KT_PORT=8801
KT_PUBLIC_URL=http://127.0.0.1:8801
```

`KT_PUBLIC_URL` is the address people use to reach the app. If it starts with `https://`, the session cookie is only
sent over HTTPS. The server itself only listens on `127.0.0.1`.

```
uv run kt server
```

Create the first account: `uv run kt einladung` prints an invitation link. Whoever redeems it becomes admin
(first account only). The admin invites everyone else in the app under „Mehr“.

## Commands

| Command | Purpose |
|---|---|
| `kt server` | start the web server |
| `kt einladung` | print an invitation link |
| `kt bls-import <BLS xlsx>` | import foods from [BLS 4.0](https://blsdb.de) (download the file yourself) |
| `kt portionen` | add typical portions to existing foods |
| `kt uebungen-import` | fetch exercises from wger.de (`--nur-cardio` works offline) |
| `kt zuruecksetzen <name>` | password reset link for an account (48 h, single use) |
| `kt backup` | back up the database (`--zusatz <name>` is never deleted automatically) |

Run them with `uv run kt …`.

## Tests

```
uv run pytest -q
uvx ruff check kalorien --select F
```

The tests never touch the internet and run with a fixed clock.

## Code structure

Layers: `web` → `fach` (domain logic) → `kern` (database, config, time). Details (in German):
[`docs/aufbau.md`](docs/aufbau.md).

## Data sources and licenses

- Code: [GNU AGPL-3.0](LICENSE)
- Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut: CC BY 4.0 (not included, you import it)
- Open Food Facts: ODbL
- wger.de: exercises under CC BY-SA 3.0/4.0 or CC0 depending on the entry (stored with each exercise)
- `kalorien/web/fremd/zxing.min.js`: @zxing/library, Apache-2.0 (`zxing-LICENSE.txt`)

Attributions are also shown in the app under „Mehr“.
