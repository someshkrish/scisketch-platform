"""POST /internal/pdf/text -- the plain text of a PDF, for Spring's notes feature.

The request body IS the PDF (content-type application/pdf), so no multipart parser is needed. Internal-only: the same
signed-token caller check as every other route here.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.dependencies.auth import require_caller
from app.services.documents.pdf_text import MAX_PDF_BYTES, PdfUnreadable, extract_pdf_text

router = APIRouter(dependencies=[Depends(require_caller("scisketch-server"))], tags=["documents"])


@router.post("/internal/pdf/text")
async def pdf_text(request: Request) -> dict:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="That PDF is too large.")
    data = await request.body()
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="That PDF is too large.")
    try:
        result = await run_in_threadpool(extract_pdf_text, data)
    except PdfUnreadable as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"pages": result.pages, "text": result.text, "truncated": result.truncated, "title": result.title}
