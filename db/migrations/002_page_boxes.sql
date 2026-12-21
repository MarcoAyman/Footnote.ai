-- 002_page_boxes: word boxes per page for quote boxes (Q8, /pages/{n}/meta), written by the ingest store (I8).
--
-- boxes_enc = AES-256-GCM of canonical JSON [[start, end, x0, y0, x1, y1], ...]: start/end are page-local offsets
-- into the decrypted page text, boxes in PDF points with a top-left origin. AAD (pages, boxes_enc, document_id,
-- page); DEK = the document's key. NULL for skip-lane pages and rows written before this migration.
ALTER TABLE pages ADD COLUMN boxes_enc bytea NULL;
