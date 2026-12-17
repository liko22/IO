from hypothesis import given
from hypothesis import strategies as st

from rw_engine.audio.pii.ids import ONES, identifiers, weighted
from tests.unit.test_speech import words


@given(st.integers(0, 9999))
def test_spoken_ids(seed: int) -> None:
    pesel = f"440514{seed:04}"
    nip = f"12345{seed:04}"
    bank = f"{seed:024}"
    control = weighted(nip, "657234567") % 11
    cases = {
        "PESEL": pesel + str(-weighted(pesel, "1379137913") % 10),
        "IBAN": f"{98 - int(bank + '252100') % 97:02}" + bank,
    }
    if control < 10:
        cases["NIP"] = nip + str(control)
    for kind, digits in cases.items():
        for text in (digits, " ".join(ONES[int(c)] for c in digits)):
            tokens = words(text)
            assert (kind, 0, len(tokens)) in identifiers(tokens)


def test_documents() -> None:
    for kind, prefix, suffix, weights in [
        ("ID_CARD", "abc", "23456", "731973173"),
        ("PASSPORT", "ab", "234567", "739173173"),
    ]:
        for n in range(10):
            value = prefix + str(n) + suffix
            expected = kind if weighted(value, weights) % 10 == 0 else kind + "_SUSPECT"
            assert (expected, 0, 1) in identifiers(words(value))
    for value in ("123456785", "12345678512347"):
        assert ("REGON", 0, 1) in identifiers(words(value))
    for kind, bad in [
        ("REGON", "123456786"),
        ("IBAN", "62109010140000071219812874"),
        ("PESEL", "44991401359"),
    ]:
        assert (kind + "_SUSPECT", 0, 1) in identifiers(words(bad))
