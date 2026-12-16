"""ONNX Runtime sessions for the vision models (CPU only, TODO.md D9)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from rw_engine.models.manifest import ModelStore


class OnnxSession(Protocol):
    """The part of `onnxruntime.InferenceSession` the models use (tests pass a stub)."""

    def get_inputs(self) -> Sequence[Any]: ...

    def run(self, output_names: list[str] | None, input_feed: dict[str, Any]) -> list[Any]: ...


def load_session(store: ModelStore, model_path: str, threads: int) -> OnnxSession:
    """A CPU session for a manifest model; its SHA-256 is verified by the store first."""
    import onnxruntime as ort  # heavy import, only when a model is loaded

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.log_severity_level = 3  # errors only
    session: OnnxSession = ort.InferenceSession(
        str(store.path(model_path)), sess_options=options, providers=["CPUExecutionProvider"]
    )
    return session
