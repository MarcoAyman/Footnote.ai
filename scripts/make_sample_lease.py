# /// script
# requires-python = ">=3.11"
# dependencies = ["fpdf2"]
# ///
"""Generate the synthetic sample lease used in the demo.

Run with:  uv run scripts/make_sample_lease.py

The output (data/samples/Mietvertrag_Mueller.pdf) is a short, entirely
fictional German residential lease. Every page carries a synthetic label.
Paragraph 4 Abs. 1 (on PDF page 2) deliberately sets a tenant notice period of
six months, which conflicts with the statutory rule in section 573c Abs. 4 BGB,
so the demo can show a conflict. Output bytes are deterministic: fixed creation
date, core fonts, Latin-1 text only, no random values.
"""

from datetime import UTC, datetime
from pathlib import Path

from fpdf import FPDF

OUT = Path(__file__).resolve().parent.parent / "data" / "samples" / "Mietvertrag_Mueller.pdf"
LABEL = "SYNTHETISCHES BEISPIEL - keine echten Personen"

# Each inner list is one PDF page: (heading, [paragraph, ...]).
PAGES = [
    [
        (
            "WOHNRAUMMIETVERTRAG",
            [
                "zwischen Erika Musterfrau, Beispielweg 1, 00000 Musterstadt (Vermieterin)",
                "und Max Mueller, Beispielweg 2, 00000 Musterstadt (Mieter).",
            ],
        ),
        (
            "§ 1 Mietsache",
            [
                (
                    "(1) Vermietet wird die Wohnung im 2. Obergeschoss links, bestehend aus drei Zimmern, "
                    "Küche, Bad und Flur, mit einer Wohnfläche von 68 qm. Ein Kellerraum gehört zur Mietsache."
                ),
                (
                    "(2) Die Wohnung wird zu Wohnzwecken vermietet. Eine gewerbliche Nutzung bedarf der "
                    "schriftlichen Zustimmung der Vermieterin."
                ),
            ],
        ),
        (
            "§ 2 Mietzeit",
            [
                "(1) Das Mietverhältnis beginnt am 01.01.2027 und läuft auf unbestimmte Zeit.",
                "(2) Die Übergabe der Wohnung erfolgt am 01.01.2027 mit einem Übergabeprotokoll.",
            ],
        ),
        (
            "§ 3 Miete und Nebenkosten",
            [
                "(1) Die monatliche Grundmiete beträgt 820,00 EUR.",
                (
                    "(2) Auf die Betriebskosten wird eine monatliche Vorauszahlung von 180,00 EUR geleistet. "
                    "Über die Vorauszahlung wird jährlich nach § 556 BGB abgerechnet."
                ),
            ],
        ),
    ],
    [
        (
            "§ 4 Kündigung",
            [
                (
                    "§ 4 Abs. 1: Der Mieter kann das Mietverhältnis nur mit einer Kündigungsfrist von "
                    "sechs Monaten zum Ende eines Kalendermonats kündigen (Kündigungsfrist des Mieters: "
                    "sechs Monate)."
                ),
                "§ 4 Abs. 2: Für die Kündigung durch die Vermieterin gelten die gesetzlichen Fristen.",
                "§ 4 Abs. 3: Jede Kündigung bedarf der Schriftform.",
            ],
        ),
        (
            "§ 5 Kaution",
            [
                (
                    "§ 5 Abs. 1: Der Mieter leistet eine Kaution von drei Monatsmieten (Grundmiete), das sind "
                    "2.460,00 EUR. Die Kaution kann in drei gleichen Monatsraten gezahlt werden."
                ),
                "§ 5 Abs. 2: Die Vermieterin legt die Kaution getrennt von ihrem Vermögen verzinslich an.",
            ],
        ),
        (
            "§ 6 Schönheitsreparaturen",
            [
                (
                    "§ 6 Abs. 1: Die Vermieterin übernimmt die Schönheitsreparaturen. Der Mieter haftet nur "
                    "für Schäden, die er zu vertreten hat."
                ),
            ],
        ),
    ],
    [
        (
            "§ 7 Nutzung und Untervermietung",
            [
                "§ 7 Abs. 1: Haustiere außer Kleintieren bedürfen der Zustimmung der Vermieterin.",
                (
                    "§ 7 Abs. 2: Eine Untervermietung ganz oder teilweise ist nur mit vorheriger Erlaubnis der "
                    "Vermieterin zulässig."
                ),
            ],
        ),
        (
            "§ 8 Instandhaltung",
            [
                "§ 8 Abs. 1: Der Mieter zeigt Mängel der Mietsache unverzüglich an.",
                (
                    "§ 8 Abs. 2: Kleinreparaturen bis 100,00 EUR im Einzelfall und bis 8 % der Jahresgrundmiete "
                    "im Jahr trägt der Mieter."
                ),
            ],
        ),
        (
            "§ 9 Schlussbestimmungen",
            [
                "§ 9 Abs. 1: Änderungen und Ergänzungen dieses Vertrags bedürfen der Schriftform.",
                "§ 9 Abs. 2: Sollte eine Bestimmung unwirksam sein, bleibt der Vertrag im Übrigen wirksam.",
            ],
        ),
    ],
    [
        (
            "Unterschriften",
            [
                "Musterstadt, den 15.12.2026",
                "______________________________          ______________________________",
                "Erika Musterfrau (Vermieterin)               Max Mueller (Mieter)",
                "Alle Namen, Adressen und Beträge in diesem Dokument sind frei erfunden.",
            ],
        ),
    ],
]


class Lease(FPDF):
    """PDF with the synthetic-example label in the header of every page."""

    def header(self) -> None:
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(160, 0, 0)
        self.cell(0, 6, LABEL, align="C", new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.ln(4)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Helvetica", "", 8)
        self.cell(0, 6, f"{LABEL} - Seite {self.page_no()}", align="C")


class LeaseBuilder:
    """Builds the lease deterministically and writes it to OUT."""

    def build(self) -> None:
        pdf = Lease(format="A4")
        pdf.set_creation_date(datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC))
        pdf.set_title("Wohnraummietvertrag (synthetisches Beispiel)")
        pdf.set_author("Footnote.ai")
        pdf.set_auto_page_break(False)
        for page in PAGES:
            pdf.add_page()
            for head, paras in page:
                pdf.set_font("Helvetica", "B", 12)
                pdf.cell(0, 8, head, new_x="LMARGIN", new_y="NEXT")
                pdf.set_font("Helvetica", "", 10.5)
                for p in paras:
                    pdf.multi_cell(0, 5.5, p, new_x="LMARGIN", new_y="NEXT")
                    pdf.ln(1.5)
                pdf.ln(3)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        pdf.output(str(OUT))


if __name__ == "__main__":
    LeaseBuilder().build()
    print(f"wrote {OUT.name}")
