"""DEXPI ids for objects created by schemantics."""

from __future__ import annotations


def mint_dexpi_id(cls: str, uid: str) -> str:
    return f"{cls}_{uid[-10:]}"  # DEXPI ids allow only [A-Za-z_][A-Za-z_0-9]*
