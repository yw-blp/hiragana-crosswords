"""Turn a raw JLPT definition into a clue. Pure functions, no I/O."""

import re

from src.kana import normalize

# lowercase word -> word with its correct capitalization
PROPER_NOUNS: dict[str, str] = {
    "sunday": "Sunday",
    "monday": "Monday",
    "tuesday": "Tuesday",
    "wednesday": "Wednesday",
    "thursday": "Thursday",
    "friday": "Friday",
    "saturday": "Saturday",
    "i": "I",
    "phd": "PhD",
    "mrs": "Mrs",
    "japan": "Japan",
    "japanese": "Japanese",
    "chinese": "Chinese",
    "english": "English",
    "buddha": "Buddha",
    "buddhist": "Buddhist",
    "shinto": "Shinto",
    "tokyo": "Tokyo",
}

# lowercase bases (periods kept, edge punctuation removed) -> replacement words
COMPOUND_PROPER_NOUNS: dict[tuple[str, ...], tuple[str, ...]] = {
    ("prime", "minister"): ("Prime", "Minister"),
    ("national", "diet"): ("National", "Diet"),
    ("ind.", "day"): ("Independence", "Day"),
}

# base as it appears in the raw data -> corrected base
CORRECTIONS: dict[str, str] = {
    "conj": "conj.",
    "exp": "exp.",
    "int": "int.",
    "etc": "etc.",
    "fam": "familiar",
    "neg": "negative",
    "neg.": "negative",
    "abbr": "abbreviation",
    "vulg": "vulgar",
    "sl": "slang",
}

_NUMBER_MARKER = re.compile(r"\(\d+\)")  # "(1)", "(2)", ...
# Leading and trailing punctuation excludes periods, so periods stay in the base.
_TOKEN_PARTS = re.compile(r"([^\w.]*)(.*?)([^\w.]*)")


def _split_token(token: str) -> tuple[str, str, str]:
    """Split a token into (leading punctuation, base, trailing punctuation)."""
    match = _TOKEN_PARTS.fullmatch(token)
    assert match is not None  # tokens come from str.split(), so no newlines
    prefix, base, suffix = match.groups()
    return prefix, base, suffix


def _replace_compound(tokens: tuple[str, ...]) -> tuple[str, ...]:
    """Replace compound proper nouns anywhere in the tokens.

    Keeps the first token's leading punctuation and the last token's trailing
    punctuation; punctuation between the matched tokens is dropped.
    """
    result: list[str] = []
    i = 0
    while i < len(tokens):
        for bases, replacement in COMPOUND_PROPER_NOUNS.items():
            splitted_tokens = [
                _split_token(token) for token in tokens[i : i + len(bases)]
            ]
            if tuple(base for _, base, _ in splitted_tokens) != bases:
                continue
            first_prefix, _, _ = splitted_tokens[0]
            _, _, last_suffix = splitted_tokens[-1]
            replacement_tokens = list(replacement)
            replacement_tokens[0] = first_prefix + replacement_tokens[0]
            replacement_tokens[-1] += last_suffix
            result.extend(replacement_tokens)
            i += len(bases)
            break
        else:
            result.append(tokens[i])
            i += 1
    return tuple(result)


def _replace_token(token: str) -> str:
    """Restore capitalization or abbreviation periods, keeping edge punctuation."""
    prefix, base, suffix = _split_token(token)
    base = CORRECTIONS.get(base, base)
    base = PROPER_NOUNS.get(base, base)
    return prefix + base + suffix


def definition_to_clue(raw_definition: str) -> str | None:
    """Return the cleaned clue, or None if the entry should be skipped."""
    raw_definition = raw_definition.strip()
    if not raw_definition or raw_definition.startswith("TODO"):
        return None

    cleaned_segments: list[str] = []
    for raw_segment in raw_definition.split(","):
        normalized = _NUMBER_MARKER.sub("", raw_segment).strip().lower()
        tokens = tuple(normalized.split())
        if not tokens:
            continue
        tokens = _replace_compound(tokens)
        cleaned_segments.append(" ".join(_replace_token(token) for token in tokens))
    cleaned_clue = ", ".join(cleaned_segments)
    return normalize(cleaned_clue) or None
