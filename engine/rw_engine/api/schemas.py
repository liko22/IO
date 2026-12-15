"""Pydantic schemas shared by several routers."""

from __future__ import annotations

from pydantic import BaseModel

from rw_engine.enums import Role


class UserOut(BaseModel):
    id: int
    login: str
    display_name: str
    role: Role
