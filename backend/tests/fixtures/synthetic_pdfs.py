"""Synthetic test PDFs, generated in code. No real person, insurer or medical record.

Every value (names, policy numbers, waiting periods, limits) is invented for testing and is NOT a
regulatory or market value. Each page is marked SYNTHETIC.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Final

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

SYNTHETIC_MARK: Final = "SYNTHETIC TEST DOCUMENT - NOT A REAL POLICY"
POLICY_PAGE_COUNT: Final = 3
WAITING_PERIOD_PAGE: Final = 2
EXCLUSIONS_PAGE: Final = 3


@dataclass(frozen=True, slots=True)
class SyntheticPolicy:
    """Terms that differ between the two synthetic policies, so retrieval isolation is testable."""

    policy_number: str
    insurer: str
    specific_illness: str
    specific_illness_months: int
    unique_exclusion: str


POLICY_A: Final = SyntheticPolicy(
    policy_number="SYN-A-0001",
    insurer="Example Assurance (Synthetic)",
    specific_illness="Cataract surgery",
    specific_illness_months=24,
    unique_exclusion="Hair transplant procedures",
)
POLICY_B: Final = SyntheticPolicy(
    policy_number="SYN-B-0002",
    insurer="Sample Health Cover (Synthetic)",
    specific_illness="Knee replacement",
    specific_illness_months=36,
    unique_exclusion="Treatment at unregistered wellness retreats",
)


def _mark_page(canvas: Canvas, _doc: object) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.drawString(2 * cm, 1.2 * cm, SYNTHETIC_MARK)
    canvas.restoreState()


def policy_pdf(policy: SyntheticPolicy) -> bytes:
    """A three-page policy: schedule (p1), waiting periods with a table (p2), exclusions (p3)."""
    styles = getSampleStyleSheet()
    body, h1, h2 = styles["BodyText"], styles["Heading1"], styles["Heading2"]
    table = Table(
        [
            ["Treatment", "Waiting period (months)"],
            [policy.specific_illness, str(policy.specific_illness_months)],
            ["Hernia repair", str(policy.specific_illness_months)],
        ]
    )
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
    story = [
        Paragraph(f"{policy.insurer} - Health Insurance Policy", h1),
        Paragraph("Policy Schedule", h2),
        Paragraph(f"Policy number: {policy.policy_number}", body),
        Paragraph("Insured person: Test Person Alpha", body),
        Paragraph("Sum insured: INR 5,00,000", body),
        Paragraph("1. Definitions", h2),
        Paragraph(
            "Continuous cover means uninterrupted cover under this policy, "
            "renewed without a break.",
            body,
        ),
        PageBreak(),
        Paragraph("2. Waiting Periods", h1),
        Paragraph("2.1 Initial waiting period", h2),
        Paragraph(
            "Claims arising in the first 30 days of the first policy period are not payable, "
            "except claims arising from an accident.",
            body,
        ),
        Paragraph("2.2 Specific illness waiting period", h2),
        Paragraph(
            f"The treatments listed below are payable only after {policy.specific_illness_months} "
            "months of continuous cover from the first policy start date.",
            body,
        ),
        Spacer(1, 0.4 * cm),
        table,
        PageBreak(),
        Paragraph("3. Exclusions", h1),
        Paragraph(
            "We will not pay for cosmetic treatment, unless it is needed after an accident.", body
        ),
        Paragraph(f"We will not pay for: {policy.unique_exclusion}.", body),
        Paragraph("4. Room Rent", h2),
        Paragraph(
            "Room rent is payable up to the limit stated in the policy schedule per day.", body
        ),
    ]
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, title="Synthetic policy")
    document.build(story, onFirstPage=_mark_page, onLaterPages=_mark_page)
    return buffer.getvalue()


LONG_SECTION_CLAUSES: Final = 60


def long_section_pdf(clauses: int = LONG_SECTION_CLAUSES) -> bytes:
    """One heading followed by far more text than fits in one chunk, to force splitting."""
    styles = getSampleStyleSheet()
    story: list[Flowable] = [Paragraph("5. General Conditions", styles["Heading1"])]
    story += [
        Paragraph(
            f"5.{n} The insured person must tell us about condition number {n} in writing within "
            "the time stated in the schedule, and must give us every document we reasonably ask "
            "for, so that we can assess the claim fairly and without delay.",
            styles["BodyText"],
        )
        for n in range(1, clauses + 1)
    ]
    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title="Synthetic conditions").build(
        story, onFirstPage=_mark_page, onLaterPages=_mark_page
    )
    return buffer.getvalue()


SCANNED_TEXT: Final = "Room rent limit is two thousand rupees per day"
SCAN_SIZE: Final = (1700, 400)
SCAN_FONT_SIZE: Final = 56
SCAN_MARGIN: Final = 60


def scanned_page_pdf(text: str = SCANNED_TEXT) -> bytes:
    """A one-page PDF whose only content is a picture of text (no text layer): needs OCR."""
    image = Image.new("RGB", SCAN_SIZE, "white")
    ImageDraw.Draw(image).text(
        (SCAN_MARGIN, SCAN_MARGIN), text, fill="black", font=ImageFont.load_default(SCAN_FONT_SIZE)
    )
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    width, _height = A4
    canvas.drawImage(
        ImageReader(image), 1 * cm, 20 * cm, width=width - 2 * cm, preserveAspectRatio=True
    )
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def claim_paper_pdf(title: str, lines: tuple[str, ...]) -> bytes:
    """A one-page synthetic claim paper (claim form, bill, letter) with the given lines."""
    styles = getSampleStyleSheet()
    story: list[Flowable] = [Paragraph(title, styles["Heading1"])]
    story += [Paragraph(line, styles["BodyText"]) for line in lines]
    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=title).build(
        story, onFirstPage=_mark_page, onLaterPages=_mark_page
    )
    return buffer.getvalue()
