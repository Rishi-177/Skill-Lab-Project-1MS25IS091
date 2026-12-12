"""FastAPI server for Invoice Data Extractor."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import Settings, get_settings
from app.csv_export import export_invoice_csv
from app.extractor import ExtractionError, extract_invoice_with_gemini
from app.ingest import IngestionError, PreparedDocument, prepare_file_input, prepare_text_input
from app.rate_limit import SlidingWindowRateLimiter, get_client_ip
from app.schemas import (
    ExtractResponse,
    InvoiceData,
    SourceMetadata,
    ValidateResponse,
)
from app.validator import validate_invoice

logger = logging.getLogger("invoice_extractor")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
SAMPLES_INVOICES_DIR = Path(__file__).resolve().parent.parent / "samples" / "invoices"
_SAFE_SAMPLE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

_SAMPLE_LABELS = {
    "01_acme_demo.txt": "01 · ACME Supplies (Text · Wrong total demo)",
    "02_northwind_clean.txt": "02 · Northwind Advisory (Text · Clean)",
    "03_bistro_vat_included.txt": "03 · Bistro Lumiere (Text · Tax included)",
    "04_apex_credit_note.txt": "04 · Apex Hardware (Text · Credit note)",
    "05_ambiguous_date_wrong_total.txt": "05 · Valley Courier (Text · Ambiguous date & wrong total)",
    "06_cloudscale_digital.pdf": "06 · CloudScale SaaS (Digital PDF · Clean)",
    "07_metro_wrong_subtotal.pdf": "07 · Metro Office Depot (Digital PDF · Wrong subtotal & total)",
    "08_pacific_multipage.pdf": "08 · Pacific Freight (Digital PDF · 2 pages)",
    "09_summit_scanned_wrong_math.pdf": "09 · Summit Builders (Scanned PDF · Wrong line & total)",
    "10_oakwood_scanned.pdf": "10 · Oakwood Dental (Scanned PDF · Clean GBP)",
    "11_roast_receipt.png": "11 · Roast & Crumb Cafe (Receipt PNG · Clean)",
    "12_redwood_freight.jpg": "12 · Redwood Print Studio (Invoice JPG · Clean)",
    "13_harbor_wrong_total.png": "13 · Harbor Stationery (Invoice PNG · Wrong total)",
    "14_atelier_eur_comma.jpg": "14 · Atelier Nord GmbH (Invoice JPG · European decimals)",
    "15_corner_missing_invnum.png": "15 · Corner Hardware (Receipt PNG · Missing invoice #)",
}

_SAMPLE_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".txt": "text/plain; charset=utf-8",
}

ExtractorCallable = Callable[[PreparedDocument, Settings], InvoiceData]


async def _read_upload_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file in chunks and abort immediately if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 64 * 1024
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise IngestionError("File exceeds the 10 MB size limit.", status_code=413)
        chunks.append(chunk)
    return b"".join(chunks)


def _safe_csv_filename(invoice_number: Optional[str]) -> str:
    if not invoice_number:
        return "invoice-export.csv"
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", invoice_number).strip("-")
    if not slug:
        return "invoice-export.csv"
    return f"invoice-{slug[:48]}.csv"


def create_app(
    settings: Optional[Settings] = None,
    extractor_fn: Optional[ExtractorCallable] = None,
) -> FastAPI:
    cfg = settings or get_settings()
    run_extractor: ExtractorCallable = extractor_fn or extract_invoice_with_gemini

    extract_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.rate_limit_per_minute,
        window_seconds=60,
    )
    validate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.validate_rate_limit_per_minute,
        window_seconds=60,
    )

    app = FastAPI(
        title="Invoice Data Extractor",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' blob: data:; "
            "frame-src 'self' blob:; "
            "object-src 'self' blob:; "
            "connect-src 'self'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.api_route("/health", methods=["GET", "HEAD"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.api_route("/", methods=["GET", "HEAD"])
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/samples")
    async def list_samples() -> dict[str, list[dict[str, object]]]:
        if not SAMPLES_INVOICES_DIR.exists():
            return {"samples": []}
        items = []
        for path in sorted(SAMPLES_INVOICES_DIR.iterdir()):
            if path.is_file() and path.suffix.lower() in _SAMPLE_MEDIA_TYPES:
                items.append(
                    {
                        "filename": path.name,
                        "label": _SAMPLE_LABELS.get(path.name, path.name),
                        "format": path.suffix.lstrip(".").lower(),
                        "size_bytes": path.stat().st_size,
                    }
                )
        return {"samples": items}

    @app.get("/api/samples/{filename}")
    async def download_sample(filename: str) -> FileResponse:
        if not _SAFE_SAMPLE_NAME_RE.fullmatch(filename):
            raise HTTPException(status_code=400, detail="Invalid sample filename.")
        base_dir = SAMPLES_INVOICES_DIR.resolve()
        candidate = (base_dir / filename).resolve()
        if candidate.parent != base_dir or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Sample file not found.")
        media_type = _SAMPLE_MEDIA_TYPES.get(candidate.suffix.lower(), "application/octet-stream")
        return FileResponse(
            candidate,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{candidate.name}"'},
        )

    @app.post("/api/extract", response_model=ExtractResponse)
    async def api_extract(
        request: Request,
        file: Optional[UploadFile] = File(default=None),
        text: Optional[str] = Form(default=None),
    ):
        client_ip = get_client_ip(request, cfg.trust_proxy_hops)
        allowed, retry_after = extract_limiter.check(client_ip)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please wait before extracting another invoice."},
                headers={"Retry-After": str(retry_after or 60)},
            )

        has_file = file is not None and bool(file.filename or file.size)
        has_text = text is not None and bool(text.strip())

        if not has_file and not has_text:
            raise HTTPException(
                status_code=400,
                detail="Please upload a PDF/PNG/JPG file or paste invoice text.",
            )

        try:
            if has_file and file is not None:
                raw_bytes = await _read_upload_bounded(file, cfg.max_file_bytes)
                prepared = prepare_file_input(
                    raw_bytes,
                    max_file_bytes=cfg.max_file_bytes,
                    max_pdf_pages=cfg.max_pdf_pages,
                    max_image_dim=cfg.max_image_dimension,
                )
            else:
                prepared = prepare_text_input(text or "", max_text_bytes=cfg.max_text_bytes)
        except IngestionError as exc:
            logger.info("Ingestion rejected kind=upload status=%s", exc.status_code)
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        finally:
            if file is not None:
                await file.close()

        try:
            extracted = run_extractor(prepared, cfg)
        except ExtractionError as exc:
            logger.warning("Extraction failed kind=%s status=%s", prepared.kind, exc.status_code)
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

        normalized_invoice, validation_result = validate_invoice(extracted)
        logger.info("Extraction completed kind=%s needs_review=%s", prepared.kind, validation_result.needs_review)

        return ExtractResponse(
            invoice=normalized_invoice,
            validation=validation_result,
            source=SourceMetadata(
                kind=prepared.kind,
                page_count=prepared.page_count,
                extracted_text=prepared.text if prepared.kind in ("text", "digital_pdf") else None,
            ),
        )

    @app.post("/api/validate", response_model=ValidateResponse)
    async def api_validate(request: Request, invoice: InvoiceData):
        client_ip = get_client_ip(request, cfg.trust_proxy_hops)
        allowed, retry_after = validate_limiter.check(client_ip)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please wait briefly."},
                headers={"Retry-After": str(retry_after or 60)},
            )

        normalized_invoice, validation_result = validate_invoice(invoice)
        return ValidateResponse(invoice=normalized_invoice, validation=validation_result)

    @app.post("/api/export")
    async def api_export(request: Request, invoice: InvoiceData):
        client_ip = get_client_ip(request, cfg.trust_proxy_hops)
        allowed, retry_after = validate_limiter.check(client_ip)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please wait briefly."},
                headers={"Retry-After": str(retry_after or 60)},
            )

        normalized_invoice, validation_result = validate_invoice(invoice)
        csv_bytes = export_invoice_csv(normalized_invoice, validation_result)
        filename = _safe_csv_filename(normalized_invoice.invoice_number)

        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return app


app = create_app()
