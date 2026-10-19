"""PDF text extraction for notes: real PDFs built with reportlab (already a dependency), plus the refusals."""
import io

import pytest
from reportlab.pdfgen import canvas

from app.services.documents.pdf_text import PdfUnreadable, extract_pdf_text


def make_pdf(pages: list[str], title: str | None = None) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    if title:
        c.setTitle(title)
    for text in pages:
        if text:
            c.drawString(72, 720, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def test_text_comes_out_page_by_page_with_the_title():
    r = extract_pdf_text(make_pdf(["mTORC1 releases ULK1", "AMPK phosphorylates ULK1"], title="Autophagy review"))
    assert r.pages == 2
    assert "mTORC1 releases ULK1" in r.text and "AMPK phosphorylates ULK1" in r.text
    assert r.text.index("mTORC1") < r.text.index("AMPK")
    assert r.title == "Autophagy review"
    assert r.truncated is False


def test_a_pdf_with_no_text_is_still_accepted():
    r = extract_pdf_text(make_pdf(["", ""]))
    assert r.pages == 2 and r.text == ""


def test_a_file_that_is_not_a_pdf_is_refused():
    with pytest.raises(PdfUnreadable):
        extract_pdf_text(b"<html>not a pdf</html>")


def test_a_damaged_pdf_is_refused_without_a_crash():
    with pytest.raises(PdfUnreadable):
        extract_pdf_text(b"%PDF-1.4\nthis is not really a pdf body")


def test_the_text_is_cut_at_the_limit_and_flagged(monkeypatch):
    monkeypatch.setattr("app.services.documents.pdf_text.MAX_CHARS", 30)
    r = extract_pdf_text(make_pdf(["a" * 25, "b" * 25]))
    assert r.truncated is True and len(r.text) <= 60


def test_pages_beyond_the_page_limit_are_flagged(monkeypatch):
    monkeypatch.setattr("app.services.documents.pdf_text.MAX_PAGES", 2)
    r = extract_pdf_text(make_pdf(["one", "two", "three"]))
    assert r.pages == 3 and r.truncated is True and "three" not in r.text
