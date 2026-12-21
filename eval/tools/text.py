"""Page text, normalisation and content tokens for the eval tools (plan 10.2, 10.5).

Independent of `src/footnote` by design: page text comes from `pdftotext` (poppler), and the normaliser,
tokenizer, stopword list and stemmer are this module's own. Frozen with the test set (tag
`testset-de_v1-frozen`); changing anything here changes offsets, hashes and metrics.

Definitions (frozen, quoted in eval/PREREGISTRATION.md):

- page text: `pdftotext -q -enc UTF-8 <pdf> -` split on form feeds; page p (1-based) is element p-1. This equals
  `pdftotext -f p -l p` output (checked by a unit test on data/samples/A01_bgb.pdf). `mode="layout"` adds
  `-layout` (table pages only).
- normalise(): NFKC; drop soft hyphens and zero-width characters; unify dashes and quotation marks; join a
  line-break hyphen when the next line starts lowercase; drop a 1-2 digit sentence number glued to a capitalised
  word (UStAE/BMF superscripts: "2Entscheidend" -> "Entscheidend"); collapse all whitespace to one space; strip.
- squash(): normalise, lowercase, keep only alphanumeric characters. A quote is *verbatim* on a page when
  squash(quote) is a substring of squash(page text). Whitespace, punctuation and hyphenation never decide.
- canonical quote: the slice of normalise(page text) from the first to the last alphanumeric character of the
  match; `char_start`/`char_end` index normalise(page text); `quote_sha256` = sha256 of the UTF-8 slice.
- content tokens: lowercase alphanumeric runs of normalise(text), stopwords (German + English) removed, then
  the light suffix stemmer `stem()`.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import unicodedata
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "manifest" / "corpus_de.csv"
CORPUS = ROOT / "data" / "corpus"
PRIVATE = ROOT / "eval" / "private"
PAGE_CACHE = PRIVATE / "pages"

# Never used for items (plan 10.1, 10.2, 12.3): personal data. A20/A21 carry anonymised private facts; the
# whole documents are kept out of drafting and gold to stay on the safe side (LABELLING.md).
EXCLUDED_DOCS = frozenset({"B28", "B29", "A20", "A21"})

_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u00ad"), "-")
_DASHES[0x00AD] = None
_QUOTES = {ord(c): '"' for c in "\u201c\u201d\u201e\u201f\u00ab\u00bb\u2033"}
_QUOTES.update({ord(c): "'" for c in "\u2018\u2019\u201a\u201b\u2039\u203a\u2032"})
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
_TABLE = {**_DASHES, **_QUOTES, **_ZERO_WIDTH}
_HYPHEN_BREAK = re.compile(r"(\w)-[ \t]*\n[ \t]*(?=[a-zäöüß])")
_SENT_NUM = re.compile(r"(?<![\w.,/-])\d{1,2}(?=[A-ZÄÖÜ][a-zäöüß])")
_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"[^\W_]+")

_STOP_TEXT = """
    aber alle allem allen aller alles als also am an ander andere anderem anderen anderer anderes auch auf aus
    bei beim bin bis bist bzw da dabei damit dann das dass dein deine dem den denn der deren des dessen die dies
    diese diesem diesen dieser dieses doch dort du durch ein eine einem einen einer eines er es etwa euer eure
    für gegen hat hatte hatten hier hin hinter ich ihm ihn ihnen ihr ihre ihrem ihren ihrer ihres im in indem ins
    ist jede jedem jeden jeder jedes jedoch jene jenem jenen jener jenes kann kein keine keinem keinen keiner
    können könnte man mehr mein meine mit muss müssen nach nicht noch nun nur ob oder ohne sein seine seinem
    seinen seiner seines selbst sich sie sind so solche soll sollen sondern sowie über um und uns unser unter
    vom von vor wann war waren warum was weil welche welchem welchen welcher welches wenn wer werde werden wie
    wieder wird wir wo wurde wurden zu zum zur zwischen nr abs satz s vgl ggf sowie bzw usw
    a about above after again against all also an and any are as at be because been before being below between
    both but by can could did do does doing down during each few for from further had has have having he her
    here hers him his how i if in into is it its itself just may me might more most must my no nor not of off
    on once only or other our out over own per same shall she should so some such than that the their them then
    there these they this those through to too under until up upon very was we were what when where which while
    who whom why will with within would you your
"""
STOPWORDS = frozenset(_STOP_TEXT.split())
_SUFFIXES = (
    "ungen",
    "heiten",
    "keiten",
    "ingen",
    "ischen",
    "lichen",
    "ation",
    "ungs",
    "ung",
    "ing",
    "ern",
    "em",
    "en",
    "er",
    "es",
    "ed",
    "e",
    "s",
    "n",
)


def normalise(text: str) -> str:
    """Frozen normaliser (module docstring)."""
    text = unicodedata.normalize("NFKC", text).translate(_TABLE)
    text = _HYPHEN_BREAK.sub(r"\1", text)
    text = _SENT_NUM.sub("", text)
    return _WS.sub(" ", text).strip()


def squash_map(text: str) -> tuple[str, list[int]]:
    """squash() of an already normalised text plus, per squashed char, its index in that text."""
    chars: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text):
        if ch.isalnum():
            low = ch.lower()
            chars.append(low)
            idx.extend([i] * len(low))
    return "".join(chars), idx


def squash(text: str) -> str:
    """Lowercase alphanumeric skeleton of normalise(text)."""
    return squash_map(normalise(text))[0]


def locate(quote: str, norm_page: str) -> tuple[int, int] | None:
    """Offsets of quote inside an already normalised page text (first match), or None."""
    sq_page, idx = squash_map(norm_page)
    sq_q = squash(quote)
    if not sq_q:
        return None
    pos = sq_page.find(sq_q)
    if pos < 0:
        return None
    return idx[pos], idx[pos + len(sq_q) - 1] + 1


def verbatim(quote: str, text: str) -> bool:
    """True when the quote appears verbatim (module definition) in text."""
    sq_q = squash(quote)
    return bool(sq_q) and sq_q in squash(text)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stem(word: str) -> str:
    """Light, language-agnostic suffix stripper (stems stay at least 4 characters)."""
    if word.isdigit() or len(word) <= 4:
        return word
    for suf in _SUFFIXES:
        if word.endswith(suf) and len(word) - len(suf) >= 4:
            return word[: -len(suf)]
    return word


def content_tokens(text: str) -> list[str]:
    """Content tokens in order (module definition)."""
    toks = _TOKEN.findall(normalise(text).lower())
    return [stem(t) for t in toks if t not in STOPWORDS]


def word_count(text: str) -> int:
    return len(_TOKEN.findall(normalise(text)))


@lru_cache(maxsize=1)
def manifest() -> dict[str, dict[str, str]]:
    """Corpus manifest rows keyed by file name (data/manifest/corpus_de.csv)."""
    with MANIFEST.open(newline="", encoding="utf-8") as fh:
        return {r["file"]: r for r in csv.DictReader(fh)}


def doc_id(file: str) -> str:
    return manifest()[file]["doc_id"]


def redistributable(file: str) -> bool:
    return manifest()[file]["redistributable"].strip() in {"yes", "open-licence"}


def doc_path(file: str) -> Path:
    """Path of a corpus PDF; data/samples/ is used when only the committed sample exists (CI)."""
    row = manifest().get(file)
    if row is not None and (CORPUS / row["path"]).exists():
        return CORPUS / row["path"]
    sample = ROOT / "data" / "samples" / file
    if sample.exists():
        return sample
    raise FileNotFoundError(f"corpus file not fetched: {file} (run make fetch-data)")


def _pdftotext(path: Path, mode: str) -> list[str]:
    cmd = ["pdftotext", "-q", "-enc", "UTF-8"] + (["-layout"] if mode == "layout" else []) + [str(path), "-"]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    parts = out.split("\f")
    if parts and parts[-1].strip() == "":
        parts = parts[:-1]
    return parts


@lru_cache(maxsize=256)
def pages(file: str, mode: str = "raw") -> tuple[str, ...]:
    """Raw pdftotext text per page (cached in git-ignored eval/private/pages by PDF sha256)."""
    if mode not in {"raw", "layout"}:
        raise ValueError(mode)
    path = doc_path(file)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    cache = PAGE_CACHE / f"{sha}.{mode}.json"
    if cache.exists():
        return tuple(json.loads(cache.read_text(encoding="utf-8")))
    got = _pdftotext(path, mode)
    try:
        PAGE_CACHE.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return tuple(got)


def page_text(file: str, page: int, mode: str = "raw") -> str:
    """Raw pdftotext text of one page (1-based); empty string past the end."""
    ps = pages(file, mode)
    return ps[page - 1] if 1 <= page <= len(ps) else ""


def norm_page(file: str, page: int, mode: str = "raw") -> str:
    return normalise(page_text(file, page, mode))
