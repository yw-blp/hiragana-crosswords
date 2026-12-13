"""Build engine/data/vocab.json from the raw JLPT CSVs.

Run from engine/:  python -m scripts.clean_vocab

Selection rules (one entry per kana, because the schema forbids repeated answers):
- rows are read in level order (n5, n4, n3), then in file order
- a row is skipped if its kana can't be an answer, is excluded, or has no clue
- the first remaining row for a kana wins; later rows with that kana are dropped
- overrides.json replaces the clue of the winning row
"""

import csv
import json
from collections import Counter
from pathlib import Path

from scripts.clean_clue import definition_to_clue
from src.index import LEVELS, Entry, load_vocab
from src.kana import invalid_reason, normalize

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RAW_DIR = DATA_DIR / "raw"
OVERRIDES_PATH = DATA_DIR / "overrides.json"
VOCAB_PATH = DATA_DIR / "vocab.json"


def load_overrides(path: Path) -> tuple[dict[str, str], frozenset[str]]:
    """Read and strictly validate overrides.json: (clues by answer, excluded)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}: invalid JSON ({error})") from error

    if not (isinstance(data, dict) and set(data) == {"clues", "exclude"}):
        raise ValueError(f"{path}: expected an object with the keys: clues, exclude")

    clues, exclude = data["clues"], data["exclude"]
    if not (isinstance(clues, dict) and isinstance(exclude, list)):
        raise ValueError(f"{path}: clues must be an object, exclude an array")
    if not all(isinstance(clue, str) for clue in clues.values()):
        raise ValueError(f"{path}: every clue must be a string")
    if not all(isinstance(answer, str) for answer in exclude):
        raise ValueError(f"{path}: every excluded answer must be a string")

    clues = {normalize(answer): normalize(clue) for answer, clue in clues.items()}
    exclude = [normalize(answer) for answer in exclude]
    for answer, clue in clues.items():
        if not clue:
            raise ValueError(f"{path}: clue for {answer!r} must not be empty")
        if clue != clue.strip():
            raise ValueError(f"{path}: bad clue for {answer!r}")
    for answer in (*clues, *exclude):
        if invalid_reason(answer):
            raise ValueError(f"{path}: {answer!r} can never be an answer")
    if both := set(clues) & set(exclude):
        raise ValueError(f"{path}: overridden, then excluded anyways: {sorted(both)}")
    return clues, frozenset(exclude)


def select_entries(
    clues: dict[str, str], exclude: frozenset[str]
) -> tuple[list[Entry], Counter[str]]:
    selected: dict[str, Entry] = {}
    skipped: Counter[str] = Counter()
    seen_kana: set[str] = set()  # every kana that passed invalid_reason

    for level in LEVELS:
        with (RAW_DIR / f"{level}.csv").open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                answer = normalize(row["kana"])
                if reason := invalid_reason(answer):
                    skipped[reason] += 1
                    continue
                seen_kana.add(answer)
                if answer in exclude:
                    skipped["excluded"] += 1
                    continue
                if answer in selected:
                    skipped["duplicate"] += 1
                    continue
                clue = clues.get(answer) or definition_to_clue(row["waller_definition"])
                if clue is None:
                    skipped["no_clue"] += 1
                    continue
                selected[answer] = Entry(answer, clue, level)

    if unknown_kana := (set(clues) | exclude) - seen_kana:
        raise ValueError(f"kana to override not in the data: {sorted(unknown_kana)}")

    entries = sorted(
        selected.values(), key=lambda entry: (LEVELS.index(entry.level), entry.answer)
    )
    return entries, skipped


def write_vocab(entries: list[Entry]) -> None:
    payload = [
        {"answer": entry.answer, "clue": entry.clue, "level": entry.level}
        for entry in entries
    ]
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    VOCAB_PATH.write_text(text, encoding="utf-8", newline="\n")


def print_report(entries: list[Entry], skipped: Counter[str]) -> None:
    per_level = Counter(entry.level for entry in entries)
    print(f"wrote {len(entries)} entries to {VOCAB_PATH}")
    for level in LEVELS:
        print(f"  {level}: {per_level[level]}")
    print("skipped rows:")
    for reason, count in skipped.most_common():
        print(f"  {reason}: {count}")
    review = [entry for entry in entries if "." in entry.clue or "(" in entry.clue]
    print(f"clues containing '.' or '(' ({len(review)}):")
    for entry in review:
        print(f"  {entry.answer}: {entry.clue}")


def main() -> None:
    clues, exclude = load_overrides(OVERRIDES_PATH)
    entries, skipped = select_entries(clues, exclude)
    write_vocab(entries)
    load_vocab(VOCAB_PATH)  # the loader is the final check on the cleaner
    print_report(entries, skipped)


if __name__ == "__main__":
    main()
