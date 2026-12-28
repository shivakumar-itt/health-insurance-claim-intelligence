"""Synthetic PDFs for the evaluation set, rendered from cases.yaml.

Each policy page in the file becomes one PDF page, so labelled page numbers are real page numbers.
Rendering is deterministic (reportlab ``invariant``): the same spec always gives the same bytes,
so a policy is indexed once and reused across runs. Every page carries a SYNTHETIC mark.
"""

from __future__ import annotations

from io import BytesIO
from typing import Final

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

from tests.evaluation.case_set import Block, PaperSpec, PolicySpec
from tests.fixtures.synthetic_pdfs import SYNTHETIC_MARK

MARK_FONT: Final = "Helvetica"
MARK_FONT_SIZE: Final = 8
TABLE_GRID_WIDTH: Final = 0.5
PAGE_SEPARATOR: Final = "\n\n"


def _mark_page(canvas: Canvas, _doc: object) -> None:
    canvas.saveState()
    canvas.setFont(MARK_FONT, MARK_FONT_SIZE)
    canvas.drawString(2 * cm, 1.2 * cm, SYNTHETIC_MARK)
    canvas.restoreState()


def _flowable(block: Block) -> Flowable:
    styles = getSampleStyleSheet()
    if block.h1 is not None:
        return Paragraph(block.h1, styles["Heading1"])
    if block.h2 is not None:
        return Paragraph(block.h2, styles["Heading2"])
    if block.p is not None:
        return Paragraph(block.p, styles["BodyText"])
    table = Table(block.table or [])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), TABLE_GRID_WIDTH, colors.black)]))
    return table


def _render(story: list[Flowable], title: str) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, title=title, invariant=True)
    document.build(story, onFirstPage=_mark_page, onLaterPages=_mark_page)
    return buffer.getvalue()


def policy_pdf(spec: PolicySpec) -> bytes:
    story: list[Flowable] = []
    for number, page in enumerate(spec.pages):
        if number:
            story.append(PageBreak())
        story.extend(_flowable(block) for block in page)
    return _render(story, spec.file_name)


def paper_pdf(spec: PaperSpec) -> bytes:
    """A one-page claim paper: a title and one paragraph per line."""
    story = [_flowable(Block(h1=spec.title)), *(_flowable(Block(p=line)) for line in spec.lines)]
    return _render(story, spec.title)


def _block_text(block: Block) -> str:
    if block.table is not None:
        return "\n".join(" | ".join(row) for row in block.table)
    return block.h1 or block.h2 or block.p or ""


def policy_page_texts(spec: PolicySpec) -> tuple[str, ...]:
    """Plain text of each page (paragraphs split by blank lines), for tests with a fake parser."""
    return tuple(PAGE_SEPARATOR.join(_block_text(block) for block in page) for page in spec.pages)


def paper_page_texts(spec: PaperSpec) -> tuple[str, ...]:
    return (PAGE_SEPARATOR.join((spec.title, *spec.lines)),)
