"""The layout JSON: schema constants, an independent validator, a writer.

`validate_layout` checks every guarantee in docs/layout-schema.md straight from
the JSON, without using grid.py functions, so it also catches bugs in the grid. 
The generator runs it on everything it produces.
"""

import datetime
import json
import unicodedata
from collections import Counter, defaultdict, deque

from src.grid import ACROSS, DELTA, DOWN, Cell
from src.kana import invalid_reason

SCHEMA_VERSION = 1

TOP_LEVEL_KEYS = ("version", "date", "seed", "width", "height", "words")
WORD_KEYS = ("id", "direction", "row", "col", "length", "answer", "clue")
DIMENSIONS = ("width", "height")
DIRECTIONS = (ACROSS, DOWN)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_positive_int(value: object) -> bool:
    return _is_int(value) and value >= 1


def _is_valid_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _key_problems(label: str, obj: dict, expected_keys: tuple[str, ...]) -> list[str]:
    problems = [
        f"{label}: missing field {key!r}" for key in expected_keys if key not in obj
    ]
    problems += [
        f"{label}: unexpected field {key!r}" for key in obj if key not in expected_keys
    ]
    return problems


def _header_problems(layout: dict) -> list[str]:
    """Assumes all top-level fields exist (checked by _key_problems in validate_layout)"""
    problems = []
    layout_version = layout["version"]
    if not (_is_int(layout_version) and layout_version == SCHEMA_VERSION):
        problems.append(f"version must be the integer {SCHEMA_VERSION}")
    if not _is_valid_date(layout["date"]):
        problems.append("date must be an ISO date (YYYY-MM-DD)")
    if not _is_int(layout["seed"]):
        problems.append("seed must be an integer")
    for dimension in DIMENSIONS:
        if not _is_positive_int(layout[dimension]):
            problems.append(f"{dimension} must be a positive integer")
    return problems


def _word_problems(i: int, word: object) -> list[str]:
    label = f"words[{i}]"
    if not isinstance(word, dict):
        return [f"{label}: must be an object"]

    if key_problems := _key_problems(label, word, WORD_KEYS):
        return key_problems

    problems = []
    if not _is_positive_int(word["id"]):
        problems.append(f"{label}: id must be a positive integer")
    if word["direction"] not in DIRECTIONS:
        problems.append(f"{label}: direction must be 'across' or 'down'")
    for key in ("row", "col", "length"):
        if not _is_int(word[key]):
            problems.append(f"{label}: {key} must be an integer")

    answer = word["answer"]
    answer_length = word["length"]
    if not isinstance(answer, str):
        problems.append(f"{label}: answer must be a string")
    elif reason := invalid_reason(answer):
        problems.append(f"{label}: answer {answer!r} is invalid ({reason})")
    elif _is_int(answer_length) and answer_length != len(answer):
        problems.append(f"{label}: length does not match answer")

    clue = word["clue"]
    if not (isinstance(clue, str) and clue.strip()):
        problems.append(f"{label}: clue must be a non-empty string")
    elif not unicodedata.is_normalized("NFC", clue):
        problems.append(f"{label}: clue is not NFC-normalized")

    return problems


def _runs(cells: set[Cell], direction: str) -> set[tuple[int, int, int]]:
    """Maximal runs of 2+ adjacent filled cells as (row, col, length)."""
    dr, dc = DELTA[direction]
    runs = set()
    for r, c in cells:
        if (r - dr, c - dc) in cells:
            continue
        length = 1
        while (r + length * dr, c + length * dc) in cells:
            length += 1
        if length >= 2:
            runs.add((r, c, length))
    return runs


def _unreachable_ids(neighbours: dict[int, set[int]], starting_id: int) -> list[int]:
    """Ids of words that can't be reached from `starting_id` via shared cells."""
    seen = {starting_id}
    queue = deque([starting_id])
    while queue:
        this_id = queue.popleft()
        for next_id in neighbours[this_id]:
            if next_id not in seen:
                seen.add(next_id)
                queue.append(next_id)
    return sorted(set(neighbours) - seen)


def _geometry_problems(layout: dict) -> list[str]:
    problems: list[str] = []
    words = layout["words"]
    width, height = layout["width"], layout["height"]

    letters: dict[Cell, str] = {}
    occupied_by: dict[str, dict[Cell, int]] = {ACROSS: {}, DOWN: {}}
    ids_at_cell: dict[Cell, list[int]] = defaultdict(list)
    for word in words:
        word_id = word["id"]
        direction = word["direction"]
        answer = word["answer"]
        r, c = word["row"], word["col"]
        dr, dc = DELTA[direction]
        for i, char in enumerate(answer):
            cell = (r + i * dr, c + i * dc)
            if not (0 <= cell[0] < height and 0 <= cell[1] < width):
                problems.append(f"word {word_id} lies outside the bounding box")
                break
            if cell in occupied_by[direction]:
                other = occupied_by[direction][cell]
                problems.append(
                    f"cell {cell} is in two {direction} words ({other}, {word_id})"
                )
            occupied_by[direction][cell] = word_id
            if letters.setdefault(cell, char) != char:
                problems.append(f"word {word_id} disagrees about the letter at {cell}")
            ids_at_cell[cell].append(word_id)

    for direction in DIRECTIONS:
        listed = {
            (word["row"], word["col"], word["length"])
            for word in words
            if word["direction"] == direction
        }
        runs = _runs(set(letters), direction)
        for r, c, n in sorted(runs - listed):
            problems.append(
                f"{direction} run at row {r}, col {c} (length {n}) is not a listed word"
            )
        for r, c, _ in sorted(listed - runs):
            problems.append(
                f"{direction} word at row {r}, col {c} is part of a longer run"
            )

    if letters:
        rows = {r for r, _ in letters}
        cols = {c for _, c in letters}
        actual_bounds = (min(rows), max(rows), min(cols), max(cols))
        expected_bounds = (0, height - 1, 0, width - 1)
        if actual_bounds != expected_bounds:
            problems.append("bounding box is not tight around the filled cells")

    for answer, count in Counter(word["answer"] for word in words).items():
        if count > 1:
            problems.append(f"answer {answer!r} appears {count} times")

    neighbours: dict[int, set[int]] = {word["id"]: set() for word in words}
    for word_ids in ids_at_cell.values():
        for this_id in word_ids:
            neighbours[this_id].update(
                other_id for other_id in word_ids if other_id != this_id
            )
    unreachable = _unreachable_ids(neighbours, words[0]["id"])
    if unreachable:
        problems.append(f"words are not all connected (unreachable ids: {unreachable})")

    return problems


def validate_layout(layout: object) -> list[str]:
    """Return a list of problems; an empty list means the layout is valid.

    Runs in stages. A stage only runs if the earlier ones found nothing it
    depends on, so later code never has to guard against malformed input:
      1. top-level fields exist
      2. header and word fields have the right types and values
      3. word ids are unique and ascending
      4. the words fit together geometrically
    """
    if not isinstance(layout, dict):
        return ["layout must be a JSON object"]

    problems = []

    problems += _key_problems("layout", layout, TOP_LEVEL_KEYS)
    if problems:
        return problems

    problems += _header_problems(layout)
    words = layout["words"]
    if not (words and isinstance(words, list)):
        problems.append("words must be a non-empty array")
        return problems
    for i, word in enumerate(words):
        problems += _word_problems(i, word)

    if problems:
        return problems  # check if well-formed words first before geometry check

    ids = [word["id"] for word in words]
    if ids != sorted(set(ids)):
        problems.append("words must have unique ids in ascending order")
        return problems

    return _geometry_problems(layout)


def dumps(layout: dict) -> str:
    """Canonical JSON text: stable key order, one word per line."""
    head = ",\n".join(
        f'  "{key}": {json.dumps(layout[key])}' for key in TOP_LEVEL_KEYS[:-1]
    )
    words = ",\n".join(
        "    " + json.dumps({k: w[k] for k in WORD_KEYS}, ensure_ascii=False)
        for w in layout["words"]
    )
    return "{\n" + head + ',\n  "words": [\n' + words + "\n  ]\n}\n"
