"""Unit tests for UTF-8-SIG CSV export and text-only formula neutralization."""

import csv
import io
from decimal import Decimal

from app.csv_export import export_invoice_csv, neutralize_formula_text
from app.schemas import InvoiceData, LineItem
from app.validator import validate_invoice


def test_csv_neutralizes_formulas_in_text_only_and_keeps_negative_numbers():
    invoice = InvoiceData(
        vendor="=HYPERLINK(\"http://evil\", \"ACME\")",
        invoice_number="+INV-9",
        date_raw="2026-11-18",
        currency="USD",
        line_items=[
            LineItem(
                description="@SUM(1+1) Widgets",
                quantity=Decimal("2"),
                unit_price=Decimal("25.00"),
                amount=Decimal("50.00"),
            ),
            LineItem(
                description="-Credit adjustment",
                quantity=Decimal("1"),
                unit_price=Decimal("-10.00"),
                amount=Decimal("-10.00"),
            ),
        ],
        subtotal=Decimal("40.00"),
        other_charges=Decimal("-5.00"),
        total=Decimal("35.00"),
    )
    normalized, validation = validate_invoice(invoice)
    raw_bytes = export_invoice_csv(normalized, validation)

    assert raw_bytes.startswith(b"\xef\xbb\xbf")  # UTF-8-SIG BOM
    text = raw_bytes.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))

    assert len(rows) == 2
    assert rows[0]["line_no"] == "1"
    assert rows[1]["line_no"] == "2"

    # Text cells neutralized
    assert rows[0]["vendor"].startswith("'=")
    assert rows[0]["invoice_number"].startswith("'+")
    assert rows[0]["description"].startswith("'@")
    assert rows[1]["description"].startswith("'-")

    # Negative numeric cells stay plain numbers without leading apostrophe
    assert rows[1]["unit_price"] == "-10.00"
    assert rows[1]["amount"] == "-10.00"
    assert rows[0]["other_charges"] == "-5.00"
    assert rows[0]["total"] == "35.00"
    assert rows[0]["needs_review"] == "false"


def test_csv_single_row_when_no_line_items_and_includes_flags():
    invoice = InvoiceData(
        vendor="ACME",
        invoice_number=None,
        date_raw="2026-11-18",
        currency="USD",
        line_items=[],
        total=Decimal("-20.00"),
    )
    normalized, validation = validate_invoice(invoice)
    raw_bytes = export_invoice_csv(normalized, validation)
    rows = list(csv.DictReader(io.StringIO(raw_bytes.decode("utf-8-sig"))))

    assert len(rows) == 1
    assert rows[0]["line_no"] == ""
    assert rows[0]["total"] == "-20.00"
    assert rows[0]["needs_review"] == "true"
    assert "Missing invoice number" in rows[0]["flags"]


def test_neutralize_leading_whitespace_and_tab():
    assert neutralize_formula_text("  =CMD()") == "'  =CMD()"
    assert neutralize_formula_text("\t1+1") == "'\t1+1"
    assert neutralize_formula_text("Normal Vendor") == "Normal Vendor"
