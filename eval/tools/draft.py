"""Draft the de_v1 test set with a third-family drafter (plan 10.2 steps 1-4, 7.4).

Subcommands (all outputs git-ignored under eval/private/de_v1/):

- `tasks`: sample gold pages from the frame (stratified by family and type, seed 20261221) and write
  `tasks.jsonl`. U1/U2/U3 seeds are the builder's (listed below); the drafter only phrases them.
- `run`: send each task to the drafter (local Ollama, native /api/chat with a JSON schema), append the raw reply
  to `drafts_raw.jsonl`. Resumable: finished task ids are skipped. Sequential (one local model at a time).
- `check`: turn replies into private items, locate each quote on its page (canonical offsets), run the schema and
  code checks, write `checked.jsonl` and print the pass rate.
- `apply-review`: apply the builder's review decisions (`review.yaml`: keep / fix / drop, alt_gold) and re-run
  the checks, writing `reviewed.jsonl`.

No Footnote imports. The drafter is the local `gemma4:12b-it-qat-32k` because no third-family model in the NVIDIA
catalogue answered at P3 start (eval/LABELLING.md).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

from eval.tools import anchor_regex, baseline_bm25, items
from eval.tools import text as T

SEED = 20261221
OUT = T.PRIVATE / "de_v1"
TASKS = OUT / "tasks.jsonl"
RAW = OUT / "drafts_raw.jsonl"
CHECKED = OUT / "checked.jsonl"
REVIEW = OUT / "review.yaml"
REVIEWED = OUT / "reviewed.jsonl"
PROMPTS = T.ROOT / "config" / "prompts" / "draft.yaml"

DRAFTER = {
    "provider": "ollama",
    "model": "gemma4:12b-it-qat-32k",
    "url": "http://127.0.0.1:11434",
    "options": {"temperature": 0, "seed": 7, "num_predict": 1200},
    "think": False,
    "timeout_s": 300,
}
MAX_TEXT_CHARS = 9000
SCAN_DOCS = frozenset({"B18", "B32", "B33"})  # digitised historic scans with OCR layers: out of the frame

LAW = {
    "A01": "BGB",
    "A03": "AO",
    "A04": "EStG",
    "A06": "GmbHG",
    "A07": "KSchG",
    "A10": "RDG",
    "A12": "StBVV",
    "A14": "BGB",
    "A15": "HGB",
    "A16": "DSGVO",
    "A17": "KI-VO",
    "A18": "MwStSystRL",
    "B02": "UStAE",
}
STATUTE_DE = {"A01", "A03", "A04", "A06", "A07", "A10", "A12"}
STATUTE_EN = {"A14", "A15"}
EU = {"A16", "A17", "A18"}
COURTS = {f"A{n:02d}" for n in (2, 5, 8, 9, 11, 19, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31)}
MARGIN_RN = {"B03", "B06", "B07"}

# Draft allocation: type -> {doc_id: number of tasks}. Builder decision (LABELLING.md), about 1.3x the final count.
ALLOC: dict[str, dict[str, int]] = {
    "A1": {
        "A01": 6, "A03": 4, "A04": 4, "A06": 2, "A07": 2, "A10": 1, "A12": 1,
        "A16": 3, "A17": 3, "A18": 2,
        "A02": 1, "A05": 1, "A08": 1, "A11": 1, "A22": 1, "A23": 2, "A24": 1, "A25": 1, "A26": 1, "A28": 1, "A29": 1,
        "B02": 2, "B03": 1, "B06": 1,
    },
    "A2": {
        "A01": 4, "A03": 2, "A04": 3, "A06": 1, "A07": 1, "A10": 1, "A16": 3, "A17": 3, "A18": 1,
        "A09": 1, "A30": 1, "A31": 1, "A19": 1, "A23": 1, "A24": 1, "A26": 1, "A27": 1, "A28": 2, "A29": 1,
        "A32": 1, "A33": 1,
        "B01": 1, "B02": 4, "B03": 2, "B04": 1, "B06": 1, "B07": 1, "B10": 2, "B19": 2, "B20": 1, "B21": 1,
        "B22": 1, "B23": 1, "B35": 1,
        "C01": 3, "C05": 3, "C10": 2, "C11": 2, "C13": 1, "C24": 2, "C26": 1, "C06": 1, "C07": 1, "C21": 1,
    },
    "A3": {
        "B08": 4, "B16": 3, "B17": 2, "B09": 2, "B30": 2, "B24": 2, "B25": 1, "B26": 1, "B27": 2,
        "C10": 3, "C13": 2, "B11": 1, "B12": 1, "C26": 1, "B10": 1,
    },
    "A4": {
        "C02": 2, "C03": 2, "C04": 2, "C09": 2, "C11": 1, "C12": 3, "C16": 2, "C17": 2, "C18": 2, "C19": 3,
        "C23": 1, "C27": 1, "C28": 1, "C29": 2,
    },
    "A6_en": {
        "A14": 3, "A15": 3, "B05": 2, "B31": 2, "B34": 1, "C14": 1, "C15": 1, "C22": 1,
        "A01": 2, "A07": 1, "A16": 1, "A04": 1, "A17": 1, "C10": 1, "A03": 1,
    },
    "A6_de": {"B24": 1, "B05": 1, "C22": 1, "C30": 1},
}  # fmt: skip

# Multi-hop (type A2): two passages, located by unit heading or by page.
MULTI_HOP = [
    (("A01", "§", "573"), ("A01", "§", "573c")),
    (("A07", "§", "1"), ("A07", "§", "4")),
    (("A03", "§", "169"), ("A03", "§", "170")),
    (("A16", "Art.", "28"), ("C24", "page", 1)),
    (("A04", "§", "9"), ("B01", "page", 1)),
    (("C10", "page", 6), ("C01", "page", 10)),
    (("A06", "§", "5"), ("C23", "page", 1)),
    (("A17", "Art.", "5"), ("A17", "Art.", "99")),
    (("A10", "§", "2"), ("A10", "§", "5")),
    (("A18", "Art.", "2"), ("A18", "Art.", "9")),
]

# Version traps (A5, test split only): new version (gold) and old version (shown to the drafter as ALTE FASSUNG).
A5_TASKS = [
    ("de", ("A01", "§", "705"), ("A14", "Section", "705")),
    ("en", ("A01", "§", "312k"), ("A14", "Section", "312k")),
    ("de", ("A01", "§", "707"), ("A14", "Section", "707")),
    ("en", ("A01", "§", "721"), ("A14", "Section", "721")),
    ("de", ("A01", "§", "712"), ("A14", "Section", "712")),
    ("de", ("B07", "page", 2), ("B06", "Rn.", "15")),
    ("de", ("B07", "page", 3), ("B06", "Rn.", "159")),
    ("de", ("B07", "page", 3), ("B06", "Rn.", "136")),
    ("de", ("B07", "page", 4), ("B06", "Rn.", "169")),
]

# U1: laws with zero pdftotext hits (abbreviation, word-bounded, and full name) across all 100 PDFs (checked by
# `check-u`).
U1_LAWS = [
    ("MiLoG", "Mindestlohngesetz"),
    ("BUrlG", "Bundesurlaubsgesetz"),
    ("ArbZG", "Arbeitszeitgesetz"),
    ("NachwG", "Nachweisgesetz"),
    ("JArbSchG", "Jugendarbeitsschutzgesetz"),
    ("PflegeZG", "Pflegezeitgesetz"),
    ("ArbSchG", "Arbeitsschutzgesetz"),
    ("UWG", "Gesetz gegen den unlauteren Wettbewerb"),
    ("MarkenG", "Markengesetz"),
    ("GNotKG", "Gerichts- und Notarkostengesetz"),
    ("PartGG", "Partnerschaftsgesellschaftsgesetz"),
    ("ErbbauRG", "Erbbaurechtsgesetz"),
    ("LadSchlG", "Ladenschlussgesetz"),
    ("TTDSG", "Telekommunikation-Telemedien-Datenschutz-Gesetz"),
    ("ProdSG", "Produktsicherheitsgesetz"),
    ("VerpackG", "Verpackungsgesetz"),
    ("StVG", "Straßenverkehrsgesetz"),
    ("SGG", "Sozialgerichtsgesetz"),
]

# U2: in-domain topics the library does not answer (cited-but-not-held laws included). Checked after drafting by
# grep and a top-20 review on the BM25 baseline.
U2_SEEDS = [
    "Freibetrag eines Enkels bei der Erbschaftsteuer (ErbStG)",
    "Grunderwerbsteuersatz in Nordrhein-Westfalen",
    "Pfändungsfreigrenze für Arbeitseinkommen nach der ZPO (konkreter Betrag)",
    "Zahl der Betriebsratsmitglieder in einem Betrieb mit 250 Arbeitnehmern (BetrVG)",
    "Mindesthebesatz der Gewerbesteuer (GewStG)",
    "Kirchensteuersatz in Bayern",
    "Beitragssatz der gesetzlichen Pflegeversicherung für Kinderlose",
    "Höhe des Bürgergeld-Regelsatzes für Alleinstehende",
    "Höchstsatz des BAföG für Studierende mit eigener Wohnung",
    "Pflicht zur Benennung eines Datenschutzbeauftragten ab einer bestimmten Personenzahl (BDSG)",
    "Notarkosten für die Beurkundung eines Grundstückskaufvertrags über 300.000 Euro",
    "Mietspiegel Hamburg 2025: Nettokaltmiete für eine 60-m²-Altbauwohnung",
    "Entschädigung bei Flugverspätung nach der Fluggastrechteverordnung",
    "Elterngeld: Höhe des Basiselterngeldes bei 2.000 Euro Nettoeinkommen",
    "Kurzarbeitergeld: Leistungssatz für Arbeitnehmer mit Kind",
    "Steuerliche Behandlung von Kryptowährungen beim Staking",
    "Grundsteuer-Hebesatz der Stadt Köln",
    "Strafbarkeit des Vorenthaltens von Sozialversicherungsbeiträgen (StGB) und Strafrahmen",
    "Insolvenzantragspflicht: Frist bei Überschuldung (InsO), Anzahl Wochen",
    "Mindestversicherungssumme der Berufshaftpflichtversicherung für Steuerberater",
    "Mutterschutzfrist nach der Entbindung in Wochen",
    "Kfz-Steuerbefreiung für Elektrofahrzeuge: Enddatum",
    "Umsatzsteuer auf Leistungen von Heilpraktikern: Voraussetzungen der Steuerbefreiung nach dem UStG im Wortlaut",
    "Beitragsbemessungsgrenze der Rentenversicherung West 2027",
    "Wohngeld: Höchstbetrag der zu berücksichtigenden Miete in Mietstufe IV",
    "Gebühr der Stadt Bielefeld für eine Gewerbeanmeldung",
    "Tarifvertrag öffentlicher Dienst: Entgeltgruppe E 13 Stufe 3",
    "Abmahnkosten bei Urheberrechtsverletzungen im Filesharing",
]

# U3: units or rows that do not exist (out-of-range figures). Checked: the unit occurs nowhere in the document.
U3_SEEDS = [
    ("A01", "§", "2400", "§ 2400 BGB"),
    ("A16", "Art.", "120", "Art. 120 DSGVO"),
    ("A07", "§", "30", "§ 30 KSchG"),
    ("A03", "§", "450", "§ 450 AO"),
    ("A17", "Art.", "130", "Art. 130 der KI-Verordnung (EU) 2024/1689"),
    ("A06", "§", "95", "§ 95 GmbHG"),
    ("A10", "§", "40", "§ 40 RDG"),
    (
        "B16",
        "text",
        "Steuerklasse VII",
        "die Spalte Steuerklasse VII der Allgemeinen Monatslohnsteuertabelle 2024",
    ),
    ("A12", "§", "60", "§ 60 StBVV"),
]


# ----------------------------------------------------------------------------------------------- frame


def files_by_id() -> dict[str, str]:
    return {r["doc_id"]: f for f, r in T.manifest().items()}


def in_frame_doc(doc: str) -> bool:
    row = T.manifest()[files_by_id()[doc]]
    return (
        doc not in T.EXCLUDED_DOCS
        and doc not in SCAN_DOCS
        and row["searchable"].strip() == "yes"
        and row["text_layer"].strip() != "no"
    )


_TOC_WORDS = re.compile(r"Inhaltsübersicht|Inhaltsverzeichnis|Table of Contents|\bContents\b|Gliederung")


def is_toc(raw: str) -> bool:
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if not lines:
        return True
    if _TOC_WORDS.search(raw[:400]):
        return True
    headish = sum(1 for ln in lines if re.match(r"^(§|Artikel|Section|\d+(\.\d+)+\.?\s)", ln))
    leaders = sum(1 for ln in lines if re.search(r"\.{5,}|…{2,}", ln))
    return headish / len(lines) > 0.5 or leaders / len(lines) > 0.2


def numeric_share(raw: str) -> float:
    toks = re.findall(r"[^\W_]+", raw)
    return sum(1 for t in toks if any(c.isdigit() for c in t)) / max(len(toks), 1)


# A statute heading line: "§ 169 Festsetzungsfrist" (not "§ 169 Absatz 1 Satz 3 gilt sinngemäß.").
HEADING_DE = r"(?m)^§\s*{u}\s+(?!Abs\b|Abs\.|Absatz|Satz|Nr\.|und\b|bis\b|gilt\b)[^\n]*[^.\n\s]\s*$"


def unit_blocks(doc: str, raw: str) -> list[tuple[str, int]]:
    """Anchor candidates on a page with the number of words of their text on this page."""
    if doc in STATUTE_DE:
        pat, fmt = HEADING_DE.format(u=r"(\d+[a-z]?)"), "§ {u} " + LAW[doc]
    elif doc in STATUTE_EN:
        pat, fmt = r"(?m)^Section\s+(\d+[a-z]?)\s*$", "Section {u}"
    elif doc in EU:
        pat, fmt = r"(?m)^Artikel\s+(\d+)\s*$", "Art. {u} " + LAW[doc]
    elif doc == "B02":
        pat, fmt = r"(?m)^(\d+[a-z]?\.\d+[a-z]?(?:\.\d+)?)\.\s+\S", "Abschnitt {u} UStAE"
    elif doc in MARGIN_RN:
        pat, fmt = r"(?m)^(\d{1,3})\s*$", "Rn. {u}"
    else:
        return []
    ms = list(re.finditer(pat, raw))
    out = []
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(raw)
        out.append((fmt.format(u=m.group(1)), T.word_count(raw[m.end() : end])))
    return out


def frame_pages(doc: str, kind: str) -> list[int]:
    file = files_by_id()[doc]
    out = []
    for p, raw in enumerate(T.pages(file), 1):
        if is_toc(raw):
            continue
        wc = T.word_count(raw)
        if kind == "A3":
            if wc >= 30 and numeric_share(raw) >= 0.15:
                out.append(p)
        elif wc >= 80:
            if kind == "A1" and doc not in COURTS and not any(n >= 25 for _, n in unit_blocks(doc, raw)):
                continue
            if kind == "A1" and doc in COURTS and not re.search(r"(?m)^\d{1,3}\s*$", raw):
                continue
            out.append(p)
    return out


def find_unit_page(doc: str, kind: str, unit: str | int) -> int:
    """Page of a unit heading (§, Art., Section, Rn. margin number) or an explicit page."""
    if kind == "page":
        return int(unit)
    file = files_by_id()[doc]
    pats = {
        "§": HEADING_DE.format(u=re.escape(str(unit))),
        "Art.": rf"(?m)^Artikel\s+{re.escape(str(unit))}\s*$",
        "Section": rf"(?m)^Section\s+{re.escape(str(unit))}\s*$",
        "Rn.": rf"(?m)^{re.escape(str(unit))}\s*$",
    }
    r = re.compile(pats[kind])
    head_de = HEADING_DE.format(u=r"\d+[a-z]?").removeprefix("(?m)")
    any_head = re.compile(r"(?m)" + head_de + r"|^Artikel\s+\d+\s*$|^Section\s+\d+[a-z]?\s*$")

    def has_body(raw: str) -> bool:
        m = r.search(raw)
        if not m or is_toc(raw):
            return False
        nxt = any_head.search(raw, m.end()) if kind != "Rn." else None
        return T.word_count(raw[m.end() : nxt.start() if nxt else len(raw)]) >= 15

    hits = [p for p, raw in enumerate(T.pages(file), 1) if has_body(raw)]
    if not hits:
        raise LookupError(f"{doc} {kind} {unit} not found")
    return hits[0]


def court_az(doc: str) -> str:
    file = files_by_id()[doc]
    for p in T.pages(file)[:2]:
        for a in anchor_regex.find_all(p):
            if a.kind == "Az.":
                return a.unit
    return T.manifest()[file]["title"]


# ----------------------------------------------------------------------------------------------- tasks


# Round 2, drafted after the builder review of round 1: A3 ended one item short of its 20, so six more table pages
# are drafted from documents whose tables verified cleanly in round 1 (C13 and C26 have no unused frame pages left).
# Same frame rule, own salt; ids continue the A3 numbering and pages used in round 1 are skipped.
SUPPLEMENT = {
    "A3": {"C10": 2, "B30": 1, "B25": 1, "B16": 1, "B17": 1},
}


def supplement_tasks(existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tasks for the SUPPLEMENT round, computed from the deterministic round-1 task list (idempotent)."""
    by_id = files_by_id()
    used = {(t["file"], t["page"]) for t in existing if t.get("file")}
    used |= {(t["file_b"], t["page_b"]) for t in existing if t.get("file_b")}
    counters: dict[str, int] = {}
    for t in existing:
        counters[t["type"]] = max(counters.get(t["type"], 0), int(t["id"].rsplit("-", 1)[1]))
    out = []
    for typ, alloc in SUPPLEMENT.items():
        for doc, n in alloc.items():
            cands = [p for p in frame_pages(doc, typ) if (by_id[doc], p) not in used]
            rng = random.Random(f"{SEED}:supplement:{typ}:{doc}")
            for p in sorted(rng.sample(cands, min(n, len(cands)))):
                counters[typ] = counters.get(typ, 0) + 1
                used.add((by_id[doc], p))
                mode = "layout" if typ == "A3" else "raw"
                out.append(_task(f"de1-{typ}-{counters[typ]:03d}", typ, typ, "de", by_id[doc], p, mode=mode))
    return out


def build_tasks() -> list[dict[str, Any]]:
    by_id = files_by_id()
    used: set[tuple[str, int]] = set()
    tasks: list[dict[str, Any]] = []
    counters: dict[str, int] = {}

    def new_id(typ: str) -> str:
        counters[typ] = counters.get(typ, 0) + 1
        return f"de1-{typ}-{counters[typ]:03d}"

    def pick(doc: str, kind: str, n: int, salt: str) -> list[int]:
        if not in_frame_doc(doc):
            raise ValueError(f"{doc} is outside the frame")
        cands = [p for p in frame_pages(doc, kind) if (by_id[doc], p) not in used]
        rng = random.Random(f"{SEED}:{salt}:{doc}")
        got = sorted(rng.sample(cands, min(n, len(cands))))
        used.update((by_id[doc], p) for p in got)
        return got

    for doc, n in ALLOC["A1"].items():
        for p in pick(doc, "A1", n, "A1"):
            raw = T.page_text(by_id[doc], p)
            if doc in COURTS:
                tasks.append(_task(new_id("A1"), "A1", "A1_court", "de", by_id[doc], p, hint=court_az(doc)))
            else:
                blocks = [u for u, w in unit_blocks(doc, raw) if w >= 25]
                hint = random.Random(f"{SEED}:hint:{doc}:{p}").choice(blocks)
                tasks.append(_task(new_id("A1"), "A1", "A1", "de", by_id[doc], p, hint=hint))
    for doc, n in ALLOC["A2"].items():
        for p in pick(doc, "A2", n, "A2"):
            tasks.append(_task(new_id("A2"), "A2", "A2", "de", by_id[doc], p))
    for a, b in MULTI_HOP:
        pa, pb = find_unit_page(*a), find_unit_page(*b)
        t = _task(new_id("A2"), "A2", "MH", "de", by_id[a[0]], pa)
        t.update({"file_b": by_id[b[0]], "page_b": pb, "units": [list(map(str, a)), list(map(str, b))]})
        used.update({(by_id[a[0]], pa), (by_id[b[0]], pb)})
        tasks.append(t)
    for doc, n in ALLOC["A3"].items():
        for p in pick(doc, "A3", n, "A3"):
            tasks.append(_task(new_id("A3"), "A3", "A3", "de", by_id[doc], p, mode="layout"))
    for doc, n in ALLOC["A4"].items():
        for p in pick(doc, "A4", n, "A4"):
            tasks.append(_task(new_id("A4"), "A4", "A4", "de", by_id[doc], p))
    for lang, new, old in A5_TASKS:
        pn, po = find_unit_page(*new), find_unit_page(*old)
        hint = f"{new[1]} {new[2]} BGB" if new[0] == "A01" else f"Rn. {old[2]} GoBD"
        t = _task(new_id("A5"), "A5", "A5", lang, by_id[new[0]], pn, hint=hint)
        t.update({"old_file": by_id[old[0]], "old_page": po, "unit": list(map(str, new))})
        tasks.append(t)
    for sub, lang in (("A6_en", "en"), ("A6_de", "de")):
        for doc, n in ALLOC[sub].items():
            for p in pick(doc, "A2", n, sub):
                tasks.append(_task(new_id("A6"), "A6", sub, lang, by_id[doc], p))
    for abbr, name in U1_LAWS:
        t = _task(new_id("U1"), "U1", "U1", "de", None, None, seed=f"dem {name} ({abbr})")
        t["law"] = abbr
        tasks.append(t)
    for s in U2_SEEDS:
        tasks.append(_task(new_id("U2"), "U2", "U2", "de", None, None, seed=s))
    for doc, kind, unit, label in U3_SEEDS:
        t = _task(new_id("U3"), "U3", "U3", "de", by_id[doc], None, seed=label)
        t["absent_unit"] = [doc, kind, unit]
        tasks.append(t)
    return tasks


def _task(tid, typ, sub, lang, file, page, hint="", mode="raw", seed="") -> dict[str, Any]:
    return {
        "id": tid,
        "type": typ,
        "subtype": sub,
        "language": lang,
        "file": file,
        "page": page,
        "mode": mode,
        "anchor_hint": hint,
        "seed": seed,
    }


# ----------------------------------------------------------------------------------------------- drafting


def prompt_text(file: str, page: int, mode: str) -> str:
    raw = T.page_text(file, page, mode)
    raw = raw.translate({0x00AD: None})
    lines = [re.sub(r"[ \t]+", " ", ln).strip() if mode == "raw" else ln.rstrip() for ln in raw.splitlines()]
    return "\n".join(ln for ln in lines if ln.strip())[:MAX_TEXT_CHARS]


def build_messages(task: dict[str, Any], prompts: dict[str, Any]) -> list[dict[str, str]]:
    sub = task["subtype"]
    instr = prompts["types"][sub].format(anchor_hint=task.get("anchor_hint", ""), seed=task.get("seed", ""))
    title, page, text, extra = "-", "-", "(kein Text)", ""
    if task.get("file"):
        title = T.manifest()[task["file"]]["title"]
    if task.get("page"):
        page = str(task["page"])
        text = prompt_text(task["file"], task["page"], task["mode"])
    if sub == "MH":
        text = (
            "[A]\n"
            + text
            + "\n\n[B] ("
            + T.manifest()[task["file_b"]]["title"]
            + f", Seite {task['page_b']})\n"
        )
        text += prompt_text(task["file_b"], task["page_b"], "raw")
    if sub == "A5":
        extra = (
            "ALTE FASSUNG ("
            + T.manifest()[task["old_file"]]["title"]
            + f", Seite {task['old_page']}):\n<<<\n"
        )
        extra += prompt_text(task["old_file"], task["old_page"], "raw")[:4000] + "\n>>>\nNEUE FASSUNG:"
    if sub in {"A1", "A1_court"} and task.get("anchor_hint"):
        extra = f"FUNDSTELLE: {task['anchor_hint']}"
    user = prompts["user"].format(type_instruction=instr, title=title, page=page, text=text, extra=extra)
    return [{"role": "system", "content": prompts["system"]}, {"role": "user", "content": user}]


def schema_for(sub: str) -> dict[str, Any]:
    props = {k: {"type": "string"} for k in ("question", "reference_answer", "quote", "anchor")}
    req = ["question", "reference_answer", "quote", "anchor"]
    if sub == "MH":
        props["quote_b"] = {"type": "string"}
        req.append("quote_b")
    if sub.startswith("U"):
        props["why_unanswerable"] = {"type": "string"}
        req.append("why_unanswerable")
    return {"type": "object", "properties": props, "required": req}


def model_digest(client: httpx.Client) -> str:
    tags = client.get(f"{DRAFTER['url']}/api/tags").json()["models"]
    return next(m["digest"] for m in tags if m["name"] == DRAFTER["model"])


def run(limit: int | None = None) -> None:
    prompts = yaml.safe_load(PROMPTS.read_text(encoding="utf-8"))
    tasks = [json.loads(ln) for ln in TASKS.read_text(encoding="utf-8").splitlines() if ln.strip()]
    done = set()
    if RAW.exists():
        done = {json.loads(ln)["id"] for ln in RAW.read_text(encoding="utf-8").splitlines() if ln.strip()}
    todo = [t for t in tasks if t["id"] not in done][: limit or None]
    print(f"drafting {len(todo)} of {len(tasks)} tasks", flush=True)
    with httpx.Client(timeout=DRAFTER["timeout_s"]) as client, RAW.open("a", encoding="utf-8") as out:
        digest = model_digest(client)
        t_all = time.time()
        for n, task in enumerate(todo, 1):
            msgs = build_messages(task, prompts)
            body = {
                "model": DRAFTER["model"],
                "messages": msgs,
                "format": schema_for(task["subtype"]),
                "stream": False,
                "think": DRAFTER["think"],
                "options": DRAFTER["options"],
                "keep_alive": "15m",
            }
            rec: dict[str, Any] = {"id": task["id"], "model": DRAFTER["model"], "digest": digest}
            rec["prompt_sha256"] = hashlib.sha256(json.dumps(msgs, ensure_ascii=False).encode()).hexdigest()
            t0 = time.time()
            for attempt in range(3):
                try:
                    r = client.post(f"{DRAFTER['url']}/api/chat", json=body)
                    r.raise_for_status()
                    content = r.json()["message"]["content"]
                    rec.update({"reply": content, "parsed": json.loads(content), "error": None})
                    break
                except (httpx.HTTPError, ValueError, KeyError) as e:
                    rec.update({"reply": None, "parsed": None, "error": f"{type(e).__name__}"})
                    time.sleep(2 * (attempt + 1))
            rec["seconds"] = round(time.time() - t0, 2)
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            if n % 10 == 0 or n == len(todo):
                print(f"{n}/{len(todo)} done, {time.time() - t_all:.0f}s", flush=True)


# ----------------------------------------------------------------------------------------------- checks


def drafted_by(digest: str) -> str:
    return f"ollama:{DRAFTER['model']}@{digest.removeprefix('sha256:')[:12]}"


def _fix_anchor(task: dict[str, Any], anchor: str, file: str, page: int) -> str:
    """Use the drafter's anchor when it matches the page, else the task hint; add the law for statutes."""
    doc = T.doc_id(file)
    hints = [anchor, task.get("anchor_hint", "")]
    if task["subtype"] == "A1_court":  # the question names the file number: a document-level anchor
        hints.append("Az. " + task.get("anchor_hint", ""))
    for cand in hints:
        cand = T.normalise(cand or "")
        if not cand:
            continue
        a = anchor_regex.parse(cand)
        if a is None:
            continue
        if a.kind in {"§", "Art."} and not a.law and doc in LAW:
            cand = f"{cand} {LAW[doc]}"
        if anchor_regex.check(cand, file, page):
            return cand
    return ""


def item_from_draft(task: dict[str, Any], rec: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    p = rec.get("parsed") or {}
    if not p:
        return None, [f"no reply ({rec.get('error')})"]
    family = T.doc_id(task["file"])[0] if task.get("file") else "-"
    item: dict[str, Any] = {
        "id": task["id"],
        "question": T.normalise(p.get("question", "")),
        "language": task["language"],
        "type": task["type"],
        "answerable": task["type"].startswith("A"),
        "group": "",
        "gold": [],
        "alt_gold": [],
        "reference_answer": T.normalise(p.get("reference_answer", "")) or None,
        "family": family,
        "drafted_by": drafted_by(rec["digest"]),
        "checked_by": ["code"],
        "subtype": task["subtype"],
    }
    errs: list[str] = []
    if task["type"].startswith("U"):
        item.update(
            {
                "reference_answer": None,
                "why_unanswerable": p.get("why_unanswerable", ""),
                "seed": task["seed"],
            }
        )
        if task.get("law"):
            item["law"] = task["law"]
        if task.get("absent_unit"):
            item["absent_unit"] = task["absent_unit"]
        return item, errs
    modes = ("layout", "raw") if task["mode"] == "layout" else ("raw", "layout")
    g = items.locate_gold(task["file"], task["page"], p.get("quote", ""), modes)
    if g is None:
        errs.append("quote not found verbatim on page")
    else:
        if task["type"] in {"A1", "A4", "A5"}:
            g["anchor"] = _fix_anchor(task, p.get("anchor", ""), task["file"], task["page"])
        item["gold"].append(g)
    if task["subtype"] == "MH":
        item["multi_hop"] = True
        g2 = items.locate_gold(task["file_b"], task["page_b"], p.get("quote_b", ""), ("raw", "layout"))
        if g2 is None:
            errs.append("quote_b not found verbatim on page")
        else:
            item["gold"].append(g2)
    if task["type"] == "A1" and item["gold"] and not item["gold"][0]["anchor"]:
        errs.append("anchor does not match page")
    if not errs:
        errs += items.validate(item, public=False)
        errs += items.code_check(item)
    return item, errs


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def check() -> None:
    tasks = {t["id"]: t for t in load_jsonl(TASKS)}
    recs = {r["id"]: r for r in load_jsonl(RAW)}
    out, n_ok, by_type = [], 0, {}
    for tid, task in tasks.items():
        if tid not in recs:
            continue
        item, errs = item_from_draft(task, recs[tid])
        ok = not errs
        n_ok += ok
        st = by_type.setdefault(task["type"], [0, 0])
        st[0] += ok
        st[1] += 1
        out.append({"id": tid, "ok": ok, "errors": errs, "item": item})
    with CHECKED.open("w", encoding="utf-8") as fh:
        for rec in out:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"code checks: {n_ok}/{len(out)} pass")
    for t in sorted(by_type):
        print(f"  {t}: {by_type[t][0]}/{by_type[t][1]}")


# ----------------------------------------------------------------------------------------------- review


_SQUASHED: dict[tuple[str, int], str] = {}


def auto_alt(item: dict[str, Any]) -> list[dict[str, Any]]:
    """alt_gold from verbatim copies of a gold quote on pages of other usable documents (twins, quoted rules)."""
    if not _SQUASHED:
        for f in baseline_bm25.searchable_files():
            if T.doc_id(f) not in T.EXCLUDED_DOCS:
                for p, txt in enumerate(T.pages(f), 1):
                    _SQUASHED[(f, p)] = T.squash(txt)
    have = {(g["file"], g["pages"][0]) for g in items.all_gold(item)}
    out = []
    for i, g in enumerate(item.get("gold") or []):
        key = T.squash(g["quote"])
        for (f, p), sq in _SQUASHED.items():
            if f != g["file"] and (f, p) not in have and key in sq:
                alt = items.locate_gold(f, p, g["quote"], ("raw",))
                if alt:
                    alt["alt_for"] = i
                    out.append(alt)
                    have.add((f, p))
    return out


def apply_review() -> None:
    """Apply review.yaml to checked.jsonl -> reviewed.jsonl (kept items only, code-checked again).

    review.yaml maps item id -> {action: keep|fix|drop, reason, question, quote, page, file, anchor,
    reference_answer, language, quote_b, page_b, alt_gold: [{file, page, quote, alt_for}]}.
    Items without an entry are not kept (every kept item was reviewed).
    """
    decisions = yaml.safe_load(REVIEW.read_text(encoding="utf-8")) or {}
    tasks = {t["id"]: t for t in load_jsonl(TASKS)}
    kept, dropped, failed = [], 0, []
    for rec in load_jsonl(CHECKED):
        d = decisions.get(rec["id"])
        if not d or d.get("action") == "drop":
            dropped += 1
            continue
        item = rec["item"]
        task = tasks[rec["id"]]
        for k in ("question", "reference_answer", "language", "why_unanswerable"):
            if k in d:
                item[k] = T.normalise(d[k]) if isinstance(d[k], str) else d[k]
        if "quote" in d or "page" in d or "file" in d:
            file = d.get("file", task["file"])
            page = d.get("page", item["gold"][0]["pages"][0] if item["gold"] else task["page"])
            quote = d.get("quote") or (item["gold"][0]["quote"] if item["gold"] else "")
            g = items.locate_gold(file, page, quote)
            if g is None:
                failed.append((rec["id"], "fixed quote not found"))
                continue
            if item["gold"]:
                g["anchor"] = item["gold"][0]["anchor"]
            elif task["type"] in {"A1", "A4", "A5"}:
                g["anchor"] = _fix_anchor(task, d.get("anchor", ""), file, page)
            item["gold"] = [g] + item["gold"][1:]
            item["family"] = T.doc_id(file)[0]
        if "quote_b" in d:
            g2 = items.locate_gold(
                d.get("file_b", task.get("file_b")), d.get("page_b", task.get("page_b")), d["quote_b"]
            )
            if g2 is None:
                failed.append((rec["id"], "fixed quote_b not found"))
                continue
            item["gold"] = item["gold"][:1] + [g2]
        if "anchor" in d and item["gold"]:
            item["gold"][0]["anchor"] = T.normalise(d["anchor"])
        item["alt_gold"] = []
        for a in d.get("alt_gold") or []:
            g = items.locate_gold(a["file"], a["page"], a["quote"])
            if g is None:
                failed.append((rec["id"], f"alt_gold {a['file']}:{a['page']} not found"))
                continue
            g["anchor"] = T.normalise(a.get("anchor", ""))
            g["alt_for"] = int(a.get("alt_for", 0))
            item["alt_gold"].append(g)
        if not d.get("no_auto_alt"):
            item["alt_gold"] += auto_alt(item)
        item["checked_by"] = ["code", "builder"]
        if d.get("spare"):
            item["spare"] = True
        errs = items.validate(item, public=False) + items.code_check(item)
        if errs:
            failed.append((rec["id"], "; ".join(errs)))
            continue
        item["review"] = {"action": d.get("action", "keep"), "reason": d.get("reason", "")}
        kept.append(item)
    with REVIEWED.open("w", encoding="utf-8") as fh:
        for it in kept:
            fh.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"reviewed: kept {len(kept)}, dropped {dropped}, failed {len(failed)}")
    for fid, why in failed:
        print(f"  {fid}: {why}")
    if failed:
        sys.exit(1)


def u1_hits(abbr: str, name: str) -> list[str]:
    """Documents (all 100 PDFs) whose pdftotext text contains the abbreviation (word-bounded) or the full name."""
    ra = re.compile(r"(?<![\wÄÖÜäöü])" + re.escape(abbr) + r"(?![\wÄÖÜäöü])")
    nm = T.squash(name)
    hits = []
    for f in sorted(T.manifest()):
        txt = "\n".join(T.pages(f))
        if ra.search(txt) or nm in T.squash(txt):
            hits.append(T.doc_id(f))
    return hits


def u3_absent(doc: str, kind: str, unit: str) -> bool:
    """True when the out-of-range unit (or text) occurs nowhere in the document."""
    file = files_by_id()[doc]
    if kind == "text":
        return not any(T.squash(unit) in T.squash(p) for p in T.pages(file))
    return not any(anchor_regex.matches_page(f"{kind} {unit}", p) for p in T.pages(file))


def check_u() -> None:
    """Unanswerable checks (plan 10.2 step 6): U1 grep over all 100 PDFs, U3 absent units, BM25 top-20 for U2/U3."""
    idx = baseline_bm25.corpus_index()
    out = {}
    for abbr, name in U1_LAWS:
        out[f"U1:{abbr}"] = {"hits": u1_hits(abbr, name)}
        print(f"U1 {abbr}: {len(out[f'U1:{abbr}']['hits'])} documents")
    for doc, kind, unit, _ in U3_SEEDS:
        ok = u3_absent(doc, kind, unit)
        out[f"U3:{doc}:{kind}:{unit}"] = {"absent": ok}
        print(f"U3 {doc} {kind} {unit}: {'absent' if ok else 'PRESENT'}")
    if CHECKED.exists():
        for rec in load_jsonl(CHECKED):
            it = rec["item"]
            if it and it["type"] in {"U2", "U3"}:
                out[it["id"]] = {"bm25_top20": [f"{f}:{p}" for f, p, _ in idx.search(it["question"], 20)]}
    (OUT / "u_checks.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tasks")
    sub.add_parser("supplement")
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int)
    sub.add_parser("check")
    sub.add_parser("apply-review")
    sub.add_parser("check-u")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.cmd == "tasks":
        ts = build_tasks()
        with TASKS.open("w", encoding="utf-8") as fh:
            for t in ts:
                fh.write(json.dumps(t, ensure_ascii=False) + "\n")
        counts: dict[str, int] = {}
        for t in ts:
            counts[t["type"]] = counts.get(t["type"], 0) + 1
        print(f"{len(ts)} tasks", counts)
    elif a.cmd == "supplement":
        have = {json.loads(ln)["id"] for ln in TASKS.read_text(encoding="utf-8").splitlines() if ln.strip()}
        new = [t for t in supplement_tasks(build_tasks()) if t["id"] not in have]
        with TASKS.open("a", encoding="utf-8") as fh:
            for t in new:
                fh.write(json.dumps(t, ensure_ascii=False) + "\n")
        print(f"{len(new)} supplementary tasks appended")
    elif a.cmd == "run":
        run(a.limit)
    elif a.cmd == "check":
        check()
    elif a.cmd == "check-u":
        check_u()
    else:
        apply_review()


if __name__ == "__main__":
    main()
