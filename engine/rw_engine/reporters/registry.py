from dataclasses import dataclass
from functools import cached_property
from threading import Lock

import cv2
import numpy as np
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from rw_engine.config import Settings
from rw_engine.crypto.field import FieldCipher
from rw_engine.errors import ApiError, EngineError, ErrorCode
from rw_engine.media.intake import resolve_source
from rw_engine.models.manifest import ModelIntegrityError
from rw_engine.storage.models import Reporter, ReporterEmbedding
from rw_engine.vision.face_detector import ScrfdDetector
from rw_engine.vision.face_embedder import MODEL_PATH, ArcFaceEmbedder, Embedding, quality
from rw_engine.vision.types import FaceDetectorError

MAX_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class Summary:
    id: int
    display_name: str
    photo_count: int


def existing(db: Session, rid: int) -> Reporter:
    row = db.get(Reporter, rid)
    if row is None:
        raise ApiError(404, ErrorCode.REPORTER_NOT_FOUND, {"id": rid})
    return row


def summary(db: Session, row: Reporter) -> Summary:
    count = db.scalar(select(func.count()).where(ReporterEmbedding.reporter_id == row.id))
    return Summary(row.id, row.display_name, count or 0)


def aad(rid: int) -> bytes:
    return f"reporter_embeddings.vector:{rid}:{MODEL_PATH}".encode()


class Registry:
    def __init__(self, db: Engine, cipher: FieldCipher, settings: Settings):
        self.db = db
        self.cipher = cipher
        self.settings = settings
        self.photo_lock = Lock()

    @cached_property
    def detector(self) -> ScrfdDetector:
        return ScrfdDetector.from_settings(self.settings)

    @cached_property
    def embedder(self) -> ArcFaceEmbedder:
        return ArcFaceEmbedder.from_settings(self.settings)

    def list_all(self) -> list[Summary]:
        with Session(self.db) as db:
            rows = db.execute(
                select(Reporter, func.count(ReporterEmbedding.id))
                .outerjoin(ReporterEmbedding)
                .group_by(Reporter.id)
                .order_by(Reporter.display_name, Reporter.id)
            )
            return [Summary(row.id, row.display_name, count) for row, count in rows]

    def create(self, name: str, uid: int) -> Summary:
        with Session(self.db) as db, db.begin():
            row = Reporter(display_name=name, created_by=uid)
            db.add(row)
            db.flush()
            return Summary(row.id, name, 0)

    def rename(self, rid: int, name: str) -> Summary:
        with Session(self.db) as db, db.begin():
            row = existing(db, rid)
            row.display_name = name
            return summary(db, row)

    def delete(self, rid: int) -> int:
        with Session(self.db) as db, db.begin():
            db.delete(existing(db, rid))
            return rid

    def _photo(self, path: str) -> tuple[Embedding, float]:
        source = resolve_source(path)
        with source.open("rb") as file:
            data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES or not data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
            raise ApiError(422, ErrorCode.REPORTER_PHOTO_INVALID)
        decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if decoded is None:
            raise ApiError(422, ErrorCode.REPORTER_PHOTO_INVALID)
        image = np.asarray(decoded, dtype=np.uint8)
        faces = self.detector.detect(image)
        if not faces:
            raise ApiError(422, ErrorCode.REPORTER_PHOTO_NO_FACE)
        if len(faces) > 1:
            raise ApiError(422, ErrorCode.REPORTER_PHOTO_MULTIPLE_FACES)
        face = faces[0]
        if face.box[3] - face.box[1] < 112:
            raise ApiError(422, ErrorCode.REPORTER_PHOTO_FACE_TOO_SMALL)
        score, sharpness = quality(image, face)
        if sharpness < self.settings.reporter_sharpness:
            raise ApiError(422, ErrorCode.REPORTER_PHOTO_BLURRY)
        return self.embedder.embed(image, face.landmarks), score

    def add_photo(self, rid: int, path: str) -> Summary:
        with Session(self.db) as db:
            existing(db, rid)
        try:
            with self.photo_lock:
                vector, score = self._photo(path)
        except ModelIntegrityError:
            raise ApiError(422, ErrorCode.MODELS_MISSING) from None
        except EngineError as exc:
            raise ApiError(422, exc.code) from None
        except (OSError, cv2.error, FaceDetectorError, ValueError, RuntimeError):
            raise ApiError(422, ErrorCode.REPORTER_PHOTO_INVALID) from None
        with Session(self.db) as db, db.begin():
            row = existing(db, rid)
            db.add(
                ReporterEmbedding(
                    reporter_id=rid,
                    model_id=MODEL_PATH,
                    quality=score,
                    vector_enc=self.cipher.encrypt(vector.tobytes(), aad=aad(rid)),
                )
            )
            db.flush()
            return summary(db, row)

    def references(self, ids: tuple[int, ...]) -> dict[int, list[Embedding]]:
        result: dict[int, list[Embedding]] = {}
        with Session(self.db) as db:
            for row in db.scalars(
                select(ReporterEmbedding).where(
                    ReporterEmbedding.reporter_id.in_(ids), ReporterEmbedding.model_id == MODEL_PATH
                )
            ):
                data = self.cipher.decrypt(row.vector_enc, aad=aad(row.reporter_id))
                result.setdefault(row.reporter_id, []).append(np.frombuffer(data, np.float32))
        if set(ids) != set(result):
            raise EngineError(ErrorCode.REPORTER_NOT_READY)
        return result
