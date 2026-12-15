"""Plain-text preview of a layout, for the terminal.

Each cell is three terminal columns: a full-width kana (two columns) plus a
space, so adjacent two-digit clue numbers stay readable. Clue numbers
are standard crossword numbers computed here from the word positions; the
`id` field in the layout is opaque and is never shown.
"""

from dataclasses import dataclass

from src.grid import ACROSS, DELTA, DOWN, Cell

BLANK = "   "
HIDDEN = "＿ "


@dataclass(frozen=True, slots=True)
class Lookups:
    """Data derived from a layout, computed once per render."""

    letter_at: dict[Cell, str]  # filled cell -> its letter
    number_at: dict[Cell, int]  # start cell -> display number


def _origin(word: dict) -> Cell:
    return (word["row"], word["col"])


def build_lookups(layout: dict) -> Lookups:
    letter_at: dict[Cell, str] = {}
    for word in layout["words"]:
        dr, dc = DELTA[word["direction"]]
        for char_index, char in enumerate(word["answer"]):
            letter_at[
                (word["row"] + char_index * dr, word["col"] + char_index * dc)
            ] = char
    number_at: dict[Cell, int] = {
        cell: display_num
        for display_num, cell in enumerate(
            sorted({_origin(word) for word in layout["words"]}), start=1
        )
    }
    return Lookups(letter_at, number_at)


def _render_cell(cell: Cell, lookups: Lookups, show_answers: bool) -> str:
    if cell not in lookups.letter_at:
        return BLANK
    if show_answers:
        return lookups.letter_at[cell] + " "
    if cell in lookups.number_at:
        return f"{lookups.number_at[cell]:<2} "
    return HIDDEN


def render_grid(layout: dict, lookups: Lookups, *, show_answers: bool = False) -> str:
    width, height = layout["width"], layout["height"]
    header = "   " + "".join(f"{c % 10}  " for c in range(width))
    lines = [header.rstrip()]
    for r in range(height):
        row = "".join(_render_cell((r, c), lookups, show_answers) for c in range(width))
        lines.append(f"{r:>2} {row.rstrip()}")
    return "\n".join(lines)


def render_clues(layout: dict, lookups: Lookups, *, show_answers: bool = False) -> str:
    lines = []
    for direction, title in ((ACROSS, "Across"), (DOWN, "Down")):
        words = sorted(
            (word for word in layout["words"] if word["direction"] == direction),
            key=_origin,
        )
        lines.append(title)
        for word in words:
            number = lookups.number_at[_origin(word)]
            text = f"{number:>3}. {word['clue']} ({word['length']})"
            if show_answers:
                text += f"  {word['answer']}"
            lines.append(text)
        lines.append("")
    return "\n".join(lines).rstrip()


def render_text(layout: dict, *, show_answers: bool = False) -> str:
    lookups = build_lookups(layout)
    return (
        render_grid(layout, lookups, show_answers=show_answers)
        + "\n\n"
        + render_clues(layout, lookups, show_answers=show_answers)
    )
