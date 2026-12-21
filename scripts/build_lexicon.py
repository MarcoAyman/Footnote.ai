#!/usr/bin/env python3
"""Build config/lexicon.yaml: the law abbreviation lexicon behind the query-time law check (plan Q2, 0.2 #11, #15).

  build_lexicon.py [--refresh] [--offline] [--out config/lexicon.yaml]

Source: the public "Gesetze / Verordnungen" index of gesetze-im-internet.de (Teilliste_A.html ... Teilliste_9.html)
plus its translations list (English titles). Raw pages are cached under data/models/lexicon/gii/ (git-ignored) with
their sha256 in index.json; a rebuild from the same cache is byte-identical. --refresh downloads again (one request
per second, generic user agent); --offline never touches the network.

On top of the public list sit a few curated entries that the federal index cannot hold (EU law, treaties and the
federal tax guidance the corpus cites, e.g. DSGVO, AEUV, UStAE) and curated DE/EN aliases for well-known laws. They
are general legal abbreviations, not taken from the test set (plan 10.3).

Output (one line per law, sorted):
  laws:
    "BGB": {title: "...", aliases: ["...", ...], src: gii}
  trigger_only: [...]   # abbreviations that count only right after § / Art. / Section (they read like words)
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://www.gesetze-im-internet.de/"
INDEX_PAGE = "aktuell.html"
CACHE = ROOT / "data" / "models" / "lexicon" / "gii"
OUT = ROOT / "config" / "lexicon.yaml"
UA = "Mozilla/5.0 (X11; Linux x86_64) footnote-lexicon/0.1"
DELAY_S = 1.0
FORMAT_VERSION = 1

_TEILLISTE = re.compile(r'href="(?:\./)?(Teilliste_[0-9A-Za-z]+\.html)"')
_GERMAN = re.compile(
    r'<a href="\./(?P<slug>[^/"]+)/index\.html"><abbr title="(?P<title>[^"]*)">\s*(?P<abbr>[^<]+?)\s*</abbr></a>'
)
_ENGLISH = re.compile(
    r'<a href="englisch_(?P<slug>[^/"]+)/index\.html"><abbr title="(?P<title>[^"]*)">\s*(?P<abbr>[^<]+?)\s*</abbr>'
)
_SPACES = re.compile(r"\s+")
_PAREN = re.compile(r"\s*\([^)]*\)\s*")

# Curated entries the federal index cannot hold (EU law, treaties, administrative guidance). kind -> src label.
CURATED: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "DSGVO": (
        "Datenschutz-Grundverordnung (Verordnung (EU) 2016/679)",
        "eu",
        ("DS-GVO", "Datenschutz-Grundverordnung", "GDPR", "General Data Protection Regulation"),
    ),
    "AEUV": (
        "Vertrag über die Arbeitsweise der Europäischen Union",
        "eu",
        ("TFEU", "Treaty on the Functioning of the European Union"),
    ),
    "EUV": ("Vertrag über die Europäische Union", "eu", ("TEU", "Treaty on European Union")),
    "GRCh": (
        "Charta der Grundrechte der Europäischen Union",
        "eu",
        ("EU-Grundrechtecharta", "Charter of Fundamental Rights of the European Union"),
    ),
    "EMRK": (
        "Konvention zum Schutze der Menschenrechte und Grundfreiheiten",
        "treaty",
        ("Europäische Menschenrechtskonvention", "ECHR", "European Convention on Human Rights"),
    ),
    "MwStSystRL": (
        "Mehrwertsteuer-Systemrichtlinie (Richtlinie 2006/112/EG)",
        "eu",
        ("Mehrwertsteuersystemrichtlinie", "MwStSysRL", "VAT Directive"),
    ),
    "UZK": (
        "Zollkodex der Union (Verordnung (EU) Nr. 952/2013)",
        "eu",
        ("Unionszollkodex", "Union Customs Code"),
    ),
    "EuGVVO": (
        "Verordnung (EU) Nr. 1215/2012 (Brüssel Ia)",
        "eu",
        ("Brüssel Ia-VO", "Brussels I Recast"),
    ),
    "Rom I-VO": ("Verordnung (EG) Nr. 593/2008 (Rom I)", "eu", ("Rom I", "Rome I Regulation")),
    "KI-VO": (
        "Verordnung (EU) 2024/1689 über künstliche Intelligenz",
        "eu",
        ("KI-Verordnung", "AI Act", "Artificial Intelligence Act"),
    ),
    "DSA": ("Verordnung (EU) 2022/2065 über digitale Dienste", "eu", ("Digital Services Act",)),
    "DMA": ("Verordnung (EU) 2022/1925 über digitale Märkte", "eu", ("Digital Markets Act",)),
    "UStAE": ("Umsatzsteuer-Anwendungserlass", "guidance", ("Umsatzsteuer-Anwendungserlass",)),
    "AEAO": ("Anwendungserlass zur Abgabenordnung", "guidance", ("Anwendungserlass zur Abgabenordnung",)),
    "EStR": ("Einkommensteuer-Richtlinien", "guidance", ("Einkommensteuer-Richtlinien",)),
    "EStH": ("Amtliches Einkommensteuer-Handbuch", "guidance", ("Einkommensteuer-Hinweise",)),
    "LStR": ("Lohnsteuer-Richtlinien", "guidance", ("Lohnsteuer-Richtlinien",)),
    "KStR": ("Körperschaftsteuer-Richtlinien", "guidance", ("Körperschaftsteuer-Richtlinien",)),
    "GewStR": ("Gewerbesteuer-Richtlinien", "guidance", ("Gewerbesteuer-Richtlinien",)),
    "ErbStR": ("Erbschaftsteuer-Richtlinien", "guidance", ("Erbschaftsteuer-Richtlinien",)),
}

# Curated DE/EN aliases for well-known laws on the public list (added to what the list itself provides).
ALIASES: dict[str, tuple[str, ...]] = {
    "AO": ("Abgabenordnung", "Fiscal Code", "German Fiscal Code"),
    "BGB": ("Bürgerliches Gesetzbuch", "Civil Code", "German Civil Code"),
    "StGB": ("Strafgesetzbuch", "Criminal Code", "German Criminal Code", "Penal Code"),
    "StPO": ("Strafprozessordnung", "Code of Criminal Procedure"),
    "ZPO": ("Zivilprozessordnung", "Code of Civil Procedure"),
    "HGB": ("Handelsgesetzbuch", "Commercial Code", "German Commercial Code"),
    "GG": ("Grundgesetz", "Basic Law"),
    "UStG": ("Umsatzsteuergesetz", "VAT Act", "Value Added Tax Act"),
    "EStG": ("Einkommensteuergesetz", "Income Tax Act"),
    "KStG": ("Körperschaftsteuergesetz", "Corporation Tax Act", "Corporate Income Tax Act"),
    "GewStG": ("Gewerbesteuergesetz", "Trade Tax Act"),
    "BetrVG": ("Betriebsverfassungsgesetz", "Works Constitution Act"),
    "KSchG": ("Kündigungsschutzgesetz", "Protection Against Dismissal Act"),
    "ArbZG": ("Arbeitszeitgesetz", "Working Hours Act"),
    "BDSG": ("Bundesdatenschutzgesetz", "Federal Data Protection Act"),
    "GmbHG": ("GmbH-Gesetz", "Limited Liability Companies Act"),
    "AktG": ("Aktiengesetz", "Stock Corporation Act"),
    "InsO": ("Insolvenzordnung", "Insolvency Code"),
    "VwVfG": ("Verwaltungsverfahrensgesetz", "Administrative Procedure Act"),
    "OWiG": ("Ordnungswidrigkeitengesetz", "Administrative Offences Act"),
    "BauGB": ("Baugesetzbuch", "Federal Building Code"),
    "SGB V": ("Fünftes Buch Sozialgesetzbuch",),
    "ErbStG": ("Erbschaftsteuergesetz", "Inheritance Tax Act"),
    "GrEStG": ("Grunderwerbsteuergesetz", "Real Estate Transfer Tax Act"),
    "UrhG": ("Urheberrechtsgesetz", "Copyright Act"),
    "MiLoG": ("Mindestlohngesetz", "Minimum Wage Act"),
}

# Read like ordinary words or common acronyms when they stand alone: count only right after a trigger (§, Art.).
STOP_STANDALONE = frozenset(
    {
        "AG",
        "EU",
        "EUR",
        "FAQ",
        "GMBH",
        "IT",
        "KG",
        "OHG",
        "OK",
        "PDF",
        "UK",
        "USA",
        "UN",
        "EG",
        "EWG",
        "DM",
        "NR",
    }
)


class Fetcher:
    """Downloads index pages once into the cache; later builds read the cache only."""

    def __init__(self, refresh: bool, offline: bool) -> None:
        self.refresh = refresh
        self.offline = offline
        self.index_path = CACHE / "index.json"
        self.index: dict[str, dict[str, str]] = {}
        if self.index_path.is_file():
            self.index = json.loads(self.index_path.read_text(encoding="utf-8"))
        self._last = 0.0

    def page(self, name: str) -> str:
        path = CACHE / name
        if path.is_file() and not self.refresh:
            data = path.read_bytes()
        else:
            if self.offline:
                raise SystemExit(f"offline and {name} is not cached; run without --offline first")
            wait = DELAY_S - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            req = urllib.request.Request(BASE + name, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            self._last = time.monotonic()
            CACHE.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            self.index[name] = {
                "sha256": hashlib.sha256(data).hexdigest(),
                "fetched_on": time.strftime("%Y-%m-%d", time.gmtime()),
            }
        return data.decode("iso-8859-1")

    def save_index(self) -> None:
        CACHE.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(self.index, indent=1, sort_keys=True) + "\n", encoding="utf-8")


class LexiconBuilder:
    """Parses the index pages and writes the YAML."""

    def __init__(self, fetcher: Fetcher) -> None:
        self.fetcher = fetcher
        self.laws: dict[str, dict[str, object]] = {}
        self.pages: list[str] = []

    @staticmethod
    def _clean(text: str) -> str:
        t = html.unescape(text).replace("\xa0", " ")
        t = t.replace("*)", "")
        return _SPACES.sub(" ", t).strip(" ,;")

    @staticmethod
    def _short_english(title: str) -> list[str]:
        base = _PAREN.sub(" ", title).strip()
        base = _SPACES.sub(" ", base)
        out = [base] if base else []
        for prefix in ("German ", "the "):
            if base.startswith(prefix) and len(base) > len(prefix) + 6:
                out.append(base[len(prefix) :])
        return out

    def _add_alias(self, abbr: str, alias: str) -> None:
        alias = _SPACES.sub(" ", alias).strip()
        if not alias or alias == abbr:
            return
        aliases = self.laws[abbr].setdefault("aliases", [])
        assert isinstance(aliases, list)
        if alias not in aliases:
            aliases.append(alias)

    def collect(self) -> None:
        index = self.fetcher.page(INDEX_PAGE)
        names = sorted(set(_TEILLISTE.findall(index)))
        german = [n for n in names if n != "Teilliste_translations.html"]
        if len(german) < 30:
            raise SystemExit(f"index lists only {len(german)} Teillisten; the page layout changed")
        self.pages = [INDEX_PAGE, *names]
        slug_to_abbr: dict[str, str] = {}
        for name in german:
            for m in _GERMAN.finditer(self.fetcher.page(name)):
                abbr = self._clean(m.group("abbr"))
                title = self._clean(m.group("title"))
                if not abbr:
                    continue
                slug_to_abbr.setdefault(m.group("slug"), abbr)
                entry = self.laws.setdefault(abbr, {"title": title, "src": "gii"})
                words = title.split()
                if 0 < len(words) <= 3 and len(title) <= 60:
                    self._add_alias(abbr, title)
                del entry
        if "Teilliste_translations.html" in names:
            for m in _ENGLISH.finditer(self.fetcher.page("Teilliste_translations.html")):
                abbr = self._clean(m.group("abbr"))
                target = abbr if abbr in self.laws else slug_to_abbr.get(m.group("slug"))
                if target is None:
                    continue
                for alias in self._short_english(self._clean(m.group("title"))):
                    self._add_alias(target, alias)
        for abbr, (title, src, aliases) in CURATED.items():
            if abbr not in self.laws:
                self.laws[abbr] = {"title": title, "src": src}
            for alias in aliases:
                self._add_alias(abbr, alias)
        for abbr, aliases in ALIASES.items():
            if abbr in self.laws:
                for alias in aliases:
                    self._add_alias(abbr, alias)

    def trigger_only(self) -> list[str]:
        out = []
        for abbr in self.laws:
            uppers = sum(1 for c in abbr if c.isupper())
            if uppers < 2 or abbr.upper() in STOP_STANDALONE:
                out.append(abbr)
        return sorted(out, key=lambda a: (a.upper(), a))

    def source_sha256(self) -> str:
        h = hashlib.sha256()
        for name in self.pages:
            h.update(name.encode())
            h.update(self.fetcher.index.get(name, {}).get("sha256", "").encode())
        return h.hexdigest()

    def render(self) -> str:
        q = lambda s: json.dumps(s, ensure_ascii=False)
        fetched = sorted({v.get("fetched_on", "") for k, v in self.fetcher.index.items() if k in self.pages})
        lines = [
            "# Law abbreviation lexicon (plan Q2, 0.2 #11, #15). GENERATED by `make lexicon` (scripts/build_lexicon.py);",
            "# do not edit by hand. Source: the public gesetze-im-internet.de index (Teilliste_*.html) and its",
            "# translations list, plus curated EU law / guidance entries and DE/EN aliases (general abbreviations,",
            "# not taken from the test set). Matching: abbreviations case-insensitively right after a trigger",
            "# (§, Art., Section); standalone only with exact case and not in trigger_only; aliases case-insensitively",
            "# on word boundaries. refs.py (ingest) and retrieve/anchors.py (query) read this file.",
            f"version: {FORMAT_VERSION}",
            f"source: {q(BASE + INDEX_PAGE)}",
            f"source_sha256: {self.source_sha256()}",
            f"fetched_on: {q(fetched[-1] if fetched else '')}",
            f"count: {len(self.laws)}",
            "laws:",
        ]
        for abbr in sorted(self.laws, key=lambda a: (a.upper(), a)):
            e = self.laws[abbr]
            parts = [f"title: {q(e['title'])}"]
            if e.get("aliases"):
                parts.append("aliases: [" + ", ".join(q(a) for a in e["aliases"]) + "]")  # type: ignore[union-attr]
            parts.append(f"src: {e['src']}")
            lines.append(f"  {q(abbr)}: {{{', '.join(parts)}}}")
        lines.append("trigger_only: [" + ", ".join(q(a) for a in self.trigger_only()) + "]")
        return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--refresh", action="store_true", help="download the index pages again")
    ap.add_argument("--offline", action="store_true", help="never touch the network (cache only)")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args(argv)
    fetcher = Fetcher(refresh=args.refresh, offline=args.offline)
    builder = LexiconBuilder(fetcher)
    builder.collect()
    fetcher.save_index()
    text = builder.render()
    data = yaml.safe_load(text)
    if not isinstance(data, dict) or len(data["laws"]) != len(builder.laws):
        raise SystemExit("rendered YAML does not round-trip")
    for must in ("BGB", "StGB", "UStG", "BetrVG", "ZPO", "AO", "DSGVO"):
        if must not in data["laws"]:
            raise SystemExit(f"lexicon lacks {must}; the source layout changed")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}: {len(builder.laws)} laws")
    return 0


if __name__ == "__main__":
    sys.exit(main())
