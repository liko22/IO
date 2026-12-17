import numpy as np
import pytest

from rw_engine.audio.asr import Transcript, Word, gaps
from rw_engine.audio.beep import mask_chunk, merge
from rw_engine.audio.pii.ids import identifiers
from rw_engine.audio.pii.names import names
from rw_engine.media.decode import AudioChunk


def words(text: str) -> list[Word]:
    return [Word(t, i * 200, i * 200 + 180, 0.95, "pl") for i, t in enumerate(text.split())]


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("4405 -1401 359", "PESEL"),
        ("cztery cztery zero pięć jeden cztery zero jeden trzy pięć dziewięć", "PESEL"),
        ("czterdzieści cztery zero pięć jeden cztery zero jeden trzy pięć dziewięć", "PESEL"),
        ("44051401358", "PESEL_SUSPECT"),
        ("601 234 567", "PHONE"),
        ("+48 601-234-567", "PHONE"),
        ("test małpa example kropka org", "EMAIL"),
        ("test@example.org", "EMAIL"),
        ("PL61 1090 1014 0000 0712 1981 2874", "IBAN"),
        ("601-234-5678", "NIP_SUSPECT"),
        ("ABC 123456", "ID_CARD_SUSPECT"),
        ("AB 1234567", "PASSPORT_SUSPECT"),
    ],
)
def test_ids(text: str, kind: str) -> None:
    tokens = words("numer " + text + " koniec")
    assert (kind, 1, len(tokens) - 1) in identifiers(tokens)


@pytest.mark.parametrize(
    "name",
    [
        "Anna",
        "Anny",
        "Annie",
        "Annę",
        "Anną",
        "Anno",
        "Jan",
        "Jana",
        "Janowi",
        "Janem",
        "Janie",
        "Piotr",
        "Piotra",
        "Piotrem",
        "Ewa",
        "Ewy",
        "Ewie",
        "Ewą",
        "Barbara",
        "Barbarze",
        "Adam",
        "Adamem",
        "Maria",
        "Marii",
        "Jakub",
        "Jakuba",
        "John",
        "Mary",
        "Robert",
        "James",
    ],
)
def test_names(name: str) -> None:
    assert ("NAME", 1, 3) in names(words(f"mówi {name.lower()} kowalski teraz"))


def test_name_free_sentences() -> None:
    sentences = [
        "Pogoda dopisała.",
        "W sobotę padało.",
        "Wczoraj było ciepło.",
        "Dzisiaj jest słonecznie.",
        "Pociąg już odjechał.",
        "Spotkanie zaczyna się rano.",
        "Gdzie jest dworzec?",
        "Trasa prowadzi przez las.",
        "Mieszkańcy bawili się do wieczora.",
        "Na rynku odbył się festyn.",
        "Chcę kupić bilet.",
        "Proszę zaczekać.",
        "Dziękuję za odpowiedź.",
        "To bardzo ciekawy film.",
        "Jutro wracamy do domu.",
        "W szkole trwają zajęcia.",
        "Przed budynkiem stoją rowery.",
        "Kiedy odjeżdża autobus?",
        "The weather was sunny.",
        "We arrived here yesterday.",
    ]
    assert not any(names(words(sentence)) for sentence in sentences)


def test_title() -> None:
    assert ("NAME", 1, 2) in names(words("pani Kowalska mówi"))


def test_a_first_name_without_a_surname_is_not_masked() -> None:
    assert names(words("Anna przyszła dzisiaj")) == []


def test_a_common_number_without_an_identifier_pattern_is_not_masked() -> None:
    assert identifiers(words("w roku 2026 sprzedano 1234567 biletów za 450 zł")) == []


def test_gaps() -> None:
    assert gaps([(0, 3000)], words("raz dwa")) == [(630, 3000)]
    assert Transcript([], [(0, 100)], "pl").unrecognized


def test_beep() -> None:
    assert merge([(300, 500), (100, 400)]) == [(100, 500)]
    samples = np.full((2, 16000), 0.2, np.float32)
    result = mask_chunk(AudioChunk(0, 16000, samples), [(100, 500)], 0)
    assert np.array_equal(result.samples[:, :1600], samples[:, :1600])
    assert np.array_equal(result.samples[:, 8000:], samples[:, 8000:])
    assert np.argmax(abs(np.fft.rfft(result.samples[0, 1600:8000]))) == 400
    assert np.array_equal(result.samples[0], result.samples[1])
