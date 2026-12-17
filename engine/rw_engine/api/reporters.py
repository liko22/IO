from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, StringConstraints

from rw_engine.api.media import MAX_PATH_CHARS
from rw_engine.api.permissions import require
from rw_engine.auth.rbac import Permission
from rw_engine.auth.sessions import AuthContext
from rw_engine.reporters.registry import Registry, Summary

router = APIRouter(prefix="/reporters", tags=["reporters"])
Manager = Annotated[AuthContext, Depends(require(Permission.REPORTERS_MANAGE))]
Viewer = Annotated[AuthContext, Depends(require(Permission.REPORTERS_VIEW))]


def registry(request: Request) -> Registry:
    value: Registry = request.app.state.registry
    return value


Store = Annotated[Registry, Depends(registry)]


class ReporterName(BaseModel):
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class PhotoRequest(BaseModel):
    path: str = Field(max_length=MAX_PATH_CHARS)


@router.get("")
def reporters(_: Viewer, store: Store) -> list[Summary]:
    return store.list_all()


@router.post("", status_code=201)
def create(body: ReporterName, actor: Manager, store: Store) -> Summary:
    return store.create(body.display_name, actor.user_id)


@router.patch("/{rid}")
def rename(rid: int, body: ReporterName, _: Manager, store: Store) -> Summary:
    return store.rename(rid, body.display_name)


@router.delete("/{rid}")
def delete(rid: int, _: Manager, store: Store) -> int:
    return store.delete(rid)


@router.post("/{rid}/photos", status_code=201)
def photo(rid: int, body: PhotoRequest, _: Manager, store: Store) -> Summary:
    return store.add_photo(rid, body.path)
