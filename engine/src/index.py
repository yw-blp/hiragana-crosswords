"""Vocabulary loading and the letter index the generator searches with."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from src.kana import invalid_reason, normalize

LEVELS = ("n5", "n4", "n3")


class CharOccurrenceLocation(NamedTuple):
    """Where one occurrence of a char sits in the vocabulary."""

    entry_index: int  # which entry
    char_index: int  # position within that entry's answer


@dataclass(frozen=True, slots=True)
class Entry:
    answer: str
    clue: str
    level: str


def load_vocab(path: Path | str) -> list[Entry]:
    """Read and strictly validate vocab.json (a list of answer/clue/level)."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"{path} is empty; run `python -m scripts.clean_vocab`")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}: invalid JSON ({error})") from error
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON array")
    if not data:
        raise ValueError(f"{path}: no entries")

    entries: list[Entry] = []
    seen: set[str] = set()
    for i, item in enumerate(data):
        where = f"{path}[{i}]"
        if not isinstance(item, dict) or set(item) != {"answer", "clue", "level"}:
            raise ValueError(f"{where}: expected keys answer, clue, level")
        answer, clue, level = item["answer"], item["clue"], item["level"]
        if not all(isinstance(v, str) for v in (answer, clue, level)):
            raise ValueError(f"{where}: values must be strings")
        if reason := invalid_reason(answer):
            raise ValueError(f"{where}: bad answer {answer!r} ({reason})")
        if not clue.strip():
            raise ValueError(f"{where}: empty clue")
        if clue != normalize(clue):
            raise ValueError(f"{where}: clue is not NFC-normalized")
        if level not in LEVELS:
            raise ValueError(f"{where}: unknown level {level!r}")
        if answer in seen:
            raise ValueError(f"{where}: duplicate answer {answer!r}")
        seen.add(answer)
        entries.append(Entry(answer, clue, level))
    return entries


class VocabIndex:
    """Entries plus lookups the generator needs.

    `char_occurrence_locations[char]` lists every (entry_index, char_index) where
    `char` occurs, so "which words can cross this cell?" is one dictionary lookup.
    Everything is built in entry order, so iteration order is deterministic.
    """

    def __init__(self, entries: list[Entry]) -> None:
        self.entries: tuple[Entry, ...] = tuple(entries)
        self.char_occurrence_locations: dict[str, list[CharOccurrenceLocation]] = {}
        for entry_index, entry in enumerate(self.entries):
            for char_index, char in enumerate(entry.answer):
                self.char_occurrence_locations.setdefault(char, []).append(
                    CharOccurrenceLocation(entry_index, char_index)
                )
        # Two words with same clue ("blue" for あお and あおい) would be
        # indistinguishable to player, so generator avoids pairing them.
        self.clue_keys: tuple[str, ...] = tuple(
            " ".join(entry.clue.casefold().split()) for entry in self.entries
        )
        # Frequency of kana appearances across the whole vocabulary. The index
        # above already has these counts, so no separate Counter is needed.
        char_frequency = {
            char: len(locations)
            for char, locations in self.char_occurrence_locations.items()
        }
        frequency_scores = []
        for entry in self.entries:
            total = sum(char_frequency[char] for char in entry.answer)
            frequency_scores.append(total / len(entry.answer))
        mean_frequency_score = sum(frequency_scores) / len(frequency_scores)
        # Rarity > 1: made of rarer kana than average entry
        # Rarity < 1: more common
        self.rarity_scores: tuple[float, ...] = tuple(
            mean_frequency_score / frequency_score
            for frequency_score in frequency_scores
        )

    def __len__(self) -> int:
        return len(self.entries)

    def entry_indices_in_length_range(
        self, min_length: int, max_length: int
    ) -> list[int]:
        """Indices of entries whose answer length is within [min, max]."""
        return [
            entry_index
            for entry_index, entry in enumerate(self.entries)
            if min_length <= len(entry.answer) <= max_length
        ]
