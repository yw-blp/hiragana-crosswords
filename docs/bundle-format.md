# Puzzle Bundle

`puzzles_vN.db` is the SQLite file of daily puzzles that ships inside the app.
`engine/scripts/build_puzzles.py` builds it and the app only reads it. Don't
edit it by hand; rebuild it.

Keep every shipped bundle in `engine/data/bundles/` and tag its commit
`bundle-vN`. A new bundle is built from the previous one, so the shipped file
has to stay around.

## Basics
- SQLite 3, UTF-8 text.
- Dates are UTC (`YYYY-MM-DD`). A puzzle's date is the UTC day it is the puzzle
  of the day.
- Each puzzle is a layout JSON, described in `docs/layout-schema.md`.

## Version numbers
| Name | Where | Changes when |
|------|-------|--------------|
| Bundle format | `PRAGMA user_version` (currently `1`) | the tables below change (rare) |
| Bundle release | the `N` in `puzzles_vN.db` | you ship a new bundle |
| Layout schema | `version` inside each layout | the layout JSON changes shape |
| Engine version | `batches.engine_version` | you bump it by hand (informational) |

Format and release are independent: new puzzles raise the release, and the
format stays at `1` until the tables change.

An app must refuse a bundle with a format it doesn't know, and show an "update
the app" message for a layout version it doesn't support, rather than crash.

## Tables

### `puzzles`
| Column | Description |
|--------|-------------|
| `date` | Primary key, the puzzle's UTC date |
| `layout` | The layout as compact JSON text |
| `hash` | SHA-256 (hex) of the `layout` text. The builder uses it to check the file; the app can ignore it |
| `batch_id` | Which batch generated it (see below) |

### `batches`
Where a puzzle came from. Puzzles copied from an older bundle keep their
original batch, so one bundle can contain several.

| Column | Description |
|--------|-------------|
| `id` | Primary key |
| `engine_version` | Engine version that generated the puzzles |
| `vocab_hash` | SHA-256 (hex) of the `vocab.json` that was used |
| `schema_version` | Layout schema version of the puzzles |
| `generated_at` | ISO 8601 UTC time, e.g. `2026-12-16T03:04:18+00:00` |

## What the builder guarantees
- The dates are one unbroken run, with no gaps.
- Every layout is valid and matches its row's date.
- Every `hash` matches its `layout`.
- A bundle only appears once it has been written and re-checked, so any
  `puzzles_vN.db` you find is a verified one.

## What the app should do
- Check `PRAGMA user_version` before anything else.
- Today's puzzle is the one for the current UTC date; earlier dates are the
  archive.
- The available range is `SELECT MIN(date), MAX(date) FROM puzzles`. If today is
  past `MAX(date)`, show an "update the app for more puzzles" message.
- Save progress by date, in a separate database, never in the bundle.

A later bundle can replace the puzzles for future dates, so a saved in-progress
grid may no longer fit. When restoring, use only the saved cells that exist in
the current layout, and let the player reset the puzzle. Completed puzzles stay
completed.

## In the app
`npm run sync-bundle -- N` (run in `app/`) copies `puzzles_vN.db` to
`app/assets/puzzle_bundle.db` and writes `app/src/db/bundle-version.ts`. Commit
both.

On first run the app copies the asset to the device as `puzzle_bundle_vN.db`.
The name changes with every release, so an updated app copies the new file. A
newer bundle always contains the older dates unchanged, so nothing is lost.
Progress lives in `progress.db`, which a bundle update never touches.

## Building
Run from `engine/`.

First bundle:
```
python -m scripts.build_puzzles --start 2026-12-16 --days 1096 --out data/bundles/puzzles_v1.db
```

A later bundle that keeps every date before `--replace-from` exactly as shipped
and generates new puzzles from that date on:
```
python -m scripts.build_puzzles --start 2026-12-16 --days 1096 --previous data/bundles/puzzles_v1.db --replace-from 2027-07-01 --out data/bundles/puzzles_v2.db
```

- Always use the same `--start`, so the dates stay one unbroken run.
- Pick `--replace-from` well ahead of the release, so most players have updated
  before it arrives. Players who don't update keep the old puzzles for the
  replaced dates.
- Bump `version` in `engine/pyproject.toml` when the engine's output changes.
- Afterwards, run `npm run sync-bundle -- N` in `app/`, commit the bundle and the
  synced app files, and tag the commit `bundle-vN`.

## Changing the format
Bump `BUNDLE_FORMAT_VERSION` in `build_puzzles.py` and
`SUPPORTED_BUNDLE_FORMAT` in `app/src/db/bundle.ts`, and update this document.
Older apps can't read the new format and keep the bundle they shipped with.

## License
The bundle is built from the vocabulary data and is CC BY-SA 4.0, like the rest
of `engine/data/`. See `DATA_LICENSE.md`. An app that ships it must credit the
sources on a screen reachable from a menu.