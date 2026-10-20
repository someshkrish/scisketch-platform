"""Plain text out of an uploaded PDF, for Spring's notes feature.

PDFs come from outside, so they are parsed here (a worker with no database and no user data) rather than inside the
main API. Every limit below keeps one hostile or huge file from tying the worker up: a size cap, a page cap, a text
cap, and nothing is ever executed or fetched (pypdf reads the file; it does not run scripts or follow links).
"""
from __future__ import annotations

import io
from dataclasses import dataclass

MAX_PDF_BYTES = 30 * 1024 * 1024
MAX_PAGES = 300
MAX_CHARS = 200_000


class PdfUnreadable(Exception):
    """Not a PDF, damaged, or password-protected. The message is safe to show the user."""


@dataclass(frozen=True)
class PdfText:
    pages: int
    text: str
    truncated: bool   # more pages or more text existed than the limits allow
    title: str


def extract_pdf_text(data: bytes) -> PdfText:
    if not data.lstrip()[:5] == b"%PDF-":
        raise PdfUnreadable("That file is not a PDF.")
    from pypdf import PdfReader  # imported here: only PDF requests pay for it
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfUnreadable("That PDF is password-protected.")
        total = len(reader.pages)
        parts: list[str] = []
        size = 0
        truncated = total > MAX_PAGES
        for index in range(min(total, MAX_PAGES)):
            try:
                page_text = reader.pages[index].extract_text() or ""
            except Exception:  # noqa: BLE001 - one bad page must not lose the others
                page_text = ""
            page_text = page_text.strip()
            if not page_text:
                continue
            if size + len(page_text) > MAX_CHARS:
                parts.append(page_text[: MAX_CHARS - size])
                truncated = True
                break
            parts.append(page_text)
            size += len(page_text) + 2
        title = ""
        try:
            title = (reader.metadata.title or "").strip() if reader.metadata else ""
        except Exception:  # noqa: BLE001 - metadata is optional
            title = ""
        return PdfText(pages=total, text="\n\n".join(parts), truncated=truncated, title=title[:300])
    except PdfUnreadable:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        raise PdfUnreadable("That PDF could not be read.") from exc
