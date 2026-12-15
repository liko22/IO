"""TOTP enrollment endpoints (TODO.md E4.2). Allowed before TOTP is done (PASSWORD_OK session)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import Engine

from rw_engine.api.deps import db_engine
from rw_engine.api.permissions import require
from rw_engine.auth import enrollment
from rw_engine.auth.qr import qr_svg
from rw_engine.auth.rbac import Permission
from rw_engine.auth.sessions import AuthContext
from rw_engine.clock import Clock
from rw_engine.crypto.field import FieldCipher

router = APIRouter(prefix="/auth/totp", tags=["auth"])

SelfServicePartial = Annotated[AuthContext, Depends(require(Permission.ACCOUNT_SELF, allow_partial=True))]


class TotpSetupResponse(BaseModel):
    qr_svg: str
    manual_key: str
    uri: str


class TotpConfirmRequest(BaseModel):
    code: str = Field(max_length=32)


class TotpConfirmResponse(BaseModel):
    #: Shown once; only hashes are kept.
    recovery_codes: list[str]


def _cipher(request: Request) -> FieldCipher:
    cipher: FieldCipher = request.app.state.field_cipher
    return cipher


@router.post("/setup")
def setup(
    context: SelfServicePartial,
    engine: Annotated[Engine, Depends(db_engine)],
    cipher: Annotated[FieldCipher, Depends(_cipher)],
) -> TotpSetupResponse:
    started = enrollment.start(engine, cipher, user_id=context.user_id)
    return TotpSetupResponse(qr_svg=qr_svg(started.uri), manual_key=started.manual_key, uri=started.uri)


@router.post("/confirm")
def confirm(
    body: TotpConfirmRequest,
    request: Request,
    context: SelfServicePartial,
    engine: Annotated[Engine, Depends(db_engine)],
    cipher: Annotated[FieldCipher, Depends(_cipher)],
) -> TotpConfirmResponse:
    clock: Clock = request.app.state.clock
    codes = enrollment.confirm(
        engine, cipher, user_id=context.user_id, token_hash=context.token_hash, code=body.code, now=clock()
    )
    return TotpConfirmResponse(recovery_codes=codes)
