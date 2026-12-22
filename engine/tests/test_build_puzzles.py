import json
from contextlib import closing
from pathlib import Path

import pytest

from scripts import build_puzzles as bp

KEPT_DATE = "2026-12-16"
NEW_DATE = "2026-12-17"


def _row(date: str, layout: object, batch_version: int) -> bp.Row:
    layout_text = json.dumps(layout, ensure_ascii=False, separators=(",", ":"))
    batch = bp.Batch(
        engine_version="0.1.0",
        vocab_hash="0" * 64,
        schema_version=batch_version,
        generated_at="2026-12-16T00:00:00+00:00",
    )
    return bp.Row(date, layout_text, bp._sha256(layout_text), batch)


def _stub_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bp, "load_vocab", lambda path: [])
    monkeypatch.setattr(bp, "VocabIndex", lambda words: words)
    monkeypatch.setattr(bp, "validate_layout", lambda layout: [])
    monkeypatch.setattr(
        bp,
        "generate",
        lambda index, date, seed: {
            "version": bp.SCHEMA_VERSION,
            "date": date.isoformat(),
            "words": ["WORD"],
        },
    )


def _run_with_previous(tmp_path: Path, previous_rows: list[bp.Row]) -> Path:
    vocab = tmp_path / "vocab.txt"
    vocab.write_text("placeholder", encoding="utf-8")
    prev_db = tmp_path / "previous.db"
    out_db = tmp_path / "out.db"
    bp._write_bundle(prev_db, previous_rows)

    args = bp.build_parser().parse_args(
        [
            "--start",
            KEPT_DATE,
            "--days",
            "2",
            "--vocab",
            str(vocab),
            "--previous",
            str(prev_db),
            "--replace-from",
            NEW_DATE,
            "--out",
            str(out_db),
        ]
    )
    bp.build(args)
    return out_db


def test_kept_row_newer_schema_version_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_engine(monkeypatch)
    future_version = bp.SCHEMA_VERSION + 1
    kept = _row(
        KEPT_DATE,
        {"version": future_version, "date": KEPT_DATE},
        batch_version=future_version,
    )

    with pytest.raises(bp.BuildError, match="unsupported schema version"):
        _run_with_previous(tmp_path, [kept])
    assert not (tmp_path / "out.db").exists()


def test_layout_version_mismatch_raises(tmp_path: Path) -> None:
    db_path = tmp_path / "bundle.db"
    row = _row(
        KEPT_DATE,
        {"version": bp.SCHEMA_VERSION + 1, "date": KEPT_DATE},
        batch_version=bp.SCHEMA_VERSION,
    )
    bp._write_bundle(db_path, [row])

    with pytest.raises(bp.BuildError, match="does not match batch schema_version"):
        bp._verify_bundle(db_path, [KEPT_DATE])


def test_json_array_layout_raises_build_error(tmp_path: Path) -> None:
    db_path = tmp_path / "bundle.db"
    row = _row(KEPT_DATE, [1, 2, 3], batch_version=bp.SCHEMA_VERSION)
    bp._write_bundle(db_path, [row])

    with pytest.raises(bp.BuildError, match="not a JSON object"):
        bp._verify_bundle(db_path, [KEPT_DATE])


def test_kept_old_version_row_survives_schema_bump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_version = bp.SCHEMA_VERSION
    bumped_version = old_version + 1
    _stub_engine(monkeypatch)
    monkeypatch.setattr(bp, "SCHEMA_VERSION", bumped_version)

    kept = _row(
        KEPT_DATE,
        {"version": old_version, "date": KEPT_DATE},
        batch_version=old_version,
    )
    out_db = _run_with_previous(tmp_path, [kept])

    with closing(bp._open_readonly(out_db)) as db:
        rows = db.execute(
            "SELECT p.date, p.layout, p.hash, b.schema_version"
            " FROM puzzles p JOIN batches b ON b.id = p.batch_id"
            " ORDER BY p.date"
        ).fetchall()

    assert len(rows) == 2
    assert rows[0] == (KEPT_DATE, kept.layout_text, kept.digest, old_version)
    new_date, new_layout_text, _, new_schema_version = rows[1]
    assert new_date == NEW_DATE
    assert new_schema_version == bumped_version
    assert json.loads(new_layout_text)["version"] == bumped_version
