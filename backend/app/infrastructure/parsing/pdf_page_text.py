"""Plain text of each PDF page, line by line, with Docling's page reader.

Used for plan documents: price tables need the lines exactly as printed. Nothing is recognised from
images, so a scanned page has no text. Docling is slow to import, so it is imported on first use.
"""

from __future__ import annotations

from io import BytesIO
from typing import Final

from app.core.errors import UnreadableDocumentError

STREAM_NAME: Final = "document.pdf"
UNREADABLE: Final = "The PDF could not be read"


class PdfPageText:
    def pages(self, data: bytes) -> tuple[str, ...]:
        from docling.backend.pypdfium2_backend import (  # noqa: PLC0415 - slow import
            PyPdfiumDocumentBackend,
        )
        from docling.datamodel.base_models import InputFormat  # noqa: PLC0415
        from docling.datamodel.document import InputDocument  # noqa: PLC0415
        from docling_core.types.doc.base import BoundingBox  # noqa: PLC0415

        document = InputDocument(
            path_or_stream=BytesIO(data),
            format=InputFormat.PDF,
            backend=PyPdfiumDocumentBackend,
            filename=STREAM_NAME,
        )
        backend = document._backend  # Docling offers no public accessor
        if not document.valid or not isinstance(backend, PyPdfiumDocumentBackend):
            raise UnreadableDocumentError(UNREADABLE)
        texts: list[str] = []
        try:
            for index in range(backend.page_count()):
                page = backend.load_page(index)
                size = page.get_size()
                box = BoundingBox(l=0, t=0, r=size.width, b=size.height)
                texts.append(page.get_text_in_rect(box))
                page.unload()
        finally:
            backend.unload()
        if not any(text.strip() for text in texts):
            raise UnreadableDocumentError(UNREADABLE)
        return tuple(texts)
