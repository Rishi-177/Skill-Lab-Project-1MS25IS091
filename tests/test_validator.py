"""Unit tests for the pure Decimal validation module."""

from decimal import Decimal

from app.schemas import InvoiceData, LineItem
from app.validator import parse_invoice_date, validate_invoice


def test_demo_acme_mismatch_exact_message():
    invoice = InvoiceData(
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
    normalized, result = validate_invoice(invoice)

    assert normalized.date == "2026-11-18"
    assert result.has_mismatch is True
    assert result.needs_review is True
    assert (
        result.mismatch_reason
        == "Mismatch: items plus tax = 60.00, total reads 62.00. Flagged for human review before export."
    )
    assert result.confidence_score == 0.75
    assert [f.code for f in result.flags] == ["total_mismatch"]


def test_clean_invoice_within_tolerance():
    invoice = InvoiceData(
        vendor="Clean Corp",
        invoice_number="INV-100",
        date_raw="Nov 18, 2026",
        currency="USD",
        line_items=[
            LineItem(description="Service A", quantity=Decimal("3"), unit_price=Decimal("10.00"), amount=Decimal("30.01")),
        ],
        subtotal=Decimal("30.02"),
        discount=Decimal("5.00"),
        tax=Decimal("2.50"),
        other_charges=Decimal("-1.50"),
        total=Decimal("26.02"),
    )
    normalized, result = validate_invoice(invoice)

    assert normalized.date == "2026-11-18"
    assert result.has_mismatch is False
    assert result.needs_review is False
    assert result.mismatch_reason is None
    assert result.confidence_score == 1.0
    assert result.flags == []


def test_tolerance_boundary_fails_above_002():
    invoice = InvoiceData(
        vendor="Boundary Co",
        invoice_number="B-1",
        date_raw="2026-11-18",
        currency="USD",
        line_items=[
            LineItem(description="Item", quantity=Decimal("1"), unit_price=Decimal("10.00"), amount=Decimal("10.00")),
        ],
        subtotal=Decimal("10.00"),
        total=Decimal("10.03"),
    )
    _, result = validate_invoice(invoice)

    assert result.has_mismatch is True
    assert [f.code for f in result.flags] == ["total_mismatch"]


def test_tax_included_replaces_total_error():
    invoice = InvoiceData(
        vendor="Bistro EU",
        invoice_number="BL-42",
        date_raw="18.11.2026",
        currency="EUR",
        line_items=[
            LineItem(description="Meal", quantity=Decimal("1"), unit_price=Decimal("100.00"), amount=Decimal("100.00")),
        ],
        subtotal=Decimal("100.00"),
        tax=Decimal("20.00"),
        total=Decimal("100.00"),
    )
    normalized, result = validate_invoice(invoice)

    assert normalized.date == "2026-11-18"
    assert result.has_mismatch is False
    assert result.needs_review is True
    assert [f.code for f in result.flags] == ["tax_included"]
    assert result.flags[0].severity == "warning"
    assert result.confidence_score == 0.9


def test_missing_required_fields_and_invalid_date():
    invoice = InvoiceData(
        vendor=None,
        invoice_number=None,
        date_raw="2026-02-30",
        currency=None,
        total=None,
    )
    normalized, result = validate_invoice(invoice)

    assert normalized.date is None
    codes = {f.code for f in result.flags}
    assert codes == {
        "missing_vendor",
        "missing_invoice_number",
        "invalid_date",
        "missing_total",
        "missing_currency",
    }
    # 4 errors (1.00) + 1 warning (0.10) -> clamped to 0.0
    assert result.confidence_score == 0.0


def test_ambiguous_date_and_line_math_and_unverifiable_total():
    parsed, is_ambig, is_invalid = parse_invoice_date("04/05/2026")
    assert parsed == "2026-04-05"
    assert is_ambig is True
    assert is_invalid is False

    invoice = InvoiceData(
        vendor="Parts Inc",
        invoice_number="P-9",
        date_raw="04/05/2026",
        currency="USD",
        line_items=[
            LineItem(description="Bolt", quantity=Decimal("5"), unit_price=Decimal("2.00"), amount=Decimal("11.00")),
        ],
        total=Decimal("11.00"),
    )
    _, result = validate_invoice(invoice)
    codes = [f.code for f in result.flags]
    assert "ambiguous_date" in codes
    assert "line_item_mismatch" in codes
    assert result.has_mismatch is True
    assert result.confidence_score == 0.8

    unverifiable = InvoiceData(
        vendor="Solo Corp",
        invoice_number="S-1",
        date_raw="2026-11-18",
        currency="USD",
        total=Decimal("50.00"),
    )
    _, res2 = validate_invoice(unverifiable)
    assert [f.code for f in res2.flags] == ["total_unverifiable"]
    assert res2.confidence_score == 0.9


def test_credit_note_negative_values_validate_cleanly():
    invoice = InvoiceData(
        vendor="Refund Co",
        invoice_number="CN-100",
        date_raw="2026-10-05",
        currency="USD",
        line_items=[
            LineItem(description="Return", quantity=Decimal("2"), unit_price=Decimal("-25.00"), amount=Decimal("-50.00")),
        ],
        subtotal=Decimal("-50.00"),
        tax=Decimal("-5.00"),
        total=Decimal("-55.00"),
    )
    _, result = validate_invoice(invoice)
    assert result.flags == []
    assert result.has_mismatch is False
    assert result.needs_review is False
    assert result.confidence_score == 1.0
