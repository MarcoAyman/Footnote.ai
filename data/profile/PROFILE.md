# Footnote.ai German test corpus: conversion profile (100 PDFs)

Profiled on 2026-11-19. Each PDF was looked at through a 6-page contact sheet in `sheets/<file>.png` (all 100 sheets were viewed). Text was checked with `pdftotext` in both layout and raw mode, plus `pdffonts`, `pdfimages` and `pdfinfo`. A regex scan then ran over every page.

- One row per file is in `profile.csv`.
- Automated metrics are in `auto_stats.json`: characters per page, empty pages, header and footer candidates, hyphenation, ligatures, soft hyphens, superscripts and legal-numbering counts.
- This document records **observations and raw recommendations only**. It does not define a chunking strategy.

Page numbers below are **PDF page indices** unless they are marked "printed".

---

## 1. Families (12)

| # | Family | n | Members |
|---|---|---|---|
| F1 | Consolidated statute, gesetze-im-internet (DE + EN translation) | 9 | A01 A03 A04 A06 A07 A10 A12 A14 A15 |
| F2 | Gazette legal act: EU Official Journal and two-column BGBl (born-digital) | 5 | A16 A17 A18 A32 A33 |
| F3 | Court decision (5 sub-layouts) | 18 | BFH online: A02 A05 A11 A19 A20 A21 A22 · BAG: A08 A26 A27 · BGH: A23 A24 A25 · BVerfG: A28 A29 · LG Bayreuth press summary: A09 A30 A31 |
| F4 | Administrative instruction / authority guidance (BMF-Schreiben, UStAE, GoBD, BStBK, DSK) | 8 | B01 B02 B03 B06 B07 B19 B22 C24 |
| F5 | Official form + Anleitung / fill-in form | 10 | B04 B10 B11 B12 B13 B14 B15 C25 C28 C29 |
| F6 | Tax / number lookup table and calculation schema | 4 | B08 B09 B16 B17 |
| F7 | Annual report, financial statements and statistical report (born-digital) | 9 | B23 B24 B25 B26 B27 B28 B29 B30 B31 |
| F8 | Mietspiegel / rent-index document | 5 | C01 C05 C10 C13 C26 |
| F9 | Model contract / template (§§, Roman or numbered clauses, fill-ins) | 10 | B20 B21 C09 C11 C14 C15 C16 C18 C19 C23 |
| F10 | AGB / AVB / terms and conditions clause catalogue | 7 | C02 C03 C04 C12 C22 C27 C30 |
| F11 | Brochure, guide and technical manual | 7 | B05 B34 B35 C06 C07 C17 C21 |
| F12 | Scanned historical document (print and manuscript) | 8 | A13 A34 A35 B18 B32 B33 C08 C20 |

---

### F1: Consolidated statute (gesetze-im-internet.de)

**Members:** A01 BGB, A03 AO, A04 EStG, A06 GmbHG, A07 KSchG, A10 RDG, A12 StBVV, A14 BGB-en, A15 HGB-en.

**Layout:**
- Uniform Apache-FOP / Word template, one column, clean Unicode, no ligature or encoding problems.
- Page 1 holds a metadata block: title, abbreviation, Ausfertigungsdatum, Vollzitat, Stand, and editorial notes `(+++ … +++)`.
- A long Inhaltsübersicht follows: about pp. 1–25 in BGB and AO, pp. 1–6 in EStG.
- Body: bold `§ n Title` headings, then `(1)` Absätze, `1.` Nummern, `a)` / `aa)` Buchstaben.
- Hierarchy is Buch > Abschnitt > Titel > Untertitel > §, up to 5 levels.

**Normalisation problems:**
- **Running header and footer on every page:** two header lines ("Ein Service des Bundesministerium der Justiz … www.gesetze-im-internet.de") and the footer "- Seite x von N -". The EN versions use "Service provided by the Federal Ministry …" and "Page x of N".
- **EStG superscript Satz numbers:** these are printed as superscript ¹ ² ³ and extract as about 2,700 orphan digit lines. Example: A04 p. 241, "(34b)" is followed by a line containing only "2". They are the *only* way to resolve "Satz 2" citations.
  - A12 has the same issue in 14 places.
  - BGB, AO and the other GII PDFs have no Satz numbers.
- **Editorial blocks:** "Fußnote (+++ Zur Anwendung … +++)" blocks and "(weggefallen)" stubs.
- **Anlagen restart § numbering:**
  - A03 Anlage 1 is a Mustersatzung with §§ 1–5 (p. 210).
  - A06 Anlage 1 and 2 are the Musterprotokoll (pp. 34–36), with blanks and footnotes 1)–5).
- **A12 fee tables:**
  - Tabellen A–E (pp. ~18–25) are numeric tables over several pages, with the header repeated on each page.
  - The header fraction "Volle Gebühr (¹⁰/₁₀)" extracts as `(      /10)`, with "10" on the line above.
  - In § 35 (p. 13), the fee ranges "10/10 bis 40/10" are a right-aligned second column.
- **A04 tables:** simple numeric tables, e.g. the Versorgungsfreibetrag table on p. 102, and right-aligned "jeweils 5 Prozent" columns on p. 57.
- **EN headings:** "Section 423" and the title sit on two centred lines. The EN translations carry an *older* Stand (A14: August 2021) than the DE BGB (2026).
- AO TOC: headings are letter-spaced visually but extract fine. Some entries extract as "§1" with the space lost.

**Citation anchor:** `§ 573c Abs. 1 Satz 2 BGB`, `§ 32a Abs. 1 Satz 2 Nr. 1 EStG`, `Anlage 1 Tabelle A StBVV`, and for the translations `Section 573c (1) BGB (EN translation)`.

**Key metadata:** Gesetz name and abbreviation, Ausfertigungsdatum, Vollzitat, Stand ("zuletzt geändert durch …"), BGBl Fundstelle, the Buch/Abschnitt/§ path, language, and translation Stand for the EN versions.

---

### F2: Gazette legal act (EU OJ, BGBl)

**Members:** A16 DSGVO (OJ L 119/2016), A17 KI-VO (OJ L 2024, new format), A18 MwStSystRL 2006/112/EG (original OJ L 347, two-column), A32 JStG 2022 (BGBl. I S. 2294–2327), A33 Zweites Corona-Steuerhilfegesetz (BGBl. I S. 1512–1516).

**Layout:**
- **OJ:** recitals (1)–(173) or (1)–(180) come before the articles. Each article has a centred italic "Artikel n" and a bold title, then Abs. (1) and Buchst. a).
  - A16 and A17 are one column. A18 is **two columns**.
  - Annexes (Anhänge) come at the end.
- **BGBl:** two columns, justified. The body is amending instructions ("Artikel 1 Änderung des EStG … 5. § 7b wird wie folgt geändert: a) …"), with the replacement text quoted „…".

**Normalisation problems:**
- **Mirrored running headers:**
  - A16: "4.5.2016 | DE | Amtsblatt der Europäischen Union | L 119/1", with odd and even pages swapped.
  - A18: "L 347/24 … 11.12.2006".
  - A17 (new OJ format): header "ABl. L vom 12.7.2024 | DE" and footer "ELI: http://data.europa.eu/eli/reg/2024/1689/oj | 29/144".
  - BGBl: header "2300 | Bundesgesetzblatt Jahrgang 2022 Teil I Nr. 51, ausgegeben zu Bonn am 20. Dezember 2022", plus a Bundesanzeiger footer and logo image on every page.
  - In OJ and BGBl the header carries the **official citation page** (L 119/18, BGBl page 2300), which differs from the PDF page. It must be kept as metadata, not discarded.
- **A16 footnote markers:** inline footnote references extract as "(4)", which is textually identical to recital and Absatz numbers "(1)". The footnote blocks at the page bottom ("(1) ABl. C 229 …", p. 1) look like paragraphs.
- **Soft hyphens U+00AD at line ends:**
  - A32: 917 occurrences, about 1,200 breaks, 48 per 1,000 words.
  - A16: 134. A17: 179.
  - A18 uses hard hyphens instead (about 410).
- **Two-column reading order:** default-mode `pdftotext` **interleaves the A32 columns** item by item (p. 7: left a) → right b) → left b) …). A18 pp. 1–~85 and A33 are also two columns.
- **A18 Anhang XII (Entsprechungstabelle):** 38 **landscape** pages (842×595), pp. 81–118. It has 5 sparse columns with multi-line cells, and the rotated margin labels "L 347/100" and "DE" are interleaved into rows.
- **A32 foreign anchors:** the quoted replacement text contains §§ of *other* laws (EStG, AO, UStG), so § anchors in a BGBl document refer to the amended law.
- Letter-spaced signatures (Steinmeier, Scholz, Lindner).

**Citation anchor:**
- `Art. 28 Abs. 3 Buchst. a DSGVO`
- `Erwägungsgrund 81 DSGVO`
- `Anhang III Nr. 4 KI-VO`
- `Art. 1 Nr. 5 JStG 2022, BGBl. I 2022 S. 2300`

**Key metadata:** act type and number (VO (EU) 2016/679, RL 2006/112/EG), OJ/BGBl Fundstelle and page range, adoption date, CELEX/ELI, consolidation status (A18 is the **original 2006 text, not consolidated**), and for BGBl the list of amended laws per Artikel and the Inkrafttreten.

---

### F3: Court decisions (18)

Five sub-layouts. The common need: **Randnummer as the primary anchor**, a cover/summary block treated as metadata, and dehyphenation for print layouts.

#### BFH online template (A02 A05 A11 A19 A20 A21 A22; Qt export)

- **Page 1:** BFH logo; red title "Urteil vom 16. Juli 2026, V R 31/25"; Leitsatz headline; ECLI; Senat; Normenkette; "vorgehend FG Münster, …, Az".
- **Sections:** Leitsätze / Tenor / Tatbestand / Entscheidungsgründe, structured either I./II. or A./B./C. (A05 and A22 use A./B.).
- **Randnummern:** red Rn in the **left margin**, extracted cleanly as a line prefix ("1    Streitig ist …").
- **Footer:** "Seite x von N" only. The document ends with "Quelle: www.bundesfinanzhof.de".
- **Hyphenation:** about 0.3 per 1,000 words, negligible.
- **Problems:**
  - Double non-breaking hyphens U+2011 are used as dashes ("‑‑FA‑‑"; 24–104 per document).
  - Anonymisation placeholders: "circa … m²", "… €", "xx.05.2018" (A20, A21).
  - Quoted contract clauses inside the Tatbestand have their own § numbering: "§ 5 Bestehen des Vertrages" in A11 p. 2 and A19 p. 1.
  - "NV:" prefix on Leitsätze (A22).
  - A21 p. 11 is blank.
  - **A19 says it is "teilweise inhaltsgleich" with A11** (same date and senate), so the two are near-duplicates.

#### BAG print layout (A08 A26 A27)

- **Cover:** court, Az, ECLI, Vorinstanzen (ArbG/LAG), Entscheidungsstichworte.
- **Header:** "- 6 - 1 AZR 166/25", where the **printed page is the PDF page minus 1**.
- **Footer:** "ECLI:… - 7 -".
- **Randnummern sit in the right margin.** Raw extraction places the Rn digit in the middle of the paragraph text. Example, A08 p. 7: "…Das Landesar-\n\n10\n\nbeitsgericht…".
- **Hyphenation:** justified text, heavy, about 21 per 1,000 words.
- **Other features:** italic citation strings; indented quoted Sozialplan with its own "§ 2 (1)–(4)" (A08 p. 4); Az with suffix "(F)" (A27); anonymised party blocks.

#### BGH print layout (A23 A24 A25)

- **Page 1:** eagle; "BUNDESGERICHTSHOF / IM NAMEN DES VOLKES / URTEIL|BESCHLUSS"; Az; Nachschlagewerk / BGHZ / BGHR / JNeu flags; Normenkette; Leitsätze a)–c); "BGH, Urteil vom … – OLG/LG"; ECLI.
- **Body:** 1.5-line spacing; page header "- 4 -" (printed page = PDF page). Randnummern sit in the **left margin** and extract as separate lines before the paragraph.
- **Hyphenation:** about 19–23 per 1,000 words.
- **End matter:** "Verkündet am … Urkundsbeamtin" and the judges' names.
- **A24:** long italic quoted notarial text with "(…)", "[Schuldner]" and blank gaps for redacted HRB numbers.

#### BVerfG (A28 A29; Prince HTML export)

- Footer "53/106".
- **TOC** (A28 pp. 4–10) maps each Gliederung point (A./I./1./a)/aa)) to Rn, not to pages.
- Randnummern 1–270 sit in the right margin; raw mode puts the Rn after the paragraph.
- Pin cites look like "BVerfGE 125, 175 <222>".
- The last page holds the Zitiervorschlag and ECLI. Four or five Az are joined.
- **A28 pp. 1–3 Leitsätze are rendered as FAKE BOLD:** every glyph is drawn twice with an offset, so the text comes out as "LLebens ebens", "Konkr onkretisie-", "W Wahrnehmung ahrnehmung". This is **corrupted text.**
- A28 pp. 21–22: Anlage 2 KSG table (sector × year), where the "CO₂" subscript breaks onto its own line.
- Hyphenation about 29–31 per 1,000 words.

#### LG Bayreuth press summaries (A09 A30 A31)

- One or two pages of summary, *not* the full judgment.
- Letterhead and coat of arms; A30 and A31 sit on a grey box.
- Az appears only at the bottom; in A30 it is alone on p. 2.

#### Common to all court decisions

**Citation anchor:**
- `BFH, Urteil v. 16.07.2026, V R 31/25, Rn. 23`
- `BGH, Urt. v. 5.11.2026, III ZR 199/25, Rn. 15`
- `BVerfG, Beschl. v. 24.3.2021, 1 BvR 2656/18, Rn. 198`
- `BAG … 1 AZR 166/25 Rn. 23`

**Key metadata:** court, Senat or Kammer, Entscheidungsart, date, Az (several, and suffixes such as "(F)"), ECLI, Normenkette, Leitsätze, Vorinstanzen, Nachschlagewerk flags, judges, Rechtskraft (LG), and a press-summary flag.

---

### F4: Administrative instruction / authority guidance

**Members:** B01 BMF Reisekosten 2026, B02 UStAE (884 pp.), B03 BMF E-Rechnung, B06 GoBD 2019, B07 GoBD amendment 2024, B19 BStBK FAQ, B22 BStBK press release, C24 DSK Kurzpapier 13.

**Layout and letterhead:**
- BMF letterhead: eagle, address block, Betreff / Bezug / GZ / DOK / Datum.
  - B03 repeats the letterhead image on **every** page.
  - B06 and B07 use small-caps field labels in the left margin.
- Randziffern in the left margin: B03 Rn 1–29; B06 Rz 1–183.

**Normalisation problems:**
- **B02 superscript Satz numbers are glued to the first word:**
  - `1Ein Leistungsaustausch`, `. 2Für`: about 8,700 occurrences.
  - About 2,600 further orphan digit lines.
  - Footnote markers are glued to numbers: "Stand zum 31. Dezember 20251" (2025 + footnote 1, p. 1).
- **Page labels in the left margin** extract as a line prefix:
  - B02: "Seite 153   Nr. 5, Abs. 7 …" on p. 177, where the **printed page is the PDF page minus 24**.
  - B06: "Seite 9".
- B02: letter-spaced example labels "B e i s p i e l 1:" (p. 177); "- gestrichen -" stub sections (pp. 802–805); a 22-page TOC; **vector flowcharts** (decision tree on p. 605) that produce isolated tokens.
- **B01 Anlage (pp. 4–10):**
  - A country table with a 4-level merged header repeated on each page.
  - Hierarchical rows: a country row followed by "– Peking / – im Übrigen" city rows. The parent "China" sits on p. 4 and the orphan children start p. 5.
  - **Bold type marks the changes against 2025, and that meaning is lost in text.**
  - Anlage page numbers 2–7 differ from the PDF page.
- **Highlighting carries meaning:** B19 uses yellow highlight to mark changes. B03 part II uses **bold** for text inserted into the UStAE.
- C24 is two columns with heavy hyphenation (about 35 per 1,000 words).

**Citation anchor:**
- `UStAE Abschn. 15.2 Abs. 3 Satz 2`
- `BMF-Schreiben v. 28.11.2019 (GoBD), Rz. 85`
- `BMF v. 15.10.2026, Rn. 14`
- `BStBK-FAQ Frage 1.2.18`
- `BMF v. 5.12.2025, Anlage, Frankreich – Paris`
- `DSK Kurzpapier Nr. 13, S. 2`

**Key metadata:** issuer, date, GZ, DOK, Betreff, Bezug (version chain: B06 ← B07; B02 lists about 25 amending letters on pp. 1–2), BStBl Fundstelle, Stand, Abschnitt/Rz path, validity start.

---

### F5: Official form + Anleitung / fill-in form

**Members:** B04 USt 1 TN, B10 Anleitung ESt 2025, B11 USt 2 A 2024 forms + Anleitung, B12 USt 1 A 2026, B13 GewA 1, B14 Berlin Vordruckbestellliste, B15 Muster-ESt-Bescheid, C25 Swiss Grundbuch extract, C28 ÖRAG Vollmacht (AcroForm), C29 mobile.de Kfz-Kaufvertrag.

**Layout and problems:**
- **B11 / B12 forms:**
  - Green official forms with Zeile numbers on the left and **Kennzahl boxes** on the right (741, 744 …) plus EUR/Ct comb boxes.
  - Barcodes and machine IDs leak into the text ("202402050003", "2024USt2A503").
  - The Kz number lands on a different line from its label (B11 p. 5).
  - The Anleitung pages are two columns with "Zeile 19" / "Zeilen 20 und 21" as marginal anchors. Their first lines merge across the columns ("Vereinna-heintritt", B11 p. 12).
  - `pdftotext` reports an OCG syntax error.
- **B10:** three logical zones: green **marginal headings** on the left, two text columns, and **right-margin "Zeile n bis m"** anchors.
  - **Green text marks content new in 2025** (colour semantics).
  - "Neu!" icons; 294 soft hyphens; checkmark ✓ tables on pp. 1–2; Abkürzungsverzeichnis and country table on p. 11.
- **B15:** only the intro paragraph extracts. **The Courier Bescheid body (letter-spaced "E i n k o m m e n s t e u e r", dot leaders, amounts) has no extractable text**, and p. 2 extracts as 1 character. Green boxes and a red X annotation carry the meaning, so it needs OCR.
- **B13, C28:** field labels only; C28 includes the button texts "Formular drucken / zurücksetzen".
- **C29:** p. 2 and p. 3 are **identical** (seller and buyer copies).
- **C25:** Swiss register (no Abteilung I–III); number format **CHF 500'000.00**.
- **Bilingual and encrypted:** B04 is a bilingual DE/EN form. AcroForms are present in B04, B11, B13, C28 and C29; all field values are empty.

**Citation anchor:** `USt 2 A 2024, Zeile 38 (Kz 741)`, `Anleitung ESt 2025, Zeilen 30–33`, `GewA 1 Feld 14`, `mobile.de Kfz-Kaufvertrag Nr. 2`.

**Key metadata:** form ID or code (USt 2 A, GewA 1, 320rGewA1 01.20), tax year, issuer, version date, BMF letter GZ (forms are published inside BMF letters), jurisdiction (C25 = CH).

---

### F6: Tax / number lookup tables and calculation schema

**Members:** B08 AfA-Tabelle AV, B09 PAP Lohnsteuer 2026 Anlage 2, B16 Allgemeine Monatslohnsteuertabelle 2024, B17 Lohnsteuertabelle 2019 (301 pp.).

**Layout and problems:**
- In all four the **table is the content**. Headers repeat on every page:
  - B17 repeats the same three explanatory lines and the table header 301 times.
  - B08 repeats "ANLAGEGÜTER alphabetisch | Nutzungsdauer | FUNDSTELLE".
- **B17 row groups:** the Bruttolohn / Tabellenstufe cell spans 6 rows (Steuerklasse I–VI), so only the first row carries the key. The last page is header-only.
- **B16:** two tables side by side on every page, in tiny type; footer "Juli 2024 | 2 (1)" is section-relative page numbering.
- **B08:**
  - Part 1 uses hierarchical Fundstelle codes (4.2.8.2). Part 2 is an alphabetical index that duplicates Part 1.
  - **Do not dehyphenate** the trailing compound dashes: "Container, Transport-" and "Fahrzeuge, Feuerwehr-" are real.
- **B09:** about 13 pages of **vector flowcharts** (pp. ~9–21; "LZZ = 1", "ANTEIL1 = JW / 360") that cannot be recovered from text.
  - Changes against 2025 are shown only as left-margin **change bars and underlines**.
  - Name | Bedeutung parameter tables.
  - p. 22 Prüftabelle has a 2-row header.

**Citation anchor:** `AfA-Tabelle AV, Fundstelle 4.2.1`, `Lohnsteuertabelle 2019, Jahresbrutto 22.416 €, StKl IV`, `PAP 2026 Abschn. 3.1 (Parameter LZZ)`.

**Key metadata:** table type, validity year or Stand, issuer, tax class / parameters (KVZ = 0.9), Tabellenliste no.

---

### F7: Annual report, financial statements and statistical report

**Members:** B23 WPK sample audit opinion, B24 Siemens Report FY2024 (EN), B25 Beiersdorf GB 2024, B26 Henkel JA 2024 (HGB), B27 maxingvest Konzernabschluss (Unternehmensregister), B28 [redacted: personal data] & Schwartz JA 2024 ([redacted: personal data]), B29 RLT Erstellungsbericht, B30 / B31 Bundesbank Monatsbericht DE / EN.

**Layout and problems:**
- **Page repeats noise:**
  - B25: navigation tab bar on 381 pages.
  - B26: left **sidebar navigation** on **landscape** pages.
  - B27: three-line Unternehmensregister footer on every page.
  - Logo on every page in B28 and B29.
  - Bundesbank: running article footer, and a statistical part with its own numbering "45•".
- **Hard tables:**
  - **B24:** EU-Taxonomy tables with **rotated vertical column headers** (p. 44) extract as fragments. Wide segment table (Note 29, p. 85) with a metric × year header. Negatives in parentheses "(4%)". Nine landscape pages among portrait ones.
  - **B26:** Anlagenspiegel (p. 10) with grouped headers and a shaded current-year column.
  - **B28:**
    - Anlage 5 (pp. ~30–41) has three-row groups per asset (AHK / Abschr. / BW), **trailing-minus negatives "5.215,00-"** and "Übertrag" rows.
    - **p. 16 (Bescheinigung with handwritten signatures) and pp. 48–50 (AAB) are full-page scans with no text.**
  - B27: unlabeled subtotal rows, an Anhang-reference column "(24), (26)", negatives "- 100".
  - B29: per-Anlage numbering "Anlage II/1 Seite 7"; partner names and bank account numbers (PII).
- **Charts:** B30 / B31 have charts whose labels leak as text (pie chart B30 p. 128, line charts B31 p. 49). Statistical tables carry footnote markers and "p)" (provisional) flags. Footnote references extract as a loose " 30)" after the sentence (B30 p. 51: "BIP. 30)").
- **Other:**
  - B25 has 891 gender-star words ("Aktionär*innen"); the `*` must not be treated as Markdown.
  - B23 signatures and WP seal are images.
  - Fonts: 134 (B24), 245 (B30).

**Citation anchor:**
- `Siemens Report FY2024, Note 29, p. 85`
- `Henkel JA 2024, Anhang Nr. 10, S. 14`
- `Bundesbank Monatsbericht 12/2025, S. 51` / `Statist. Teil Tab. XII.11`
- `H&S JA 2024, Anlage 5, Konto 630018`

**Key metadata:** entity, fiscal year and Stichtag, report type (HGB single / IFRS group / Erstellungsbericht), auditor or preparer, currency and unit (€m), publication date, language, twin document (B30 ↔ B31).

---

### F8: Mietspiegel / rent-index documents

**Members:** C01 Berlin Mietspiegel documentation (ALP), C05 BBSR Handlungsempfehlungen, C10 Berliner Mietspiegel 2024, C13 Chemnitz 2024, C26 München Durchschnittsmieten.

**Layout and problems:**
- **C10 key tables 9.1–9.3:**
  - Columns: Zeile | Bezugsfertigkeit | Wohnfläche | untere Spanne | Mittelwert | obere Spanne.
  - The row number "Zeile 1–104" is *the* citation anchor.
  - The Bezugsfertigkeit label appears only on the first row of each group (row-span; p. 18).
  - "(Fortsetzung)" continuation tables; footnote "**".
  - The FAQ is a two-column question/answer layout.
  - Photo and blank pages: 1, 2, 4, 8, 27, 31.
- **C01:**
  - Shaded two-level numeric tables (Tab. 9, p. 38).
  - Anlage B holds dozens of **histograms**, each paired with a key/value table (p. 116).
  - **Roman page numbers in the Anlagen** ("XL").
  - Formulas.
- **C05:** **two columns** throughout, 339 soft hyphens plus hard hyphens.
- **C13:** the Anlage reproduces **BGB §§ 558–558e verbatim**, so statute § numbering appears inside a non-statute document. Berechnungshilfe with formulas.
- **C26:** a single table.

**Citation anchor:** `Berliner Mietspiegel 2024, Tabelle 9.2 Zeile 52`, `Mietspiegel Chemnitz 2024, Tabelle 1`, `Dokumentation Berliner Mietspiegel 2024, Tab. 9, S. 34`.

**Key metadata:** city, Mietspiegel year, Stichtag (01.09.2023), qualified yes/no, issuer, Wohnlage categories, Stand.

---

### F9: Model contract / template

**Members:** B20 / B21 BStBK-DStV Muster-Verfahrensdokumentation (2019 / 2014), C09 IHK Arbeitsvertrag, C11 BayLDA AVV, C14 EN employment contract, C15 vfa clinical trial agreement (EN), C16 IHK NDA, C18 IHK Handelsvertretervertrag, C19 GdW Mietvertrag, C23 IHK GmbH Musterprotokoll.

**Clause numbering:**
- `§ n` + Abs. (C14, C18, C19)
- Roman I.–XX. (C09, C16)
- Numbered sections (C11, C15)
- `[n]` paragraphs restarting in each section (B20, B21)

**Normalisation problems:**
- **Placeholders:** "[Name]", "XXX", "……", "______", long dot leaders (C23), "(insert date)", "<STATE AMOUNT>".
- **Colour carries meaning:**
  - C14 and C15: **yellow highlight** marks placeholders.
  - C15: **grey shading** marks standard clauses.
  - B20: a red "*" marks adaptable passages.
- **Commentary mixed into the contract:** "Anmerkung" / "Ergänzende Erläuterungen" in C16. In C18, about 26 long **footnotes contain the alternative clause wordings** ("Formulierungsvorschlag").
- **C15 broken ligatures:** the Calibri **"ti" ligature is dropped**, giving "informa on" ×28, "par es" ×29, "Ar cle" ×13 (109 broken words), alongside 117 U+FB01 / FB02 ligatures.
- **Boilerplate and duplicates:**
  - IHK documents C09, C16 and C18 share the same Vorwort and the IHK address Anhang (pp. 10–11 / 8–9 / 14).
  - C23 duplicates the GmbHG Anlage (A06).
  - C19: four header/footer lines per page; p. 1 is product commentary, not the contract itself.
- **Watermark:** C09, C16 and C18 carry a diagonal "Muster" watermark; it does **not** leak into the text (verified).
- **Version chain:** B21 (2014) → B20 (2019).

**Citation anchor:** `GdW Mietvertrag § 5 Abs. 1`, `IHK Muster-Arbeitsvertrag Ziff. VIII`, `Muster-VD Scannen Abschn. 4.7 [3]`, `Handelsvertretervertrag § 5 Nr. 2 (Fn. 13)`, `Clinical Trial Agreement Sec. 3 (5) a)`.

**Key metadata:** issuer, template type, Stand or version (C09 and C16 filenames say 2024 but the content says **Stand 1.1.2026**), language, governing law, parties (as placeholders).

---

### F10: AGB / AVB / terms and conditions

**Members:** C02 Sparkasse AGB brochure (116 pp.), C03 DB Beförderungsbedingungen, C04 DB SCIC-NRT, C12 GDV VHB 2022, C22 va-Q-tec GTC (EN), C27 GDV Zusatzklauseln, C30 Hengst GTCS (EN).

**Layout and problems:**
- **C02:** **concatenates many Bedingungswerke** (AGB, Sonderbedingungen, Preis- und Leistungsverzeichnis).
  - Each keeps its own pagination ("Seite 21 von 113", "Seite 5 von 6").
  - A **rotated form code** in the margin, "192 104.000 D1 (Fassung Sep. 2021) - v13.0", leaks into the text.
  - Dense **two columns** on about 41 pages.
  - Nested price tables by account model (p. 47, p. 58).
- **C04:** several sub-documents (SCIC-NRT, SCIC-RPT, Sonderbestimmungen, Anlage 1), each with its own page numbering in the footer "SCIC-NRT | 24 | Stand 01.02.2024 | TB 3/2024". Price grids carry group sub-headers.
- **C03:** **ligatures U+FB01 / FB02 / FB00** (155: "Tariﬁmplementierung", "verpﬂichten", "Schiﬀ"); "Bleibt frei" stub clauses; inline pictograms.
- **C12:** **deep clause IDs "A 18.1.1.4"** sit in a separate label column; blanks "___ Euro".
- **C27:** "PK 7110 (23)" keys. C27 targets the *Quadratmeter* model while C12 is the *Versicherungssummen* model.
- **C30:** **landscape, three tiny columns** (about 10,700 characters per page).

**Citation anchor:** `AGB-Sparkassen Nr. 26 Abs. 1`, `DB Beförderungsbedingungen Nr. 7.3.2`, `SCIC-NRT Nr. 12.4`, `VHB 2022 A 18.1.1.4`, `PK 7110`, `va-Q-tec GTC § 7 (4)`.

**Key metadata:** issuer, Stand or valid-from date, sub-document title and form code, model variant (VHB Versicherungssummen vs Quadratmeter), language.

---

### F11: Brochure, guide and technical manual

**Members:** B05 BMF "ABC of Taxes" (EN), B34 GTAI fact sheet (EN), B35 Tax-Academy Skript, C06 / C21 Viessmann manuals, C07 BSH / Siemens washing-machine manual, C17 IHK Berlin Merkblatt Werkvertrag.

**Layout and problems:**
- Designed layouts with two columns (C06, C07, C21, B34), cover and divider pages without text (B05 pp. 1, 2, 26, 127, 135, 136), and running entry titles in the footer ("Alcohol duty 27").
- **Manuals:**
  - **UI icons are images inside numbered steps**, so the step text is empty: C06 p. 30 "1." / "6.   zur Bestätigung"; C21 "2. ∧/∨ P.3 wählen" with 7-segment codes as images.
  - Heating-curve diagrams leak axis labels.
  - Stichwortverzeichnis indexes with dot leaders (348 / 225 runs).
  - C07 tables span pages with ¹ ² footnotes; cross-references "→ Seite 28".
- **B35:** left-margin paragraph numbers, right-margin keywords, and icon glyphs in the Private Use Area (PUA, 23).
- **C17** is an explanatory leaflet, although the manifest says "template".

**Citation anchor:** page plus section heading, e.g. `Bedienungsanleitung Vitocrossal 300 CI3, S. 30 "Bedienung sperren"` or `ABC of Taxes, "Alcohol duty", p. 27`.

**Key metadata:** issuer or manufacturer, document number and version (6191944 DE 2/2025), product or model, edition year, language.

---

### F12: Scanned historical documents

| File | Content | Text layer | OCR state |
|---|---|---|---|
| A13 | BGBl. I 1957 S. 1 | none | needs OCR. Clean 1-page scan, 2 columns + Inhalt table, Antiqua with Sperrsatz |
| A34 | BGBl. I 1957 S. 6–17 | none | needs OCR. 2 columns; the last page is a form (Einfuhrbescheinigung) |
| A35 | BGBl. I 1957 S. 18–28 | none | needs OCR. 2-column TOC with §§ and dot leaders, 2-column body |
| B18 | Lohnsteuertabelle 1948 (BLB Karlsruhe) | hidden OCR on pp. 2–4 | **fair**. Numbers about 85–90 % correct; junk in empty "—" cells ("358", "7375", "—j—"); header garbled ("StüSr"); prose with stray spaces and accents ("Lohnsteuerkarteé", "stèeuern") |
| B32 | Destatis FS 14 R 7.1 1977 | hidden OCR | **poor**. "Eankomen", "Ilatürlache", "65 AO4", "6'7 335", "5 000 - I 000", "1917" for 1977. Thousands separators are spaces, so numbers break across columns (p. 54) |
| B33 | Destatis FS L R 6 I 1961 | hidden OCR | **fair–good**. Prose about 97 %; umlauts lost ("Falle", "Palle" for "Fälle"); **line-end hyphen encoded as "¬"** (2,125×); table secrecy markers ". a)" |
| C08 | Nürnberger Testamente 1458–1518 | none (empty font objects) | **handwritten** late-gothic cursive; needs HTR or treatment as metadata only |
| C20 | Kaufvertrag Braunschweig 1891 | none | **handwritten** Kurrent script, stamps and seals; needs HTR |

The A13, A34 and A35 PDFs, as well as A09, A32, A33, B23, B24 and B26, are owner-password encrypted (print/copy restrictions). Parsers must ignore those permissions.

**Citation anchor:** BGBl page (from the printed header), table number plus printed page for Destatis, page or folio for manuscripts.

**Key metadata:** original publication date, Fundstelle or series number, holding library, URN or shelfmark, OCR confidence.

---

## 2. Hardest 10 PDFs

1. **C08 Nürnberger Testamente:** 15th-century handwriting with no text at all. OCR is useless; it needs HTR or metadata-only indexing.
2. **C20 Kaufvertrag 1891:** Kurrent handwriting, image only; same problem as C08.
3. **B32 Destatis 1977:** the existing OCR layer is poor. Typewriter statistical tables have corrupted digits and space-split thousands, so the numbers are unreliable without a re-OCR.
4. **A34 (also A35, A13) BGBl 1957 scans:** no text layer, two-column small Antiqua, amending instructions, and an embedded form (A34 p. 12).
5. **B02 UStAE:** 884 pages; about 8,700 superscript Satz numbers glued to words; a margin page label off by 24; letter-spaced Beispiel labels; vector flowcharts; footnotes carrying Anwendungsregelungen.
6. **B24 Siemens Report:** rotated vertical table headers (EU Taxonomy), mixed portrait and landscape, very wide multi-level financial tables, 134 fonts.
7. **B09 PAP Lohnsteuer 2026:** the core logic lives only in vector flowcharts, and the 2026 changes are shown only by change bars and underlines.
8. **B10 Anleitung ESt 2025:** three-zone layout (marginal headings, two columns, right-margin "Zeile" anchors); green colour marks new content.
9. **A18 MwStSystRL:** two-column OJ with per-column footnotes, 38 landscape pages of a sparse 5-column correspondence table, and an outdated original text.
10. **B28 [redacted: personal data] & Schwartz JA:** born-digital mixed with scanned pages (p. 16, pp. 48–50); Anlagenspiegel three-row groups; trailing-minus numbers; Übertrag rows.

Close runners-up:
- **C15:** dropped "ti" ligatures (109 broken words).
- **A28:** fake-bold Leitsätze, garbled.
- **B15:** Bescheid not extractable.
- **C02:** many sub-documents in two columns with leaking margin codes.
- **B11 / B12:** Kennzahl forms.
- **B01:** country table spanning pages, with bold-encoded changes.

---

## 3. Dataset-wide issues

### 3.1 Running headers and footers (repeated on every page)

| Source | Pattern |
|---|---|
| GII DE | 2 lines "Ein Service des Bundesministerium der Justiz … www.gesetze-im-internet.de" + "- Seite x von N -" |
| GII EN | "Service provided by the Federal Ministry …" + "Page x of N" |
| BFH | "Seite x von N" |
| BAG | header "- n - <Az>" + footer "ECLI:… - n -" |
| BGH | "- n -" |
| BVerfG | "n/N" |
| OJ (old) | mirrored "date \| DE \| Amtsblatt … \| L 119/n" |
| OJ (new) | "ABl. L vom …" + ELI footer |
| BGBl | header with BGBl page + Bundesanzeiger footer and logo |
| Unternehmensregister (B27) | 3-line footer |
| Report navigation | B25 nav bar, B26 sidebar |
| Firm logos | BMF, BStBK, DSK, DB, IHK, [redacted: personal data], RLT, va-Q-tec |
| Templates | "Stand … Seite n von N" footers; C19 has 4 lines per page |

The header/footer candidates detected for every file are in `auto_stats.json` (`headers`, `footers`).

### 3.2 Printed page ≠ PDF page

- BAG: printed = PDF − 1.
- UStAE: printed = PDF − 24.
- BGBl and OJ: official pages (2294+, L 347/24).
- C01: Roman page numbers in the Anlagen.
- B16: "2 (1)".
- B29: "Anlage II/1 Seite 7".
- B30 / B31: "45•" in the statistical part.
- C02 / C04: several restarting paginations.
- B01: Anlage pages 2–7.

**Recommendation:** store both `pdf_page` and `printed_page` (or `official_page`) per chunk.

### 3.3 Hyphenation (line-end breaks per 1,000 words)

- **Hard hyphen "-":**
  - About 0 in GII statutes and BFH.
  - 18–31 in BGH, BAG and BVerfG.
  - 15–35 in two-column brochures and manuals: C05, C07, C24, B06, B19, B20.
  - A18: 410 breaks.
- **Soft hyphen U+00AD at line end:** A32 917, C05 339, B10 294, A17 179, A16 134, B25 85.
- **"¬" (U+00AC):** B33 OCR, 2,125.
- **False-positive risk** (real hyphens that must stay): compound dashes "Vor- und Nachläufe", B08 "Container, Transport-", and B28 trailing minus.

### 3.4 Superscripts and markers

- **Satz numbers:**
  - EStG (A04): orphan digit lines, about 2,700.
  - UStAE (B02): glued to words, about 8,700, plus orphan lines.
- **Footnote markers:**
  - Glued to numbers: "20251" (B02); loose after the sentence: "BIP. 30)" (B30).
  - Identical to Absatz numbers: "(4)" in A16 / A17.
  - Orphan superscript lines: B24 166, B25 234.
- **Fractions:** A12 "(10/10)".
- **Subscripts:** A28 "CO₂".

### 3.5 Ligatures and encoding

- **No mojibake, no U+FFFD, no "(cid:" anywhere.** Umlauts are correct in all born-digital files.
- **U+FB0x ligatures:** C03 (155) and C15 (117); fix with NFKC.
- **Dropped "ti" ligature:** C15, 109 broken words.
- **Fake-bold duplicated glyphs:** A28 pp. 1–3.
- **PUA glyphs** (Wingdings / Symbol bullets and icons): B02 67, B21 64, C02 60, B35 23, B26 21.
- **U+2011 non-breaking hyphens** in BFH ("‑‑FA‑‑").
- **Gender star "*innen":** B25 (891).
- **Number formats:** Swiss "500'000.00" (C25); trailing-minus (B28); parentheses negatives (B24); space thousands in old scans (B32 / B33).

### 3.6 OCR quality and the manifest's "partial" files

- **Truly OCR-dependent:** B18 (fair), B32 (poor), B33 (fair–good).
- **Need OCR despite a text layer:** B15 (Bescheid body) and B28 pp. 16, 48–50.
- **No text layer:** A13, A34, A35, C08, C20.
- **Manifest "partial" is misleading** for B02, B05, B20, B22, B24, B25, B26, B30, B31. These are full born-digital text; only covers, dividers or blank pages are image-only. B20 and B22 are **not** hidden-OCR scans.

### 3.7 Reading order

- **Two columns:** A18, A32, A33, C02, C05, C24, C29 p. 1, C23 p. 1, B11 / B12 Anleitungen, B10 (3 zones), A34 / A35 / A13 / B33 scans.
- **Three columns:** C30 (landscape).
- **Margin numbers:**
  - Rn on the **right**: BAG, BVerfG.
  - Rn on the **left**: BGH, BFH, GoBD, BMF E-Rechnung, B35.
- **Marginalia and sidebars:** B10, B35, B26.
- **Landscape pages:** A18 (38), B24 (9), B26 (all), C30 (all).

### 3.8 Meaning carried by graphics only

- **Bold:** B01 changes, B03 inserted text.
- **Colour:**
  - Green: B10 new content, B15 relevant amounts.
  - Yellow: B19 changes, C14 / C15 placeholders.
  - Grey: C15 standard clauses.
- **Change bars:** B09.
- **Icons:** C06 / C21 UI steps.
- **Flowcharts:** B02, B09.
- **Charts:** B30 / B31, C01, B34.
- **Signatures and seals:** B23, B28 p. 16.

### 3.9 Duplicates, versions and metadata mismatches

- **Near-duplicates and twins:**
  - A11 ≈ A19.
  - A01 ↔ A14 (DE / EN, different Stand).
  - B30 ↔ B31 (DE / EN).
  - C06 ≈ C21 boilerplate.
  - C09 / C16 / C18 shared IHK boilerplate.
  - C23 ≈ A06 Anlage.
  - C29 p. 2 = p. 3.
- **Version chains:** B06 → B07; B21 → B20.
- **Metadata mismatches:**
  - B12 filename says 2025, content is 2026.
  - C09 / C16 filenames say 2024, content is Stand 1.1.2026.
  - C17 is a leaflet, not a template.
  - C25 is Swiss.
  - A18 is the unconsolidated 2006 text.
  - C27 and C12 are different VHB models.

### 3.10 Personal data

B28 (Steuernummer, signatures), B29 (partner names, bank accounts) and A20 / A21 (partly anonymised) need PII-aware handling in demos.

---

## 4. Raw recommendations for the design agents (not a strategy)

- **Route by family before parsing:**
  - F1, F3 (BFH) and F4 parse cleanly with a text layer plus regex structure.
  - F2, F10 and F11 need column-aware layout parsing.
  - F6, F7 and F8 need table-first extraction.
  - F12 needs OCR or HTR.
  - Per-page OCR is needed for B15 and B28.
- **Normalisation layer:**
  - NFKC (ligatures).
  - Joins for U+00AD, "-" and "¬" at line end, with a compound-dash exception list.
  - Strip PUA characters; map U+2011 to "-".
  - Strip superscript Satz numbers, or better convert them into Satz markers (A04, B02).
  - Detect and remove repeated header/footer lines while keeping the official page number.
  - Escape "*" in "*innen".
- **Margin-number capture:** attach Rn, Rz and Zeile labels by x-position (left or right margin) to the paragraph start. Never leave them inline.
- **Tables:**
  - Merge multi-page tables (A12, B01, B08, B14, B17, C10).
  - Propagate row-span or group labels (B01 country, B17 Bruttolohn, C10 Bezugsfertigkeit).
  - Treat lookup tables as row records rather than prose chunks.
- **Quoted foreign numbering** (quoted §§ inside decisions, BGBl amendments, C13 BGB Anlage, A03 / A06 Anlagen) needs namespacing so that citations don't resolve to the wrong law.
- **Content to drop or tag:** cover and blank pages; Stichwortverzeichnis and TOC (use them as structure hints only); IHK address lists; marketing (C28 p. 1); "Formular drucken" buttons.
- **Dedupe and link:** connect twins, versions and boilerplate (Section 3.9) so retrieval does not return the same passage twice.
