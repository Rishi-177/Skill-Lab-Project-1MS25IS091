"""Run `python -m eval` to measure per-field and per-layout extraction accuracy."""

from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from app.config import get_settings
from app.extractor import ExtractionError, extract_invoice_with_gemini
from app.ingest import PreparedDocument, prepare_file_input, prepare_text_input
from app.schemas import InvoiceData, parse_optional_decimal
from app.validator import validate_invoice

ROOT = Path(__file__).resolve().parent.parent
INVOICES_DIR = ROOT / "samples" / "invoices"
EXPECTED_DIR = ROOT / "samples" / "expected"

SCALAR_FIELDS = [
    "vendor",
    "invoice_number",
    "date",
    "currency",
    "subtotal",
    "discount",
    "tax",
    "other_charges",
    "total",
]


def _normalize_text(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    s = " ".join(val.strip().lower().split())
    return s if s else None


def _values_match(field: str, actual: Any, expected: Any) -> bool:
    if field in ("subtotal", "discount", "tax", "other_charges", "total", "quantity", "unit_price", "amount"):
        a = parse_optional_decimal(actual)
        b = parse_optional_decimal(expected)
        if a is None and b is None:
            return True
        if a is None or b is None:
            return False
        return abs(a - b) <= Decimal("0.01")

    if field == "currency":
        return _normalize_text(actual) == _normalize_text(expected)

    if field == "date":
        return actual == expected

    return _normalize_text(actual) == _normalize_text(expected)


def _line_items_match(actual_items: list[dict[str, Any]], expected_items: list[dict[str, Any]]) -> bool:
    if len(actual_items) != len(expected_items):
        return False
    for act, exp in zip(actual_items, expected_items):
        if not _values_match("description", act.get("description"), exp.get("description")):
            return False
        if not _values_match("quantity", act.get("quantity"), exp.get("quantity")):
            return False
        if not _values_match("unit_price", act.get("unit_price"), exp.get("unit_price")):
            return False
        if not _values_match("amount", act.get("amount"), exp.get("amount")):
            return False
    return True


def _load_prepared_document(invoice_path: Path, cfg) -> PreparedDocument:
    if invoice_path.suffix.lower() == ".txt":
        return prepare_text_input(
            invoice_path.read_text(encoding="utf-8"),
            max_text_bytes=cfg.max_text_bytes,
        )
    return prepare_file_input(
        invoice_path.read_bytes(),
        max_file_bytes=cfg.max_file_bytes,
        max_pdf_pages=cfg.max_pdf_pages,
        max_image_dim=cfg.max_image_dimension,
    )


def run_eval() -> int:
    cfg = get_settings()
    if not cfg.gemini_api_key:
        print(
            "Error: GEMINI_API_KEY is not set. Live extraction evaluation requires a real Gemini API key.",
            file=sys.stderr,
        )
        return 1

    invoice_files = sorted(p for p in INVOICES_DIR.iterdir() if p.is_file())
    if not invoice_files:
        print(f"No sample invoices found in {INVOICES_DIR}", file=sys.stderr)
        return 1

    field_hits: dict[str, int] = defaultdict(int)
    field_totals: dict[str, int] = defaultdict(int)
    layout_hits: dict[str, int] = defaultdict(int)
    layout_totals: dict[str, int] = defaultdict(int)
    sample_failures: list[str] = []

    started = time.monotonic()

    for inv_path in invoice_files:
        expected_path = EXPECTED_DIR / f"{inv_path.stem}.json"
        if not expected_path.exists():
            print(f"Skipping {inv_path.name}: missing {expected_path.name}", file=sys.stderr)
            continue

        expected_doc = json.loads(expected_path.read_text(encoding="utf-8"))
        expected_inv = expected_doc["invoice"]
        expected_val = expected_doc["expected_validation"]
        layout = expected_doc.get("layout", "unknown")

        prepared = _load_prepared_document(inv_path, cfg)

        try:
            extracted: InvoiceData = extract_invoice_with_gemini(prepared, cfg)
            normalized, validation = validate_invoice(extracted)
        except ExtractionError as exc:
            sample_failures.append(f"{inv_path.name}: extraction error ({exc.message})")
            for f in SCALAR_FIELDS + ["line_items", "has_mismatch", "needs_review"]:
                field_totals[f] += 1
                layout_totals[layout] += 1
            continue

        actual_dict = normalized.model_dump(mode="json")

        for field in SCALAR_FIELDS:
            field_totals[field] += 1
            layout_totals[layout] += 1
            if _values_match(field, actual_dict.get(field), expected_inv.get(field)):
                field_hits[field] += 1
                layout_hits[layout] += 1
            else:
                sample_failures.append(
                    f"{inv_path.name} [{field}]: got {actual_dict.get(field)!r}, expected {expected_inv.get(field)!r}"
                )

        field_totals["line_items"] += 1
        layout_totals[layout] += 1
        if _line_items_match(actual_dict.get("line_items", []), expected_inv.get("line_items", [])):
            field_hits["line_items"] += 1
            layout_hits[layout] += 1
        else:
            sample_failures.append(f"{inv_path.name} [line_items]: line items differed")

        field_totals["has_mismatch"] += 1
        layout_totals[layout] += 1
        if validation.has_mismatch == expected_val["has_mismatch"]:
            field_hits["has_mismatch"] += 1
            layout_hits[layout] += 1

        field_totals["needs_review"] += 1
        layout_totals[layout] += 1
        if validation.needs_review == expected_val["needs_review"]:
            field_hits["needs_review"] += 1
            layout_hits[layout] += 1

    elapsed = time.monotonic() - started
    total_hits = sum(field_hits.values())
    total_checks = sum(field_totals.values())
    overall_pct = (100.0 * total_hits / total_checks) if total_checks else 0.0

    print(f"Invoice Extraction Eval ({len(invoice_files)} samples, model={cfg.gemini_model}, {elapsed:.1f}s)")
    print("-" * 64)
    print("Per-Field Accuracy:")
    for field in SCALAR_FIELDS + ["line_items", "has_mismatch", "needs_review"]:
        tot = field_totals[field]
        hit = field_hits[field]
        pct = (100.0 * hit / tot) if tot else 0.0
        print(f"  {field:<16} {hit:>2}/{tot:<2} ({pct:5.1f}%)")

    print("\nPer-Layout Accuracy:")
    for layout in sorted(layout_totals.keys()):
        tot = layout_totals[layout]
        hit = layout_hits[layout]
        pct = (100.0 * hit / tot) if tot else 0.0
        print(f"  {layout:<16} {hit:>2}/{tot:<2} ({pct:5.1f}%)")

    print("-" * 64)
    print(f"Overall Accuracy: {total_hits}/{total_checks} ({overall_pct:.1f}%)")

    if sample_failures:
        print("\nDiscrepancies:")
        for line in sample_failures:
            print(f"  - {line}")

    return 0


if __name__ == "__main__":
    raise SystemExit(run_eval())
