"""Fixtures for the retrieve integration tests (the running Postgres; synthetic text only).

- `db_settings` / `keys` / `pool`: the shared throwaway database with all migrations, a session-wide temp keystore.
- `corpus`: a small synthetic library (a statute twice in one Stand and once in another, a guidance text citing UStG,
  a decision with an Az. and Rn. leaves, an unsearchable and a not-ready document) plus a session with one upload and
  one attached statute. Every chunk text is a slice of its document text; leaves carry 1024-d unit vectors.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]
DIMS = 1024


@pytest.fixture(scope="session")
def migrated(pg):
    from footnote.db.migrate import migrate

    migrate(pg.conninfo, migrations_dir=ROOT / "db" / "migrations")
    return pg


@pytest.fixture(scope="session")
def shared_keystore(tmp_path_factory):
    return tmp_path_factory.mktemp("retrieve-keystore") / "keys.sqlite"


@pytest.fixture
def db_settings(migrated, pg_settings, make_settings, tmp_path, shared_keystore):
    from footnote.crypto.keys import reset_key_manager
    from footnote.db.pool import close_pool

    sec = pg_settings.secrets
    env = {
        "POSTGRES_USER": sec.postgres_user or "",
        "POSTGRES_PASSWORD": sec.postgres_password.get_secret_value() if sec.postgres_password else "",
        "POSTGRES_DB": migrated.dbname,
    }
    overrides = {
        "db": {"database": migrated.dbname, "pool_min": 1, "pool_max": 4},
        "paths": {
            "blobs_dir": str(tmp_path / "blobs"),
            "runs_dir": str(tmp_path / "runs"),
            "shm_dir": str(tmp_path / "shm"),
            "atlas_dir": str(tmp_path / "atlas"),
        },
        "crypto": {"keystore_path": str(shared_keystore)},
    }
    (tmp_path / "shm").mkdir()
    close_pool()
    reset_key_manager()
    settings = make_settings(overrides, env=env)
    yield settings
    close_pool()
    reset_key_manager()


@pytest.fixture
def keys(db_settings):
    from footnote.crypto.keys import get_key_manager

    return get_key_manager()


@pytest.fixture
def pool(db_settings):
    from footnote.db.pool import get_pool

    return get_pool()


# --- synthetic documents ---------------------------------------------------------------------------

STATUTE = [  # (section, heading, [(para, text)])
    (
        "573c",
        "§ 573c Fristen der ordentlichen Kündigung",
        [
            (
                "1",
                (
                    "(1) Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten "
                    "Monats zulässig. Die Kündigungsfrist für den Vermieter verlängert sich nach fünf und acht Jahren "
                    "seit der Überlassung des Wohnraums um jeweils drei Monate."
                ),
            ),
            (
                "2",
                (
                    "(2) Bei Wohnraum, der nur zum vorübergehenden Gebrauch vermietet worden ist, kann eine kürzere "
                    "Kündigungsfrist vereinbart werden."
                ),
            ),
        ],
    ),
    (
        "535",
        "§ 535 Inhalt und Hauptpflichten des Mietvertrags",
        [
            (
                "1",
                (
                    "(1) Durch den Mietvertrag wird der Vermieter verpflichtet, dem Mieter den Gebrauch der Mietsache "
                    "während der Mietzeit zu gewähren. Der Mieter ist verpflichtet, die vereinbarte Miete zu entrichten."
                ),
            )
        ],
    ),
]
GUIDANCE = [
    (
        None,
        "1. Gutschriften",
        [
            (
                None,
                (
                    "Eine Gutschrift ist eine Rechnung, die vom Leistungsempfänger ausgestellt wird (§ 14 Abs. 2 Satz 2 "
                    "UStG). Sie muss als Gutschrift bezeichnet werden."
                ),
            ),
            (None, "Die Steuerschuld entsteht mit Ablauf des Voranmeldungszeitraums (§ 13 UStG)."),
        ],
    )
]
DECISION = [
    (
        None,
        "Gründe",
        [
            ("1", "1 Die Klägerin begehrt die Rückzahlung der Mietkaution nach Ende des Mietverhältnisses."),
            (
                "2",
                "2 Der Vermieter darf die Kaution nur mit fälligen Forderungen aus dem Mietverhältnis verrechnen.",
            ),
            ("3", "3 Die Revision hat keinen Erfolg."),
        ],
    )
]
UPLOAD = [
    (
        None,
        "§ 4 Kaution",
        [(None, "Der Mieter zahlt eine Kaution von drei Monatsmieten auf ein Treuhandkonto des Vermieters.")],
    )
]


@dataclass
class Doc:
    id: uuid.UUID
    text: str
    leaves: list[int] = field(default_factory=list)  # leaf ordinals
    parents: list[int] = field(default_factory=list)


def unit(rng: np.random.Generator) -> np.ndarray:
    v = rng.normal(size=DIMS)
    return (v / np.linalg.norm(v)).astype(np.float32)


def build_chunks(blocks, *, law: str | None, kind_leaf: str, seed: int, ref_laws=(), rn: bool = False):
    """(doc text, [ChunkIn]): parent per block (heading + paras), a leaf per para; text = doc[start:end]."""
    from footnote.db.repos.chunks import ChunkIn

    rng = np.random.default_rng(seed)
    text, rows, ordinal = "", [], 0
    for section, heading, paras in blocks:
        p_start = len(text)
        text += heading + "\n"
        leaf_rows = []
        for para, body in paras:
            a = len(text)
            text += body
            b = len(text)
            text += "\n"
            leaf_rows.append((para, a, b))
        p_end = len(text) - 1
        parent_ord = ordinal
        rows.append(
            ChunkIn(
                ordinal=parent_ord,
                level="parent",
                kind="law_section" if law else "section_parent",
                text=text[p_start:p_end],
                page_start=1,
                page_end=1,
                char_start=p_start,
                char_end=p_end,
                tokens=len(text[p_start:p_end].split()) * 2,
                anchor_law=law if section else None,
                anchor_section=section,
                anchor_label=f"§ {section} {law}" if section and law else None,
                ref_laws=tuple(ref_laws),
            )
        )
        ordinal += 1
        for para, a, b in leaf_rows:
            rows.append(
                ChunkIn(
                    ordinal=ordinal,
                    level="leaf",
                    kind="rn" if rn else kind_leaf,
                    text=text[a:b],
                    page_start=1,
                    page_end=1,
                    char_start=a,
                    char_end=b,
                    tokens=len(text[a:b].split()) * 2,
                    parent_ordinal=parent_ord,
                    trail=heading,
                    anchor_law=law if section else None,
                    anchor_section=section,
                    anchor_para=None if rn else para,
                    anchor_rn=para if rn else None,
                    anchor_label=(
                        f"§ {section} Abs. {para} {law}"
                        if section and law
                        else (f"Rn. {para}" if rn else None)
                    ),
                    ref_laws=tuple(ref_laws),
                    embedding=unit(rng),
                )
            )
            ordinal += 1
    return text, rows


def insert_library(
    conn,
    keys,
    blocks,
    *,
    name,
    law=None,
    stand=None,
    ref_laws=(),
    rn=False,
    case_no=None,
    status="ready",
    searchable=True,
    language="de",
    seed=0,
) -> Doc:
    from footnote.db.repos import chunks, documents

    d = documents.insert_library(
        conn,
        keys=keys,
        file_bytes=os.urandom(32),
        name=name,
        title=f"Titel {name}",
        language=language,
        law_abbr=law,
        stand=stand,
        case_no=case_no,
    )
    text, rows = build_chunks(blocks, law=law, kind_leaf="law_para", seed=seed, ref_laws=ref_laws, rn=rn)
    chunks.insert_many(conn, dek=keys.dek(d.key_id), document_id=d.id, rows=rows)
    documents.set_metadata(conn, d.id, keys=keys, searchable=searchable, fingerprint=uuid.uuid4().hex)
    documents.set_status(conn, d.id, status)
    return Doc(
        d.id,
        text,
        [r.ordinal for r in rows if r.level == "leaf"],
        [r.ordinal for r in rows if r.level == "parent"],
    )


@dataclass
class Corpus:
    bgb: Doc
    bgb_copy: Doc
    bgb_old: Doc
    guidance: Doc
    decision: Doc
    unsearchable: Doc
    not_ready: Doc
    session_id: uuid.UUID
    upload: Doc

    @property
    def library_ids(self) -> list[uuid.UUID]:
        return sorted([self.bgb.id, self.bgb_copy.id, self.bgb_old.id, self.guidance.id, self.decision.id])


@pytest.fixture
def corpus(pool, keys) -> Corpus:
    from footnote.db.repos import chunks, documents, sessions

    with pool.connection() as conn:
        # Library rows left by other test packages were sealed under their own keystores: a library-wide BM25
        # build would fail to open them. This package's tests only need their own corpus.
        conn.execute("DELETE FROM documents WHERE scope = 'library'")
        bgb = insert_library(conn, keys, STATUTE, name="bgb.pdf", law="BGB", stand="2025-01-01", seed=1)
        bgb_copy = insert_library(conn, keys, STATUTE, name="bgb2.pdf", law="BGB", stand="2025-01-01", seed=2)
        bgb_old = insert_library(
            conn, keys, STATUTE, name="bgb_alt.pdf", law="BGB", stand="2019-01-01", seed=3
        )
        guidance = insert_library(conn, keys, GUIDANCE, name="ust.pdf", ref_laws=("USTG",), seed=4)
        decision = insert_library(
            conn, keys, DECISION, name="urteil.pdf", rn=True, case_no="IX ZR 123/22", seed=5
        )
        unsearchable = insert_library(conn, keys, GUIDANCE, name="scan.pdf", searchable=False, seed=6)
        not_ready = insert_library(conn, keys, GUIDANCE, name="queued.pdf", status="processing", seed=7)
        s = sessions.create(conn, keys=keys, title="Akte")
        documents.attach(conn, s.id, bgb.id)
        up = documents.insert_upload(
            conn, keys=keys, session_id=s.id, file_bytes=os.urandom(32), name="vertrag.pdf"
        )
        text, rows = build_chunks(UPLOAD, law=None, kind_leaf="clause", seed=8, ref_laws=("BGB",))
        chunks.insert_many(conn, dek=keys.dek(s.key_id), document_id=up.id, rows=rows)
        documents.set_metadata(conn, up.id, keys=keys, searchable=True, fingerprint="f1")
        documents.set_status(conn, up.id, "ready")
        upload = Doc(up.id, text, [r.ordinal for r in rows if r.level == "leaf"], [0])
    return Corpus(bgb, bgb_copy, bgb_old, guidance, decision, unsearchable, not_ready, s.id, upload)
