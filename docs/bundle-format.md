# Puzzle Bundle Format

`puzzles.db` is the SQLite file of daily puzzles that ships inside the app. It
is produced by `engine/scripts/build_puzzles.py` and read-only at runtime.
Never edit by hand, rebuild instead.

Each shipped bundle is kept in `engine/data/bundles/` as `puzzles_vN.db`, and
the commit that added it is tagged `bundle-vN`. A later bundle is built from
the previous one with `--previous` (see Building), so the exact shipped file
must always be kept.

## Conventions
- The file is SQLite 3. The app opens it read-only.
- Dates are ISO strings (`YYYY-MM-DD`) and are **UTC dates**. A puzzle's date
  is the UTC day it is the puzzle of the day.
- Each puzzle is stored as the layout JSON defined in `docs/layout-schema.md`.
  That schema has its own `version` field, separate from the bundle format.
- All text is UTF-8 and NFC-normalized.

## Three version numbers
| What | Where | Changes when |
|------|-------|--------------|
| Bundle format | `PRAGMA user_version` (currently `1`) | the tables or columns below change |
| Layout schema | `version` inside each layout, and `batches.schema_version` | the layout JSON's shape changes |
| Engine version | `batches.engine_version` (from `engine/pyproject.toml`) | you bump it by hand; provenance only |

The app must refuse a bundle whose `user_version` it does not know, and must
show an "update the app" message for a layout whose `version` it does not
support. Neither should crash.

## Tables

### `puzzles`
| Column | Type | Description |
|--------|------|-------------|
| date | TEXT, primary key | The puzzle's UTC date, `YYYY-MM-DD` |
| layout | TEXT, not null | The layout as compact JSON (no whitespace between tokens, kana unescaped), stored exactly as it was hashed |
| hash | TEXT, not null | SHA-256 of the UTF-8 bytes of `layout`, as 64 lowercase hex characters |
| batch_id | INTEGER, not null | References `batches.id` |

### `batches`
Where a puzzle came from. One bundle can mix several batches, because rows
copied from a previous bundle keep their original batch.

| Column | Type | Description |
|--------|------|-------------|
| id | INTEGER, primary key | Referenced by `puzzles.batch_id` |
| engine_version | TEXT | Engine version that generated the puzzles |
| vocab_hash | TEXT | SHA-256 (hex) of the bytes of the `vocab.json` that was used |
| schema_version | INTEGER | Layout schema version of the puzzles in this batch |
| generated_at | TEXT | ISO 8601 UTC time with offset, to the second, e.g. `2026-12-16T03:04:18+00:00` |

## Guarantees (from the builder)
- The dates form one unbroken run: no date between the first and the last is
  missing.
- Every layout passes `validate_layout`, and `layout.date` equals the row's
  `date`.
- Every `hash` matches the stored `layout` text.
- Every `batches` row is used by at least one puzzle.
- When built with `--previous` and `--replace-from D`, every row before `D` is
  copied from the previous bundle unchanged (same `layout`, `hash` and batch
  details). Rows from `D` on are generated fresh.
- The file is built under a temporary name and moved into place only after it
  has been re-read and verified, so a bundle that exists is a verified bundle.

## Rules for readers (the app)
- Check `PRAGMA user_version` before reading anything else.
- Treat `layout` as text to hash and as JSON to parse. To check or compare a
  hash, hash the stored text as it is. Never re-serialize it first.
- A puzzle's identity is its `hash`, not its date. Store the first 16 hex
  characters of `hash` with each saved progress row. If the bundled puzzle for
  that date later has a different hash (a replaced date), the saved grid no
  longer fits: discard the in-progress cells, and keep any completed status.
- Today's puzzle is the one for the current UTC date. Other dates are archive.
- The available range is `SELECT MIN(date), MAX(date) FROM puzzles`. When the
  current UTC date is past `MAX(date)`, show an "update the app for more
  puzzles" message.

Useful queries:
```sql
SELECT layout, hash FROM puzzles WHERE date = ?;
SELECT MIN(date), MAX(date) FROM puzzles;
```

## Example
A toy row, for illustration only. Real puzzles have 16 to 20 words.

| Column | Value |
|--------|-------|
| date | `2026-10-07` |
| layout | `{"version":1,"date":"2026-10-07","seed":20261007,"width":2,"height":2,"words":[{"id":1,"direction":"across","row":0,"col":0,"length":2,"answer":"みず","clue":"water"},{"id":2,"direction":"down","row":0,"col":0,"length":2,"answer":"みせ","clue":"shop"}]}` |
| hash | `4feca527d9564f8419c5bdcae7700555ad5c78c25fac2c785d6979047b79c548` |

## Building
Run from `engine/`.

First bundle:
```
python -m scripts.build_puzzles --start 2026-12-16 --days 1096 --out data/bundles/puzzles_v1.db
```

A later bundle that keeps every date before `--replace-from` exactly as shipped:
```
python -m scripts.build_puzzles --start 2026-12-16 --days 1096 --previous data/bundles/puzzles_v1.db --replace-from 2027-07-01 --out data/bundles/puzzles_v2.db
```

- Always use the same `--start`, so the archive stays one unbroken run.
- Choose `--replace-from` far enough ahead of the release date that most
  players have updated before it arrives. Players who do not update keep the
  old puzzles for the replaced dates.
- Bump `version` in `engine/pyproject.toml` whenever the engine's output
  changes, so `batches.engine_version` stays meaningful.
- After building, commit the new file and tag the commit `bundle-vN`.

## Changing the format
Bump `BUNDLE_FORMAT` in `build_puzzles.py`, update this document, and get
the app to read the new format. Old app versions cannot read the new format
and keep using the bundle they shipped with.

## License
The bundle is built from the vocabulary data and is licensed under CC BY-SA 4.0
like the rest of `engine/data/`. See `DATA_LICENSE.md`. An app that ships it
must credit the sources on a screen reachable from a menu.
