from pathlib import Path

from rw_engine.audio.asr import Word
from rw_engine.audio.pii.ids import Hit

FIRST = frozenset(Path(__file__).with_name("first_names.txt").read_text(encoding="utf8").splitlines())
TITLES = {"pan", "pani", "pana", "panią", "panem", "panu", "państwo", "mr", "mrs", "ms"}
SUFFIXES = (
    "ski",
    "ska",
    "cki",
    "cka",
    "dzki",
    "dzka",
    "wicz",
    "czyk",
    "ak",
    "ek",
    "skiego",
    "skiej",
    "skim",
    "ską",
    "czuk",
)


def names(words: list[Word]) -> list[Hit]:
    tokens = [w.text.strip(" ,.;:!?()„”") for w in words]
    result = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        lower = token.lower()
        if lower in FIRST:
            end = i + 1
            if end < len(tokens) and (
                tokens[end][:1].isupper() or tokens[end].lower().endswith(SUFFIXES)
            ):
                end += 1
                result.append(("NAME", i, end))
                i = end
                continue
            # A common first name on its own is not enough context to identify a person.
            # Continue so a following title/surname can still be considered independently.
        titled = i > 0 and tokens[i - 1].lower() in TITLES
        if token and (titled or (token[0].isupper() and lower.endswith(SUFFIXES))):
            result.append(("NAME", i, i + 1))
        i += 1
    return result
