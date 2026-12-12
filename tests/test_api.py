"""Integration tests for FastAPI endpoints with mocked Gemini extractor."""

import csv
import io
from decimal import Decimal

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas import InvoiceData, LineItem


def _settings(rate_limit: int = 20) -> Settings:
    return Settings(
        gemini_api_key="test-key",
        gemini_model="gemini-4-hydrogen",
        gemini_fallback_model="gemini-3.5-flash-lite",
        max_file_bytes=10 * 1024 * 1024,
        max_text_bytes=200 * 1024,
        max_pdf_pages=10,
        max_image_dimension=2048,
        gemini_timeout_ms=45_000,
        rate_limit_per_minute=rate_limit,
        validate_rate_limit_per_minute=120,
        trust_proxy_hops=0,
    )


def _demo_extractor(doc, cfg) -> InvoiceData:
    return InvoiceData(
        vendor="ACME Supplies",
        invoice_number="INV-2041",
        date_raw="2026-11-18",
        currency="USD",
        line_items=[
            LineItem(description="Widgets", quantity=Decimal("4"), amount=Decimal("40.00")),
            LineItem(description="Cables", quantity=Decimal("2"), amount=Decimal("15.00")),
        ],
        tax=Decimal("5.00"),
        total=Decimal("62.00"),
    )


def test_root_and_health_and_security_headers():
    client = TestClient(create_app(settings=_settings(), extractor_fn=_demo_extractor))

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    root = client.get("/")
    assert root.status_code == 200
    assert "Invoice Data Extractor" in root.text
    assert root.headers["X-Content-Type-Options"] == "nosniff"
    assert root.headers["Referrer-Policy"] == "no-referrer"
    assert "Content-Security-Policy" in root.headers


def test_extract_demo_invoice_text():
    client = TestClient(create_app(settings=_settings(), extractor_fn=_demo_extractor))
    resp = client.post("/api/extract", data={"text": "ACME Supplies INV-2041 ..."})
    assert resp.status_code == 200
    assert resp.headers["Cache-Control"] == "no-store"

    body = resp.json()
    assert body["invoice"]["vendor"] == "ACME Supplies"
    assert body["invoice"]["date"] == "2026-11-18"
    assert body["validation"]["has_mismatch"] is True
    assert (
        body["validation"]["mismatch_reason"]
        == "Mismatch: items plus tax = 60.00, total reads 62.00. Flagged for human review before export."
    )


def test_extract_rejects_empty_and_disguised_file():
    client = TestClient(create_app(settings=_settings(), extractor_fn=_demo_extractor))

    empty = client.post("/api/extract", data={"text": "   "})
    assert empty.status_code == 400

    fake_pdf = client.post(
        "/api/extract",
        files={"file": ("evil.pdf", b"<html>not pdf</html>", "application/pdf")},
    )
    assert fake_pdf.status_code == 400


def test_extract_non_invoice_flagged():
    def non_invoice_extractor(doc, cfg):
        return InvoiceData(is_invoice=False)

    client = TestClient(create_app(settings=_settings(), extractor_fn=non_invoice_extractor))
    resp = client.post("/api/extract", data={"text": "Chocolate chip cookie recipe"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["validation"]["needs_review"] is True
    codes = {f["code"] for f in body["validation"]["flags"]}
    assert "not_an_invoice" in codes


def test_validate_and_export_revalidates_on_server():
    client = TestClient(create_app(settings=_settings(), extractor_fn=_demo_extractor))

    payload = {
        "vendor": "ACME Supplies",
        "invoice_number": "INV-2041",
        "date_raw": "2026-11-18",
        "currency": "USD",
        "line_items": [
            {"description": "Widgets", "quantity": 4, "unit_price": None, "amount": 40.0},
            {"description": "Cables", "quantity": 2, "unit_price": None, "amount": 15.0},
        ],
        "tax": 5.0,
        "total": 62.0,
    }
    val_resp = client.post("/api/validate", json=payload)
    assert val_resp.status_code == 200
    assert val_resp.json()["validation"]["has_mismatch"] is True

    # Export revalidates on server even without client sending flags
    exp_resp = client.post("/api/export", json=payload)
    assert exp_resp.status_code == 200
    assert exp_resp.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(exp_resp.content.decode("utf-8-sig"))))
    assert len(rows) == 2
    assert rows[0]["needs_review"] == "true"
    assert "60.00" in rows[0]["flags"]

    # Fixing total to 60.00 clears flag on export
    payload["total"] = 60.0
    clean_exp = client.post("/api/export", json=payload)
    clean_rows = list(csv.DictReader(io.StringIO(clean_exp.content.decode("utf-8-sig"))))
    assert clean_rows[0]["needs_review"] == "false"
    assert clean_rows[0]["flags"] == ""


def test_extract_rate_limit_enforced():
    client = TestClient(create_app(settings=_settings(rate_limit=2), extractor_fn=_demo_extractor))
    assert client.post("/api/extract", data={"text": "inv 1"}).status_code == 200
    assert client.post("/api/extract", data={"text": "inv 2"}).status_code == 200
    third = client.post("/api/extract", data={"text": "inv 3"})
    assert third.status_code == 429
    assert "Retry-After" in third.headers


def test_list_and_download_sample_files():
    client = TestClient(create_app(settings=_settings(), extractor_fn=_demo_extractor))

    listing = client.get("/api/samples")
    assert listing.status_code == 200
    samples = listing.json()["samples"]
    assert len(samples) == 15

    pdf_resp = client.get("/api/samples/06_cloudscale_digital.pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-")
    assert "attachment" in pdf_resp.headers["Content-Disposition"]

    png_resp = client.get("/api/samples/11_roast_receipt.png")
    assert png_resp.status_code == 200
    assert png_resp.content.startswith(b"\x89PNG\r\n\x1a\n")

    assert client.get("/api/samples/..%2F..%2Fapp%2Fmain.py").status_code in (400, 404)
    assert client.get("/api/samples/nonexistent.pdf").status_code == 404

