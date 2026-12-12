"""Verify all 15 synthetic sample invoices ingest cleanly and match expected validation."""

import json
from pathlib import Path

from app.config import get_settings
from app.ingest import prepare_file_input, prepare_text_input
from app.schemas import InvoiceData
from app.validator import validate_invoice

ROOT = Path(__file__).resolve().parent.parent
INVOICES_DIR = ROOT / "samples" / "invoices"
EXPECTED_DIR = ROOT / "samples" / "expected"


def test_fifteen_samples_present_and_ingest_and_validate():
    cfg = get_settings()
    invoice_files = sorted(p for p in INVOICES_DIR.iterdir() if p.is_file())
    assert len(invoice_files) == 15

    wrong_total_count = 0
    for inv_path in invoice_files:
        expected_path = EXPECTED_DIR / f"{inv_path.stem}.json"
        assert expected_path.exists(), f"Missing expected JSON for {inv_path.name}"

        expected_doc = json.loads(expected_path.read_text(encoding="utf-8"))
        expected_layout = expected_doc["layout"]

        if inv_path.suffix.lower() == ".txt":
            prepared = prepare_text_input(inv_path.read_text(encoding="utf-8"), cfg.max_text_bytes)
        else:
            prepared = prepare_file_input(
                inv_path.read_bytes(),
                cfg.max_file_bytes,
                cfg.max_pdf_pages,
                cfg.max_image_dimension,
            )

        assert prepared.kind == expected_layout

        inv_input = InvoiceData.model_validate(expected_doc["invoice"])
        inv_input.date = None  # Force Python validator to produce YYYY-MM-DD from date_raw
        normalized, validation = validate_invoice(inv_input)

        assert normalized.date == expected_doc["invoice"]["date"]
        exp_val = expected_doc["expected_validation"]
        assert validation.has_mismatch == exp_val["has_mismatch"], inv_path.name
        assert validation.needs_review == exp_val["needs_review"], inv_path.name

        actual_codes = sorted(f.code for f in validation.flags)
        assert actual_codes == sorted(exp_val["flag_codes"]), inv_path.name

        if "total_mismatch" in actual_codes:
            wrong_total_count += 1
        if "mismatch_reason" in exp_val:
            assert validation.mismatch_reason == exp_val["mismatch_reason"]

    assert wrong_total_count >= 3
