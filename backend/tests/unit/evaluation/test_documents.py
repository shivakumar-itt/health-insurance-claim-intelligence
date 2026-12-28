from __future__ import annotations

import base64
import re
import zlib
from typing import Final

from tests.evaluation.case_set import load_case_set
from tests.evaluation.documents import paper_page_texts, paper_pdf, policy_page_texts, policy_pdf
from tests.fixtures.synthetic_pdfs import SYNTHETIC_MARK

STREAM: Final = re.compile(rb"stream\r?\n(.*?)endstream", re.DOTALL)


def _page_streams(data: bytes) -> list[bytes]:
    """The decoded content streams (reportlab writes them as ASCII85 over Flate)."""
    return [
        zlib.decompress(base64.a85decode(raw.strip(), adobe=True)) for raw in STREAM.findall(data)
    ]


def _page_count(data: bytes) -> int:
    return data.count(b"/Type /Page\n") + data.count(b"/Type /Page ")


def test_policies_render_one_pdf_page_per_spec_page_and_identically_each_time() -> None:
    for spec in load_case_set().policies.values():
        data = policy_pdf(spec)
        assert data.startswith(b"%PDF")
        assert _page_count(data) == len(spec.pages)
        assert policy_pdf(spec) == data
        marked = [s for s in _page_streams(data) if SYNTHETIC_MARK.encode() in s]
        assert len(marked) == len(spec.pages)


def test_page_texts_follow_the_spec() -> None:
    case_set = load_case_set()
    spec = case_set.policies["P1"]
    texts = policy_page_texts(spec)
    assert len(texts) == len(spec.pages)
    assert "Policy number: SYN-P1-1001" in texts[0]
    assert "Cataract surgery | 24 months" in texts[2]
    paper = case_set.cases[0].papers[0]
    assert paper_page_texts(paper)[0].startswith(paper.title)
    assert _page_count(paper_pdf(paper)) == 1
