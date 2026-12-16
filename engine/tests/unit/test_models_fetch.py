"""Model fetcher tests against a local HTTP server (no internet)."""

from __future__ import annotations

import hashlib
import io
import threading
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from rw_engine.models.fetch import FetchError, fetch, verify
from rw_engine.models.manifest import Manifest, ModelEntry, ModelIntegrityError, ModelStore

WEIGHTS = b"fake onnx weights " * 1000
OTHER = b"another file " * 500


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


ARCHIVE = _zip({"det.onnx": WEIGHTS, "rec.onnx": OTHER, "unused.onnx": b"x"})


class _Server:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.requests: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.requests.append(self.path)
                body = outer.files.get(self.path)
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture
def server() -> Iterator[_Server]:
    srv = _Server()
    srv.files = {"/weights.onnx": WEIGHTS, "/pack.zip": ARCHIVE}
    yield srv
    srv.httpd.shutdown()


def _entries(base: str, **overrides: Any) -> list[ModelEntry]:
    """Built through model_validate, exactly like entries loaded from manifest.yaml."""
    common = {
        "task": "test",
        "code_license": "MIT",
        "weights_license": "MIT",
        "non_commercial": False,
        "source": "test",
    }
    plain = ModelEntry.model_validate(
        {
            "id": "plain",
            "group": "g1",
            "url": f"{base}/weights.onnx",
            "sha256": _sha(WEIGHTS),
            "size_bytes": len(WEIGHTS),
            "dest": "plain/weights.onnx",
            **common,
            **overrides,
        }
    )
    packed = ModelEntry.model_validate(
        {
            "id": "packed",
            "group": "g2",
            "url": f"{base}/pack.zip",
            "sha256": _sha(ARCHIVE),
            "size_bytes": len(ARCHIVE),
            "archive": "zip",
            "extract": [
                {"member": "det.onnx", "dest": "pack/det.onnx", "sha256": _sha(WEIGHTS)},
                {"member": "rec.onnx", "dest": "pack/rec.onnx", "sha256": _sha(OTHER)},
            ],
            **common,
        }
    )
    return [plain, packed]


def test_fetch_downloads_verifies_and_extracts(server: _Server, tmp_path: Path) -> None:
    result = fetch(_entries(server.base), tmp_path, progress=lambda _: None)
    assert result.downloaded == ("plain", "packed")
    assert (tmp_path / "plain/weights.onnx").read_bytes() == WEIGHTS
    assert (tmp_path / "pack/det.onnx").read_bytes() == WEIGHTS
    assert (tmp_path / "pack/rec.onnx").read_bytes() == OTHER
    assert not (tmp_path / "pack/unused.onnx").exists()
    # No temp/partial files left behind
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pack", "plain"]


def test_second_fetch_downloads_nothing(server: _Server, tmp_path: Path) -> None:
    fetch(_entries(server.base), tmp_path, progress=lambda _: None)
    server.requests.clear()
    result = fetch(_entries(server.base), tmp_path, progress=lambda _: None)
    assert result.downloaded == ()
    assert result.skipped == ("plain", "packed")
    assert server.requests == []


def test_tampered_download_is_rejected_and_discarded(server: _Server, tmp_path: Path) -> None:
    server.files["/weights.onnx"] = WEIGHTS[:-1] + b"!"  # same size, different content
    with pytest.raises(FetchError, match="SHA-256 mismatch"):
        fetch(_entries(server.base)[:1], tmp_path, progress=lambda _: None)
    assert not (tmp_path / "plain/weights.onnx").exists()
    assert list(tmp_path.iterdir()) == []


def test_oversized_download_is_rejected(server: _Server, tmp_path: Path) -> None:
    server.files["/weights.onnx"] = WEIGHTS + b"extra"
    with pytest.raises(FetchError, match="exceeds"):
        fetch(_entries(server.base)[:1], tmp_path, progress=lambda _: None)
    assert list(tmp_path.iterdir()) == []


def test_corrupted_local_file_is_redownloaded(server: _Server, tmp_path: Path) -> None:
    fetch(_entries(server.base), tmp_path, progress=lambda _: None)
    (tmp_path / "plain/weights.onnx").write_bytes(b"corrupted")
    assert verify(_entries(server.base), tmp_path) == ["plain/weights.onnx"]
    result = fetch(_entries(server.base), tmp_path, progress=lambda _: None)
    assert result.downloaded == ("plain",)
    assert verify(_entries(server.base), tmp_path) == []


def test_non_https_remote_url_is_refused(tmp_path: Path) -> None:
    entries = _entries("http://example.com")
    with pytest.raises(FetchError, match="non-HTTPS"):
        fetch(entries[:1], tmp_path, progress=lambda _: None)


def test_model_store_refuses_missing_and_tampered_files(server: _Server, tmp_path: Path) -> None:
    entries = _entries(server.base)
    manifest = Manifest(version=1, models=tuple(entries))
    store = ModelStore(manifest, tmp_path)
    with pytest.raises(ModelIntegrityError, match="missing"):
        store.path("plain/weights.onnx")

    fetch(entries, tmp_path, progress=lambda _: None)
    (tmp_path / "pack/det.onnx").write_bytes(b"tampered")
    with pytest.raises(ModelIntegrityError, match="SHA-256"):
        ModelStore(manifest, tmp_path).path("pack/det.onnx")
    assert ModelStore(manifest, tmp_path).path("plain/weights.onnx") == tmp_path / "plain/weights.onnx"
    with pytest.raises(ModelIntegrityError, match="not listed"):
        store.path("something/else.onnx")


@pytest.mark.parametrize("bad_dest", ["../escape.onnx", "/abs.onnx", "a\\b.onnx", "a/../../b"])
def test_manifest_rejects_paths_escaping_model_dir(bad_dest: str) -> None:
    data = _entries("https://example.com")[0].model_dump(mode="json")
    with pytest.raises(ValueError, match="relative"):
        ModelEntry.model_validate({**data, "dest": bad_dest})


def test_manifest_select(server: _Server) -> None:
    entries = _entries(server.base)
    optional = entries[1].model_copy(update={"optional": True})
    manifest = Manifest(version=1, models=(entries[0], optional))
    assert [m.id for m in manifest.select(None, include_optional=False)] == ["plain"]
    assert [m.id for m in manifest.select(None, include_optional=True)] == ["plain", "packed"]
    assert [m.id for m in manifest.select(["g2"], include_optional=False)] == ["packed"]
    with pytest.raises(KeyError):
        manifest.select(["nope"], include_optional=False)


def test_repo_manifest_is_valid() -> None:
    from rw_engine.models.manifest import DEFAULT_MANIFEST

    manifest = Manifest.load(DEFAULT_MANIFEST)
    assert manifest.models, "manifest must list at least one model"
    for m in manifest.models:
        assert str(m.url).startswith("https://")
