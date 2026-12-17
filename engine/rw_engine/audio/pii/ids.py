"""Recognize identifiers while retaining half-open ASR word indices."""

import re
from datetime import date

from rw_engine.audio.asr import Word

Hit = tuple[str, int, int]
ONES = ["zero", "jeden", "dwa", "trzy", "cztery", "pięć", "sześć", "siedem", "osiem", "dziewięć"]
NUMBERS = {
    word: str(i)
    for i, word in enumerate(
        [
            *ONES,
            "dziesięć",
            "jedenaście",
            "dwanaście",
            "trzynaście",
            "czternaście",
            "piętnaście",
            "szesnaście",
            "siedemnaście",
            "osiemnaście",
            "dziewiętnaście",
        ]
    )
}
NUMBERS.update(
    {
        w: str(n)
        for n, w in enumerate(
            ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
        )
    }
)
NUMBERS.update({"jedna": "1", "dwie": "2"})
TENS = {
    word: str(i)
    for i, word in enumerate(
        [
            "dwadzieścia",
            "trzydzieści",
            "czterdzieści",
            "pięćdziesiąt",
            "sześćdziesiąt",
            "siedemdziesiąt",
            "osiemdziesiąt",
            "dziewięćdziesiąt",
        ],
        2,
    )
}


def weighted(text: str, weights: str) -> int:
    return sum(int(a, 36) * int(b) for a, b in zip(text, weights, strict=True))


def pesel(text: str) -> bool:
    month = int(text[2:4])
    try:
        century = (1900, 2000, 2100, 2200, 1800)[month // 20]
        date(century + int(text[:2]), month % 20, int(text[4:6]))
    except ValueError:
        return False
    return weighted(text, "13791379131") % 10 == 0


def regon(text: str) -> bool:
    weights = "89234567" if len(text) == 9 else "2485097361248"
    return weighted(text[:-1], weights) % 11 % 10 == int(text[-1])


def kinds(digits: str, prefix: str) -> list[str]:
    size = len(digits)
    checks: dict[str, bool] = {}
    if size == 11:
        checks["PESEL"] = pesel(digits)
    if size == 10:
        checks["NIP"] = weighted(digits[:-1], "657234567") % 11 == int(digits[-1])
    if size in (9, 14):
        checks["REGON"] = regon(digits)
    if size == 26:
        checks["IBAN"] = int(digits[2:] + "2521" + digits[:2]) % 97 == 1
    if size == 9 or (size == 11 and digits.startswith("48")) or (size == 13 and digits.startswith("0048")):
        checks["PHONE"] = True
    if size == 6 and re.fullmatch("[a-z]{3}", prefix):
        checks["ID_CARD"] = weighted(prefix + digits, "731973173") % 10 == 0
    if size == 7 and re.fullmatch("[a-z]{2}", prefix):
        checks["PASSPORT"] = weighted(prefix + digits, "739173173") % 10 == 0
    return [kind if valid else kind + "_SUSPECT" for kind, valid in checks.items()]


def identifiers(words: list[Word]) -> list[Hit]:
    part_texts = [w.text.lower().strip(' ,;:!?()„”".') for w in words]
    result: list[Hit] = []
    i = 0
    while i < len(part_texts):
        part_text = part_texts[i]
        if "@" in part_text and part_text != "@":
            result.append(("EMAIL", i, i + 1))
        if part_text in {"małpa", "małpka", "at", "@"} and i > 0 and i + 1 < len(part_texts):
            end = i + 2
            while end + 1 < len(part_texts) and part_texts[end] in {"kropka", "dot", ""}:
                end += 2
            if end > i + 2 or "." in part_texts[i + 1] or part_text != "at":
                start = i - 1
                while start >= 2 and part_texts[start - 1] in {"kropka", "dot", ""}:
                    start -= 2
                result.append(("EMAIL", start, end))
        start = i
        prefix = ""
        digits = ""
        attached = re.fullmatch(r"([a-z]{2,3})-?(\d+)", part_text)
        if attached:
            prefix, digits = attached.groups()
            i += 1
        elif i and re.fullmatch("[a-z]{2,3}", part_texts[i - 1]):
            prefix = part_texts[i - 1]
        while i < len(part_texts):
            part = part_texts[i]
            if part in TENS:
                digits += TENS[part]
                if i + 1 == len(part_texts) or part_texts[i + 1] not in ONES[1:]:
                    digits += "0"
            elif part in NUMBERS:
                digits += NUMBERS[part]
            elif re.fullmatch(r"[+\d().\-/\s]+", part):
                digits += re.sub(r"\D", "", part)
            elif part != "plus":
                break
            i += 1
        if start == i:
            i += 1
            continue
        found = kinds(digits, prefix)
        for kind in found:
            include_prefix = kind.startswith(("ID_CARD", "PASSPORT")) or (
                prefix == "pl" and kind.startswith("IBAN")
            )
            result.append((kind, start - int(include_prefix and not attached), i))
        # Unknown numeric strings are not PII by themselves. Mask only recognized
        # identifier formats; otherwise ordinary numbers (prices, dates, counts,
        # addresses and statistics) would be beeped indiscriminately.
    return result
