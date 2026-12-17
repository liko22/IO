"""Generate the local list from the two PESEL first-name XLSX files (docs/LICENSES.md)."""

import hashlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile


def read_names(path: Path) -> set[str]:
    if hashlib.sha256(path.read_bytes()).hexdigest().upper() not in {
        "A24BF34E9433039618FEBB6C6922E2FFB00CAD7E4D079CB2BA5D944AF79F3783",
        "1AB60966D052FB525AF6B7C502C0D48D5A75D11D2AAA3A24A49954CF13B6A6E6",
    }:
        raise ValueError("unexpected PESEL dataset")
    with ZipFile(path) as book:
        strings = [s.findtext("{*}t") or "" for s in ET.fromstring(book.read("xl/sharedStrings.xml"))]  # noqa: S314
        rows = ET.fromstring(book.read("xl/worksheets/sheet1.xml")).findall(".//{*}row")  # noqa: S314
        return {strings[int(row[0].findtext("{*}v") or "0")].lower() for row in rows[1:1001]}


def forms(name: str) -> set[str]:
    result = {name}
    if name.endswith("a"):
        stem = name[:-1]
        result.update(stem + s for s in ("y", "i", "ie", "ę", "ą", "o"))
        if stem.endswith("r"):
            result.add(stem + "ze")
        if stem.endswith("i"):
            result.add(stem)
        if stem.endswith(("k", "g")):
            result.add(stem[:-1] + ("ce" if stem.endswith("k") else "dze"))
    else:
        result.update(name + s for s in ("a", "owi", "em", "ie", "u"))
    return result


if __name__ == "__main__":
    base = {
        "john",
        "james",
        "mary",
        "michael",
        "william",
        "robert",
        "jennifer",
        "david",
        "linda",
        "richard",
        "patricia",
        "elizabeth",
    }
    for source in sys.argv[1:]:
        base.update(read_names(Path(source)))
    target = Path(__file__).resolve().parents[1] / "rw_engine/audio/pii/first_names.txt"
    target.write_text(
        "\n".join(sorted({f for n in base for f in forms(n)})) + "\n", encoding="utf-8", newline="\n"
    )
