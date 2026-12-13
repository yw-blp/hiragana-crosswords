"""Command line interface.

Run from the engine directory:

    python -m src.cli generate --date 2026-11-16 -o puzzle.json --show
    python -m src.cli show puzzle.json --answers
    python -m src.cli validate puzzle.json
"""

import argparse
import datetime
import json
import sys
from pathlib import Path

from src.generator import Config, GenerationError, generate
from src.index import VocabIndex, load_vocab
from src.layout import dumps, validate_layout
from src.render import render_text

DEFAULT_VOCAB = Path(__file__).resolve().parent.parent / "data" / "vocab.json"


def default_seed(date: datetime.date) -> int:
    """2026-10-07 -> 20261007, as in docs/layout-schema.md."""
    return int(date.strftime("%Y%m%d"))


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


def _or_default(value: int | None, default: int) -> int:
    """`value or default` would also replace 0; only None means 'not given'."""
    return default if value is None else value


def _load_layout(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _generate(args: argparse.Namespace) -> int:
    date = args.date or datetime.date.today()
    seed = args.seed if args.seed is not None else default_seed(date)
    defaults = Config()
    config = Config(
        max_height=_or_default(args.height, defaults.max_height),
        max_width=_or_default(args.width, defaults.max_width),
        target_words=_or_default(args.words, defaults.target_words),
        min_words=_or_default(args.min_words, defaults.min_words),
        max_attempts=_or_default(args.attempts, defaults.max_attempts),
    )
    if config.min_words > config.target_words:
        print(
            f"error: minimum words ({config.min_words}) exceeds target words "
            f"({config.target_words}); lower --min-words or raise --words",
            file=sys.stderr,
        )
        return 1

    try:
        index = VocabIndex(load_vocab(args.vocab))
        layout = generate(index, date=date, seed=seed, config=config)
        text = dumps(layout)
        if args.out:
            # newline="\n": the same bytes on every OS (see .editorconfig)
            args.out.write_text(text, encoding="utf-8", newline="\n")
    except (OSError, ValueError, GenerationError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.out:
        print(f"wrote {len(layout['words'])} words to {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    if args.show:
        print(render_text(layout, show_answers=args.answers), file=sys.stderr)
    return 0


def _show(args: argparse.Namespace) -> int:
    try:
        layout = _load_layout(args.file)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if problems := validate_layout(layout):
        print("\n".join(problems), file=sys.stderr)
        return 1
    print(render_text(layout, show_answers=args.answers))
    return 0


def _validate(args: argparse.Namespace) -> int:
    try:
        problems = validate_layout(_load_layout(args.file))
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("ok")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    gen = commands.add_parser("generate", help="generate a puzzle")
    gen.add_argument("--date", type=_date, help="puzzle date (default: today)")
    gen.add_argument("--seed", type=int, help="default: the date as YYYYMMDD")
    gen.add_argument("--vocab", type=Path, default=DEFAULT_VOCAB)
    gen.add_argument("--width", type=_positive_int, help="maximum width in cells")
    gen.add_argument("--height", type=_positive_int, help="maximum height in cells")
    gen.add_argument("--words", type=_positive_int, help="target number of words")
    gen.add_argument("--min-words", type=_positive_int, help="fewest words to accept")
    gen.add_argument("--attempts", type=_positive_int, help="maximum restarts")
    gen.add_argument("-o", "--out", type=Path, help="write JSON here, not stdout")
    gen.add_argument("--show", action="store_true", help="print a preview to stderr")
    gen.add_argument("--answers", action="store_true", help="show answers in preview")
    gen.set_defaults(func=_generate)

    show = commands.add_parser("show", help="print a text preview of a layout file")
    show.add_argument("file", type=Path)
    show.add_argument("--answers", action="store_true")
    show.set_defaults(func=_show)

    validate = commands.add_parser("validate", help="check a layout against the schema")
    validate.add_argument("file", type=Path)
    validate.set_defaults(func=_validate)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
