"""Time puzzle generation over many dates.

Run from engine/:  python -m scripts.time_generation [days]
"""

import datetime
import statistics
import sys
import time

from src.cli import DEFAULT_VOCAB, default_seed
from src.generator import Config, GenerationError, generate
from src.index import VocabIndex, load_vocab

START = datetime.date(2026, 12, 16)
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 60


def main() -> None:
    index = VocabIndex(load_vocab(DEFAULT_VOCAB))
    target = Config().target_words
    results = []  # (date, seconds, word count or None)
    for i in range(DAYS):
        day = START + datetime.timedelta(days=i)
        started = time.perf_counter()
        try:
            layout = generate(index, date=day, seed=default_seed(day))
            words = len(layout["words"])
        except GenerationError:
            words = None
        seconds = time.perf_counter() - started
        results.append((day, seconds, words))
        print(f"{day}  {seconds:6.2f}s  {words if words is not None else 'FAILED'}")

    times = [seconds for _, seconds, _ in results]
    failed = [day for day, _, words in results if words is None]
    short = [day for day, _, words in results if words is not None and words < target]
    print()
    print(f"dates:   {len(results)}")
    print(f"median:  {statistics.median(times):.2f}s")
    print(f"slowest: {max(times):.2f}s")
    print(f"failed:  {len(failed)} {failed}")
    print(f"below {target} words: {len(short)}")


if __name__ == "__main__":
    main()
