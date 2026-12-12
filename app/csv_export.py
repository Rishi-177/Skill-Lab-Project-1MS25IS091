"""UTF-8-SIG CSV exporter with formula neutralization on text cells only."""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Optional

from app.schemas import InvoiceData, ValidationResult

CSV_HEADERS = [
    "vendor",
    "invoice_number",
    "date_raw",
    "date",
    "currency",
    "line_no",
    "description",
    "quantity",
    "unit_price",
    "amount",
    "subtotal",
    "discount",
    "tax",
    "other_charges",
    "total",
    "needs_review",
    "flags",
]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def neutralize_formula_text(value: Optional[str]) -> str:
    """Neutralize spreadsheet formula injection in text cells only."""
    if value is None:
        return ""
    s = str(value)
    if not s:
        return ""
    stripped = s.lstrip(" \t\r\n")
    if s[0] in _FORMULA_PREFIXES or (stripped and stripped[0] in _FORMULA_PREFIXES):
        return "'" + s
    return s


def _format_money(value: Optional[Decimal]) -> str:
    """Format a monetary Decimal as a plain numeric string (negative numbers stay numbers)."""
    if value is None:
        return ""
    q = value.quantize(Decimal("0.01"))
    if value == q:
        return f"{q:.2f}"
    text = format(value.normalize(), "f")
    return "0.00" if text in ("-0", "-0.0", "0") else text


def _format_quantity(value: Optional[Decimal]) -> str:
    if value is None:
        return ""
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


def export_invoice_csv(invoice: InvoiceData, validation: ValidationResult) -> bytes:
    """Render validated invoice data as UTF-8-SIG CSV bytes."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(CSV_HEADERS)

    flags_summary = "; ".join(
        f"[{flag.severity.upper()}] {flag.message}" for flag in validation.flags
    )

    common_prefix = [
        neutralize_formula_text(invoice.vendor),
        neutralize_formula_text(invoice.invoice_number),
        neutralize_formula_text(invoice.date_raw),
        neutralize_formula_text(invoice.date),
        neutralize_formula_text(invoice.currency),
    ]
    common_suffix = [
        _format_money(invoice.subtotal),
        _format_money(invoice.discount),
        _format_money(invoice.tax),
        _format_money(invoice.other_charges),
        _format_money(invoice.total),
        "true" if validation.needs_review else "false",
        neutralize_formula_text(flags_summary),
    ]

    if invoice.line_items:
        for idx, item in enumerate(invoice.line_items, start=1):
            row = (
                common_prefix
                + [
                    str(idx),
                    neutralize_formula_text(item.description),
                    _format_quantity(item.quantity),
                    _format_money(item.unit_price),
                    _format_money(item.amount),
                ]
                + common_suffix
            )
            writer.writerow(row)
    else:
        row = common_prefix + ["", "", "", "", ""] + common_suffix
        writer.writerow(row)

    return buf.getvalue().encode("utf-8-sig")
