"""Session document routes (plan 11.5, 4.5): upload, list, attach, detach/delete, status, trace. Owner: P2-C.

The P2 spine registers this router in app.py; P2-C fills it. Session-scoped: a document outside the session's scope
is `404 not_found`. Upload: multipart `file`, <= api.max_upload_bytes, `%PDF-` head (security.check_pdf_head),
<= ingest.max_pages; row + encrypted blob + `pipeline.enqueue_upload` in one transaction -> 202.
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["documents"])
