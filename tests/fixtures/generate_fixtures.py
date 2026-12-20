"""Regenerate the small ingestion fixtures used by the test suite.

The generated files are committed so tests do not need document-authoring
libraries at run time. Docling reads real pages from these files; the LlamaParse
fallback is faked at its HTTP boundary.

Run from the repository root:

    uv run python tests/fixtures/generate_fixtures.py
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FIXTURES = Path(__file__).resolve().parent


def make_pdf() -> None:
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(
        str(FIXTURES / "ada_sample.pdf"),
        pagesize=A4,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54,
    )
    table = Table(
        [
            ["Structure", "Accès", "Insertion"],
            ["Liste", "O(n)", "O(1)"],
            ["Dictionnaire", "O(1)", "O(1)"],
        ],
        colWidths=[150, 100, 100],
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.75, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ]
        )
    )
    story = [
        Paragraph("ADA: Complexité des structures", styles["Title"]),
        Spacer(1, 12),
        Paragraph("Une liste chainee stocke des noeuds relies.", styles["BodyText"]),
        Spacer(1, 12),
        table,
        Spacer(1, 18),
        Paragraph("Formule: f(n) = n x f(n - 1)", styles["BodyText"]),
        PageBreak(),
        Paragraph("ADA: Récursion", styles["Title"]),
        Spacer(1, 12),
        Paragraph("Une fonction recursive s appelle elle-meme.", styles["BodyText"]),
        Spacer(1, 8),
        Paragraph("Cas de base et cas recursif.", styles["BodyText"]),
    ]
    document.build(story)


def make_docx() -> None:
    document = Document()
    document.add_heading("ADA: TD 1 — Boucles", level=1)
    document.add_paragraph("Une boucle for parcourt une sequence.")
    table = document.add_table(rows=3, cols=2)
    table.cell(0, 0).text = "Structure"
    table.cell(0, 1).text = "Complexité"
    table.cell(1, 0).text = "Liste"
    table.cell(1, 1).text = "O(n)"
    table.cell(2, 0).text = "Pile"
    table.cell(2, 1).text = "O(1)"
    document.save(FIXTURES / "ada_td.docx")


def make_pptx() -> None:
    presentation = Presentation()
    first = presentation.slides.add_slide(presentation.slide_layouts[5])
    first.shapes.title.text = "ADA: Dictionnaires"
    textbox = first.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1))
    textbox.text_frame.text = "Un dictionnaire associe des cles a des valeurs."
    textbox.text_frame.paragraphs[0].font.size = Pt(24)

    second = presentation.slides.add_slide(presentation.slide_layouts[5])
    second.shapes.title.text = "ADA: Complexité"
    textbox = second.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1))
    textbox.text_frame.text = "Acces moyen O(1)."
    textbox.text_frame.paragraphs[0].font.size = Pt(24)
    presentation.save(FIXTURES / "ada_slides.pptx")


def make_markdown() -> None:
    (FIXTURES / "ada_notes.md").write_text(
        """# ADA: Récursion

Une fonction récursive s'appelle elle-même jusqu'à atteindre un cas de base.

## Cas de base

Quand n = 0, la fonction retourne 1 sans nouvel appel récursif.

| Cas | Calcul |
| --- | --- |
| n = 0 | 1 |
| n > 0 | n x f(n - 1) |
""",
        encoding="utf-8",
    )


def make_image() -> None:
    image = Image.new("RGB", (1400, 800), "white")
    draw = ImageDraw.Draw(image)
    try:
        title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 54)
        body_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)
    except OSError:
        title_font = body_font = ImageFont.load_default()
    draw.text((70, 70), "ADA: Recursion", fill="black", font=title_font)
    draw.text(
        (70, 200),
        "Une fonction recursive s appelle elle-meme.",
        fill="black",
        font=body_font,
    )
    draw.text((70, 280), "Cas de base.", fill="black", font=body_font)
    image.save(FIXTURES / "ada_scan.png")


def main() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    make_pdf()
    make_docx()
    make_pptx()
    make_markdown()
    make_image()
    print(f"fixtures written to {FIXTURES}")


if __name__ == "__main__":
    main()
