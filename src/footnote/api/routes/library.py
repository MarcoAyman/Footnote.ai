"""Library routes (plan 11.5): `GET /library` (documents + status) and `GET /library/atlas` (atlas.bin). Owner: P2-C.

The P2 spine registers this router in app.py; P2-C fills it.
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["library"])
