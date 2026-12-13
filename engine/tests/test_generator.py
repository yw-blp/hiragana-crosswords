"""Tests for src/generator.py.

Run from engine/:  python -m pytest tests/test_generator.py
"""

import datetime
from pathlib import Path

import pytest

from src.generator import Config, GenerationError, generate
from src.index import Entry, VocabIndex, load_vocab
from src.layout import dumps, validate_layout

VOCAB_PATH = Path(__file__).resolve().parent.parent / "data" / "vocab.json"
DATE = datetime.date(2026, 10, 7)

# Seeds for the bulk test. Lower this while iterating if the run is slow.
SEED_COUNT = 100


@pytest.fixture(scope="module")
def index() -> VocabIndex:
    return VocabIndex(load_vocab(VOCAB_PATH))


def _clue_key(clue: str) -> str:
    """Same normalisation as VocabIndex.clue_keys."""
    return " ".join(clue.casefold().split())


@pytest.mark.parametrize("seed", range(SEED_COUNT))
def test_generated_layout_is_valid(index: VocabIndex, seed: int) -> None:
    config = Config()
    layout = generate(index, date=DATE, seed=seed, config=config)

    assert validate_layout(layout) == []
    assert config.min_words <= len(layout["words"]) <= config.target_words
    assert layout["width"] <= config.max_width
    assert layout["height"] <= config.max_height
    assert layout["date"] == DATE.isoformat()
    assert layout["seed"] == seed

    # Words with the same clue would be indistinguishable to the player.
    clue_keys = [_clue_key(word["clue"]) for word in layout["words"]]
    assert len(clue_keys) == len(set(clue_keys))


def test_same_seed_gives_same_layout(index: VocabIndex) -> None:
    first = generate(index, date=DATE, seed=12345)
    second = generate(index, date=DATE, seed=12345)

    assert first == second
    assert dumps(first) == dumps(second)


def test_different_seeds_give_different_layouts(index: VocabIndex) -> None:
    layouts = {
        dumps(generate(index, date=DATE, seed=seed)) for seed in range(5)
    }

    # Not a hard guarantee in theory, but 5 identical puzzles means the seed
    # is being ignored.
    assert len(layouts) > 1


# Deliberately lenient word counts: these tests are about the size limits, not
# about whether a cramped grid can reach the default 14-18 words.
@pytest.mark.parametrize(
    ("max_width", "max_height"),
    [(12, 20), (20, 12), (8, 20), (20, 8)],
)
@pytest.mark.parametrize("seed", range(10))
def test_non_square_grid_respects_limits(
    index: VocabIndex, max_width: int, max_height: int, seed: int
) -> None:
    config = Config(
        max_width=max_width,
        max_height=max_height,
        target_words=10,
        min_words=6,
    )
    layout = generate(index, date=DATE, seed=seed, config=config)

    assert validate_layout(layout) == []
    assert layout["width"] <= max_width
    assert layout["height"] <= max_height


def test_tiny_vocabulary_without_seed_candidates_raises() -> None:
    # Both answers are shorter than seed_min_length (4), so no seed can be placed.
    tiny = VocabIndex([Entry("みず", "water", "n5"), Entry("みせ", "shop", "n5")])

    with pytest.raises(GenerationError):
        generate(tiny, date=DATE, seed=1, config=Config(max_attempts=3))


def test_vocabulary_that_cannot_grow_raises() -> None:
    # Valid seeds exist, but the two words share no character, so the puzzle
    # can never grow past one word (min_words defaults to 14).
    tiny = VocabIndex(
        [Entry("あいうえ", "first", "n5"), Entry("かきくけ", "second", "n5")]
    )

    with pytest.raises(GenerationError, match="at least"):
        generate(tiny, date=DATE, seed=1, config=Config(max_attempts=3))