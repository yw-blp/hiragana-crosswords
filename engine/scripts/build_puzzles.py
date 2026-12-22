r"""Build puzzles.db, the daily puzzles bundled inside the app.

Run from engine/:

    python -m scripts.build_puzzles --start 2026-12-16 --days 1096 --out puzzles.db

A later batch keeps every date before --replace-from exactly as it was shipped
and generates fresh puzzles from that date on:

    python -m scripts.build_puzzles --start 2026-12-16 --days 1096 \
        --previous old_puzzles.db --replace-from 2027-07-01 --out puzzles.db

Always pass the same --start, so the archive stays one unbroken run of dates.

Rules:
- A puzzle's seed comes from its date (see cli.default_seed). If a date fails,
  it is retried with seed + attempt * RETRY_SEED_STEP. The layout records the
  seed that worked.
- Every layout on the current schema is validated when it is made, and again
  after the file is written.
- Dates kept from --previous are copied byte for byte and checked once after
  writing. Current-schema rows are re-validated; older schema versions get
  hash, JSON, date, and version cross-checks. The script stops if any kept
  date is missing or damaged.
- The output is built in a temporary file and moved into place only after it
  passes verification, so a failed run never leaves a half-written bundle.
"""

import argparse
import datetime
import hashlib
import json
import os
import sqlite3
import statistics
import sys
import tomllib
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from src.cli import DEFAULT_VOCAB, default_seed
from src.generator import GenerationError, generate
from src.index import VocabIndex, load_vocab
from src.layout import SCHEMA_VERSION, validate_layout

ENGINE_DIR = Path(__file__).resolve().parent.parent
BUNDLE_FORMAT_VERSION = 1  # stored in PRAGMA user_version; bump if the tables change
DEFAULT_RETRIES = 10  # extra seeds to try for a date before giving up
RETRY_SEED_STEP = 100_000_000  # keeps retry seeds clear of every date's own seed
PROGRESS_EVERY = 100

SCHEMA_SQL = """
CREATE TABLE batches (
    id INTEGER PRIMARY KEY,
    engine_version TEXT NOT NULL,
    vocab_hash TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    generated_at TEXT NOT NULL
);
CREATE TABLE puzzles (
    date TEXT PRIMARY KEY,
    layout TEXT NOT NULL,
    hash TEXT NOT NULL,
    batch_id INTEGER NOT NULL REFERENCES batches (id)
);
"""


class BuildError(RuntimeError):
    pass


class Batch(NamedTuple):
    """Where a puzzle came from. One bundle can have several batches."""

    engine_version: str
    vocab_hash: str
    schema_version: int
    generated_at: str


class Row(NamedTuple):
    date: str  # ISO date, which will be the puzzle's primary key
    layout_text: str  # compact JSON, stored exactly as it was hashed
    digest: str  # sha256 of `layout`
    batch: Batch


def _sha256(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _dates(start: datetime.date, count: int) -> list[datetime.date]:
    return [start + datetime.timedelta(days=i) for i in range(count)]


def _open_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def _check_format(db: sqlite3.Connection, path: Path) -> None:
    (version,) = db.execute("PRAGMA user_version").fetchone()
    if version != BUNDLE_FORMAT_VERSION:
        raise BuildError(
            f"{path}: bundle format {version}, script writes {BUNDLE_FORMAT_VERSION}"
        )


def _check_row(date: str, layout_text: str, digest: str, schema_version: int) -> dict:
    """Return the parsed layout, or raise if the stored row is damaged."""
    if _sha256(layout_text) != digest:
        raise BuildError(f"{date}: stored hash does not match the layout")
    try:
        layout = json.loads(layout_text)
    except json.JSONDecodeError as error:
        raise BuildError(f"{date}: layout is not valid JSON ({error})") from error
    if not isinstance(layout, dict):
        raise BuildError(f"{date}: layout is not a JSON object")
    if not (1 <= schema_version <= SCHEMA_VERSION):
        raise BuildError(
            f"{date}: unsupported schema version {schema_version!r} "
            f"(engine supports 1..{SCHEMA_VERSION})"
        )
    if layout.get("date") != date:
        raise BuildError(f"{date}: the layout inside is for {layout.get('date')!r}")
    if layout.get("version") != schema_version:
        raise BuildError(
            f"{date}: layout version {layout.get('version')!r} does not match "
            f"batch schema_version {schema_version}"
        )
    if schema_version == SCHEMA_VERSION and (problems := validate_layout(layout)):
        raise BuildError(f"{date}: invalid layout: " + "; ".join(problems))
    return layout


def _load_previous(
    path: Path, start: datetime.date, replace_from: datetime.date
) -> list[Row]:
    """Rows for every date in [start, replace_from), unchanged."""
    if not path.is_file():
        raise BuildError(f"previous bundle not found: {path}")
    try:
        with closing(_open_readonly(path)) as db:
            _check_format(db, path)
            batch_records = db.execute(
                "SELECT p.date, p.layout, p.hash,"
                " b.engine_version, b.vocab_hash, b.schema_version, b.generated_at"
                " FROM puzzles p JOIN batches b ON b.id = p.batch_id"
                " WHERE p.date >= ? AND p.date < ? ORDER BY p.date",
                (start.isoformat(), replace_from.isoformat()),
            ).fetchall()
    except sqlite3.DatabaseError as error:
        raise BuildError(f"{path}: not a usable bundle ({error})") from error

    wanted_dates = {
        date.isoformat() for date in _dates(start, (replace_from - start).days)
    }
    if missing_dates := sorted(wanted_dates - {r[0] for r in batch_records}):
        raise BuildError(
            f"{path} lacks {len(missing_dates)} date(s) that must be kept "
            f"(first: {missing_dates[0]}); check --start and --replace-from"
        )

    return [
        Row(date, layout_text, digest, Batch(*batch_fields))
        for date, layout_text, digest, *batch_fields in batch_records
    ]


def _generate_layout(
    index: VocabIndex, date: datetime.date, retries: int
) -> tuple[dict, int]:
    """Return (layout, attempt) where attempt 0 means the date's own seed worked."""
    last_error: GenerationError | None = None
    for attempt in range(retries + 1):
        seed = default_seed(date) + attempt * RETRY_SEED_STEP
        try:
            return generate(index, date=date, seed=seed), attempt
        except GenerationError as error:
            last_error = error
    raise BuildError(
        f"{date}: no puzzle after {retries + 1} seeds (last error: {last_error})"
    )


def _generate_rows(
    index: VocabIndex, dates: list[datetime.date], batch: Batch, retries: int
) -> tuple[list[Row], list[tuple[str, int]]]:
    rows: list[Row] = []
    retried: list[tuple[str, int]] = []
    total = len(dates)
    for done, date in enumerate(dates, start=1):
        layout, attempt = _generate_layout(index, date, retries)
        layout_text = json.dumps(layout, ensure_ascii=False, separators=(",", ":"))
        rows.append(Row(date.isoformat(), layout_text, _sha256(layout_text), batch))
        if attempt:
            retried.append((date.isoformat(), attempt))
        if done % PROGRESS_EVERY == 0 or done == total:
            print(f"  generated {done}/{total}", flush=True)
    return rows, retried


def _write_bundle(path: Path, rows: list[Row]) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA_SQL)
        db.execute(f"PRAGMA user_version = {BUNDLE_FORMAT_VERSION}")
        batch_ids = {
            batch: batch_id
            for batch_id, batch in enumerate(
                dict.fromkeys(row.batch for row in rows), start=1
            )
        }
        db.executemany(
            "INSERT INTO batches (id, engine_version, vocab_hash,"
            " schema_version, generated_at) VALUES (?, ?, ?, ?, ?)",
            [(batch_id, *batch) for batch, batch_id in batch_ids.items()],
        )
        db.executemany(
            "INSERT INTO puzzles (date, layout, hash, batch_id) VALUES (?, ?, ?, ?)",
            [
                (row.date, row.layout_text, row.digest, batch_ids[row.batch])
                for row in rows
            ],
        )
        db.commit()


def _verify_bundle(path: Path, expected_dates: list[str]) -> list[int]:
    """Re-read the bundle and check every row. Returns current-schema word counts."""
    with closing(_open_readonly(path)) as db:
        _check_format(db, path)
        stored_rows = db.execute(
            "SELECT p.date, p.layout, p.hash, b.schema_version"
            " FROM puzzles p JOIN batches b ON b.id = p.batch_id"
            " ORDER BY p.date"
        ).fetchall()
    if [date for date, _, _, _ in stored_rows] != expected_dates:
        raise BuildError("verification failed: the stored dates are not the plan")
    word_counts: list[int] = []
    for date, layout_text, digest, schema_version in stored_rows:
        layout = _check_row(date, layout_text, digest, schema_version)
        if schema_version == SCHEMA_VERSION:
            word_counts.append(len(layout["words"]))
    return word_counts


def _print_report(
    out: Path,
    total: int,
    previous: int,
    retried: list[tuple[str, int]],
    word_counts: list[int],
) -> None:
    size = out.stat().st_size
    print(f"wrote {total} puzzles to {out}")
    print(f"  file size:            {size / 1_048_576:.2f} MiB")
    print(f"  per puzzle (average): {size / total / 1024:.1f} KiB")
    print(f"  kept from previous: {previous}")
    print(f"  newly generated:      {total - previous}")
    print(
        f"  words per puzzle (v{SCHEMA_VERSION}): min {min(word_counts)}, "
        f"median {statistics.median(word_counts):g}, max {max(word_counts)}"
    )
    if retried:
        print(f"  dates that needed a retry seed ({len(retried)}):")
        for date, attempt in retried:
            print(f"  {date} (attempt {attempt})")


def build(args: argparse.Namespace) -> None:
    dates = _dates(args.start, args.days)
    out: Path = args.out
    if out.exists() and not args.force:
        raise BuildError(f"{out} already exists; pass --force to overwrite it")
    if not out.resolve().parent.is_dir():
        raise BuildError(f"folder does not exist: {out.resolve().parent}")

    index = VocabIndex(load_vocab(args.vocab))
    pyproject = tomllib.loads((ENGINE_DIR / "pyproject.toml").read_text("utf-8"))
    batch = Batch(
        pyproject["project"]["version"],
        _sha256(args.vocab.read_bytes()),
        SCHEMA_VERSION,
        datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    )

    rows: list[Row] = []
    if args.previous is not None:
        rows = _load_previous(args.previous, args.start, args.replace_from)
        print(f"kept {len(rows)} puzzles from {args.previous}")
    previous = len(rows)

    new_dates = dates[previous:]
    print(f"generating {len(new_dates)} puzzles, {new_dates[0]} to {new_dates[-1]}")
    new_rows, retried = _generate_rows(index, new_dates, batch, args.max_retries)
    rows += new_rows

    temp = out.with_name(out.name + ".tmp")
    temp.unlink(missing_ok=True)
    try:
        _write_bundle(temp, rows)
        word_counts = _verify_bundle(temp, [date.isoformat() for date in dates])
        os.replace(temp, out)
    finally:
        temp.unlink(missing_ok=True)
    _print_report(out, len(rows), previous, retried, word_counts)


def _date(text: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {text!r}") from None


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m scripts.build_puzzles")
    parser.add_argument("--start", type=_date, required=True, help="first date")
    parser.add_argument("--days", type=_positive_int, required=True)
    parser.add_argument("--out", type=Path, required=True, help="bundle to write")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCAB)
    parser.add_argument("--previous", type=Path, help="bundle to keep dates from")
    parser.add_argument(
        "--replace-from",
        type=_date,
        help="first date to generate fresh; earlier dates come from --previous",
    )
    parser.add_argument("--max-retries", type=_positive_int, default=DEFAULT_RETRIES)
    parser.add_argument("--force", action="store_true", help="overwrite --out")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    end = args.start + datetime.timedelta(days=args.days - 1)
    if (args.previous is None) != (args.replace_from is None):
        parser.error("--previous and --replace-from must be used together")
    if args.replace_from is not None and not (args.start < args.replace_from <= end):
        parser.error(f"--replace-from must be after {args.start} and by {end}")

    try:
        build(args)
    except (BuildError, GenerationError, OSError, ValueError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
