"""Randomised backtracking crossword generator.

The search grows a puzzle one entry at a time:

1. Place a random seed entry.
2. Pick a few random *open* cells (cells covered by one word only) and list
   every vocabulary entry that could cross them perpendicularly and is legal
   according to `Grid.preview_placement`.
3. Rank those candidates (more crossings, compact shape, easier level, plus
   random jitter) and try the best few, recursing on each.
4. If a branch dead-ends, undo and try the next one.

A search is cut off after `max_nodes` steps; the generator then restarts with
fresh randomness, and finally falls back to the largest puzzle found if it is
big enough. Everything random comes from one `random.Random(seed)`, so the
same seed, vocabulary and config always give the same puzzle.
"""

import datetime
import heapq
import random
from dataclasses import dataclass
from typing import NamedTuple

from src.grid import ACROSS, DELTA, DOWN, Grid, GridPreview, PlacedEntry
from src.index import Entry, VocabIndex
from src.layout import SCHEMA_VERSION, validate_layout

# Candidate scoring. Only the relative sizes matter.
RARITY_WEIGHT = 0.0  # score gained by an entry with rarity 2.0 (1.0 = average)
MAX_RARITY = 2.0  # cap, so one very rare word can't dominate the score
IDEAL_LENGTH = 4.6  # answers near this length score best (4 and 5 tie)
LENGTH_PENALTY = 0.6  # per squared distance from IDEAL_LENGTH
EXTRA_LENGTH_PENALTY = {2: 1.0}  # flat handicap
IDEAL_CROSSINGS = 2  # crossings a new word makes with words already placed
CROSSING_PENALTY = 1.5  # per crossing beyond the ideal
GROWTH_WEIGHT = 0.165  # per cell of bounding-box area added
SOFT_ASPECT_RATIO = 1.65  # no penalty up to this long-side/short-side ratio
ASPECT_PENALTY = 8.0  # per squared unit of ratio beyond SOFT_ASPECT_RATIO
LEVEL_BONUS = {"n5": 0.6, "n4": 0.3, "n3": 0.0}
JITTER = 1.0  # random.random() * JITTER breaks ties and adds variety


class Move(NamedTuple):
    """Place entry `entry_index` with its first cell at (row, col)."""

    entry_index: int  # index into VocabIndex.entries
    row: int
    col: int
    direction: str  # ACROSS or DOWN


class GenerationError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Config:
    max_width: int = 20
    max_height: int = 12
    target_words: int = 20  # stop as soon as the puzzle has this many words
    min_words: int = 16  # accept a partial puzzle if it has at least this many
    seed_min_length: int = 4
    seed_max_length: int = 6
    max_nodes: int = 300  # search steps per attempt
    max_attempts: int = 30
    moves_per_node: int = 3  # moves tried per step
    cells_per_node: int = 8  # open cells sampled per step


def _shuffle(items: list, rng: random.Random) -> None:
    """Fisher-Yates using only rng.random(), whose sequence Python guarantees
    stays the same across versions (shuffle() and choice() make no such promise).
    """
    for i in range(len(items) - 1, 0, -1):
        j = int(rng.random() * (i + 1))
        items[i], items[j] = items[j], items[i]


def _perpendicular(direction: str | None) -> str | None:
    """The other direction, or None if no direction."""
    if direction == ACROSS:
        return DOWN
    if direction == DOWN:
        return ACROSS
    return None


def _aspect_ratio(width: int, height: int) -> float:
    """Long side over short side, so always >= 1."""
    return max(width, height) / min(width, height)


def _score_move(
    entry: Entry,
    entry_rarity: float,
    preview: GridPreview,
    current_area: int,
    rng: random.Random,
) -> float:
    """Score a legal move; higher is better.

    `preview` is what the grid would look like after the move and
    `current_area` is the bounding-box area before it. Draws exactly one
    number from `rng` (the jitter), so calling it once per legal move keeps
    the search deterministic.
    """

    area_growth = preview.height * preview.width - current_area
    aspect_ratio = _aspect_ratio(preview.width, preview.height)
    return (
        RARITY_WEIGHT * (min(entry_rarity, MAX_RARITY) - 1.0)
        - CROSSING_PENALTY * abs(preview.crossings - IDEAL_CROSSINGS)
        - GROWTH_WEIGHT * area_growth
        - LENGTH_PENALTY * (len(entry.answer) - IDEAL_LENGTH) ** 2
        - EXTRA_LENGTH_PENALTY.get(len(entry.answer), 0.0)
        - ASPECT_PENALTY * max(0.0, aspect_ratio - SOFT_ASPECT_RATIO) ** 2
        + LEVEL_BONUS[entry.level]
        + JITTER * rng.random()
    )


class _Search:
    """One attempt at building a puzzle."""

    def __init__(self, index: VocabIndex, config: Config, rng: random.Random):
        self.index = index
        self.config = config
        self.rng = rng
        self.grid = Grid(config.max_width, config.max_height)
        self.clues_in_use: set[str] = set()
        self.nodes = 0
        self.largest_puzzle: list[PlacedEntry] = []

    def run(self) -> bool:
        """Return True if the target word count was reached."""
        if not self._place_seed_entry():
            return False
        return self._extend()

    def _place(self, move: Move) -> None:
        entry_index, row, col, direction = move
        answer = self.index.entries[entry_index].answer
        self.grid.place(entry_index, answer, row, col, direction)
        self.clues_in_use.add(self.index.clue_keys[entry_index])

    def _seed_candidates(self) -> list[int]:
        """Indices of entries allowed to start a puzzle, by answer length."""
        config = self.config
        return self.index.entry_indices_in_length_range(
            config.seed_min_length, config.seed_max_length
        )

    def _place_seed_entry(self) -> bool:
        config = self.config
        seed_candidates = self._seed_candidates()
        if not seed_candidates:
            return False
        entry_index = seed_candidates[int(self.rng.random() * len(seed_candidates))]
        entry_length = len(self.index.entries[entry_index].answer)
        if entry_length <= config.max_width:
            self._place(Move(entry_index, 0, 0, ACROSS))
        elif entry_length <= config.max_height:
            self._place(Move(entry_index, 0, 0, DOWN))
        else:
            return False
        return True

    def _extend(self) -> bool:
        grid, config = self.grid, self.config
        if grid.placed_entry_count > len(self.largest_puzzle):
            self.largest_puzzle = grid.placed_entries
        if grid.placed_entry_count >= config.target_words:
            return True
        if self.nodes >= config.max_nodes:
            return False
        self.nodes += 1

        for move in self._best_moves(config.moves_per_node):
            self._place(move)
            if self._extend():
                return True
            grid.undo()
            self.clues_in_use.discard(self.index.clue_keys[move.entry_index])
            if self.nodes >= config.max_nodes:
                return False
        return False

    def _best_moves(self, limit: int) -> list[Move]:
        """The `limit` best legal moves, best first."""
        grid, index, config, rng = self.grid, self.index, self.config, self.rng
        width, height = grid.size
        area = width * height
        open_cells = grid.open_cells()
        _shuffle(open_cells, rng)
        candidate_cells = open_cells[: config.cells_per_node]

        move_scores: dict[Move, float] = {}
        for row, col in candidate_cells:
            direction = _perpendicular(grid.direction_at((row, col)))
            char = grid.char_at((row, col))
            if direction is None or char is None:
                continue
            dr, dc = DELTA[direction]
            for occurrence_location in index.char_occurrence_locations[char]:
                entry_index, char_index = occurrence_location
                start_row = row - char_index * dr
                start_col = col - char_index * dc
                move = Move(entry_index, start_row, start_col, direction)
                entry_clue = index.clue_keys[entry_index]
                if move in move_scores or entry_clue in self.clues_in_use:
                    continue
                entry = index.entries[entry_index]
                entry_rarity = index.rarity_scores[entry_index]
                preview = grid.preview_placement(
                    entry.answer, start_row, start_col, direction
                )
                if preview is None:
                    continue
                move_scores[move] = _score_move(entry, entry_rarity, preview, area, rng)

        top_moves = heapq.nlargest(limit, move_scores, lambda move: move_scores[move])
        return top_moves


def build_layout(
    placed_entries: list[PlacedEntry],
    index: VocabIndex,
    date: datetime.date,
    seed: int,
) -> dict:
    """Turn placed entries into the layout dict: shifted to (0, 0), ids 1..n."""
    cells = [
        cell
        for placed_entry in placed_entries
        for cell in placed_entry.occupied_cells()
    ]
    low_r = min(r for r, _ in cells)
    low_c = min(c for _, c in cells)
    high_r = max(r for r, _ in cells)
    high_c = max(c for _, c in cells)
    words = [
        {
            "id": word_id,
            "direction": placed_entry.direction,
            "row": placed_entry.row - low_r,
            "col": placed_entry.col - low_c,
            "length": placed_entry.length,
            "answer": placed_entry.answer,
            "clue": index.entries[placed_entry.entry_index].clue,
        }
        for word_id, placed_entry in enumerate(placed_entries, start=1)
    ]
    return {
        "version": SCHEMA_VERSION,
        "date": date.isoformat(),
        "seed": seed,
        "width": high_c - low_c + 1,
        "height": high_r - low_r + 1,
        "words": words,
    }


def generate(
    index: VocabIndex,
    *,
    date: datetime.date,
    seed: int,
    # config: frozen dataclass, safe default
    config: Config = Config(),  # noqa: B008
) -> dict:
    """Generate the puzzle for `date`. Deterministic for a given seed."""
    rng = random.Random(seed)
    largest_puzzle: list[PlacedEntry] = []
    for _ in range(config.max_attempts):
        search = _Search(index, config, rng)
        reached_target = search.run()
        if len(search.largest_puzzle) > len(largest_puzzle):
            largest_puzzle = search.largest_puzzle
        if reached_target:
            break

    if len(largest_puzzle) < config.min_words:
        raise GenerationError(
            f"largest puzzle had {len(largest_puzzle)} words, "
            f"need at least {config.min_words} "
            f"(vocabulary: {len(index)} entries); try a bigger grid or more attempts"
        )
    layout = build_layout(largest_puzzle, index, date, seed)
    if problems := validate_layout(layout):
        raise GenerationError(
            "generator produced an invalid layout: " + "; ".join(problems)
        )
    return layout
