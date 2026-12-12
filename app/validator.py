"""Pure invoice validation module using Decimal arithmetic (tolerance 0.02)."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Optional

from app.schemas import InvoiceData, ValidationFlag, ValidationResult

TOLERANCE = Decimal("0.02")

ISO_4217_CURRENCIES = {
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN",
    "BAM", "BBD", "BDT", "BGN", "BHD", "BIF", "BMD", "BND", "BOB", "BRL",
    "BSD", "BTN", "BWP", "BYN", "BZD", "CAD", "CDF", "CHF", "CLP", "CNY",
    "COP", "CRC", "CUP", "CVE", "CZK", "DJF", "DKK", "DOP", "DZD", "EGP",
    "ERN", "ETB", "EUR", "FJD", "FKP", "GBP", "GEL", "GHS", "GIP", "GMD",
    "GNF", "GTQ", "GYD", "HKD", "HNL", "HRK", "HTG", "HUF", "IDR", "ILS",
    "INR", "IQD", "IRR", "ISK", "JMD", "JOD", "JPY", "KES", "KGS", "KHR",
    "KMF", "KPW", "KRW", "KWD", "KYD", "KZT", "LAK", "LBP", "LKR", "LRD",
    "LSL", "LYD", "MAD", "MDL", "MGA", "MKD", "MMK", "MNT", "MOP", "MRU",
    "MUR", "MVR", "MWK", "MXN", "MYR", "MZN", "NAD", "NGN", "NIO", "NOK",
    "NPR", "NZD", "OMR", "PAB", "PEN", "PGK", "PHP", "PKR", "PLN", "PYG",
    "QAR", "RON", "RSD", "RUB", "RWF", "SAR", "SBD", "SCR", "SDG", "SEK",
    "SGD", "SHP", "SLE", "SLL", "SOS", "SRD", "SSP", "STN", "SYP", "SZL",
    "THB", "TJS", "TMT", "TND", "TOP", "TRY", "TTD", "TWD", "TZS", "UAH",
    "UGX", "USD", "UYU", "UZS", "VES", "VND", "VUV", "WST", "XAF", "XCD",
    "XOF", "XPF", "YER", "ZAR", "ZMW", "ZWL",
}

_ISO_DATE_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T\s].*)?$")
_NUMERIC_DATE_RE = re.compile(r"^(\d{1,2})([./-])(\d{1,2})\2(\d{2,4})$")
_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MONTH_NAME_FIRST_RE = re.compile(
    r"^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$", re.IGNORECASE
)
_DAY_MONTH_NAME_RE = re.compile(
    r"^(\d{1,2})(?:st|nd|rd|th)?[\s.-]+([A-Za-z]{3,9})\.?[\s,.-]+(\d{4})$", re.IGNORECASE
)
_YEAR_MONTH_NAME_RE = re.compile(
    r"^(\d{4})[\s.-]+([A-Za-z]{3,9})\.?[\s.-]+(\d{1,2})$", re.IGNORECASE
)


def _expand_year(year_num: int, raw_len: int) -> int:
    if raw_len == 2:
        return 2000 + year_num if year_num <= 69 else 1900 + year_num
    return year_num


def parse_invoice_date(raw: Optional[str]) -> tuple[Optional[str], bool, bool]:
    """Parse a printed date string into (YYYY-MM-DD, is_ambiguous, is_invalid).

    Returns (None, False, False) when raw is empty/None.
    """
    if raw is None or not raw.strip():
        return None, False, False

    s = re.sub(r"\s+", " ", raw.strip())

    # 1. YYYY-MM-DD or YYYY/MM/DD (with optional time suffix)
    m = _ISO_DATE_RE.match(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return dt.date(y, mo, d).isoformat(), False, False
        except ValueError:
            return None, False, True

    # 2. Month-name formats (e.g., "Nov 18, 2026", "18 Nov 2026", "2026 Nov 18")
    m = _MONTH_NAME_FIRST_RE.match(s)
    if m:
        month_num = _MONTH_MAP.get(m.group(1).lower())
        if month_num:
            try:
                return dt.date(int(m.group(3)), month_num, int(m.group(2))).isoformat(), False, False
            except ValueError:
                return None, False, True

    m = _DAY_MONTH_NAME_RE.match(s)
    if m:
        month_num = _MONTH_MAP.get(m.group(2).lower())
        if month_num:
            try:
                return dt.date(int(m.group(3)), month_num, int(m.group(1))).isoformat(), False, False
            except ValueError:
                return None, False, True

    m = _YEAR_MONTH_NAME_RE.match(s)
    if m:
        month_num = _MONTH_MAP.get(m.group(2).lower())
        if month_num:
            try:
                return dt.date(int(m.group(1)), month_num, int(m.group(3))).isoformat(), False, False
            except ValueError:
                return None, False, True

    # 3. Numeric A/B/Y, A-B-Y, A.B.Y
    m = _NUMERIC_DATE_RE.match(s)
    if m:
        a = int(m.group(1))
        sep = m.group(2)
        b = int(m.group(3))
        year_str = m.group(4)
        if len(year_str) not in (2, 4):
            return None, False, True
        y = _expand_year(int(year_str), len(year_str))

        mdy_valid: Optional[dt.date] = None
        dmy_valid: Optional[dt.date] = None
        try:
            mdy_valid = dt.date(y, a, b)
        except ValueError:
            pass
        try:
            dmy_valid = dt.date(y, b, a)
        except ValueError:
            pass

        if mdy_valid and dmy_valid:
            if a == b:
                return mdy_valid.isoformat(), False, False
            # Ambiguous between MM/DD and DD/MM
            preferred = dmy_valid if sep == "." else mdy_valid
            return preferred.isoformat(), True, False
        if mdy_valid:
            return mdy_valid.isoformat(), False, False
        if dmy_valid:
            return dmy_valid.isoformat(), False, False
        return None, False, True

    return None, False, True


def _validate_iso_date_str(date_str: str) -> Optional[str]:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_str):
        return None
    try:
        return dt.date.fromisoformat(date_str).isoformat()
    except ValueError:
        return None


def validate_invoice(invoice: InvoiceData) -> tuple[InvoiceData, ValidationResult]:
    """Validate an invoice purely using Decimal arithmetic and return normalized data + flags."""
    flags: list[ValidationFlag] = []
    normalized = invoice.model_copy(deep=True)

    # Non-invoice guard
    if not normalized.is_invoice:
        flags.append(
            ValidationFlag(
                severity="error",
                code="not_an_invoice",
                message="Document does not appear to be an invoice or receipt.",
            )
        )

    # Required text fields
    if not normalized.vendor:
        flags.append(
            ValidationFlag(
                severity="error",
                code="missing_vendor",
                message="Missing vendor name.",
                field="vendor",
            )
        )

    if not normalized.invoice_number:
        flags.append(
            ValidationFlag(
                severity="error",
                code="missing_invoice_number",
                message="Missing invoice number.",
                field="invoice_number",
            )
        )

    # Date resolution and validation
    if normalized.date is not None:
        confirmed = _validate_iso_date_str(normalized.date)
        if confirmed is None:
            normalized.date = None
            flags.append(
                ValidationFlag(
                    severity="error",
                    code="invalid_date",
                    message="Invalid date format; expected YYYY-MM-DD.",
                    field="date",
                )
            )
        else:
            normalized.date = confirmed
    elif normalized.date_raw:
        parsed_date, is_ambiguous, is_invalid = parse_invoice_date(normalized.date_raw)
        normalized.date = parsed_date
        if is_invalid:
            flags.append(
                ValidationFlag(
                    severity="error",
                    code="invalid_date",
                    message=f"Invalid date: '{normalized.date_raw}'.",
                    field="date",
                )
            )
        elif is_ambiguous:
            flags.append(
                ValidationFlag(
                    severity="warning",
                    code="ambiguous_date",
                    message=f"Ambiguous date '{normalized.date_raw}'; interpreted as {parsed_date}.",
                    field="date",
                )
            )
    else:
        flags.append(
            ValidationFlag(
                severity="error",
                code="missing_date",
                message="Missing invoice date.",
                field="date",
            )
        )

    # Total presence
    if normalized.total is None:
        flags.append(
            ValidationFlag(
                severity="error",
                code="missing_total",
                message="Missing total amount.",
                field="total",
            )
        )

    # Currency check (warning)
    if not normalized.currency:
        flags.append(
            ValidationFlag(
                severity="warning",
                code="missing_currency",
                message="Missing currency code.",
                field="currency",
            )
        )
    elif normalized.currency not in ISO_4217_CURRENCIES:
        flags.append(
            ValidationFlag(
                severity="warning",
                code="invalid_currency",
                message=f"Unrecognized currency '{normalized.currency}'; expected ISO 4217 code.",
                field="currency",
            )
        )

    # Line item arithmetic check: quantity x unit_price vs amount (warning)
    line_mismatch_messages: list[str] = []
    for idx, item in enumerate(normalized.line_items, start=1):
        if item.quantity is not None and item.unit_price is not None and item.amount is not None:
            expected_amt = item.quantity * item.unit_price
            if abs(expected_amt - item.amount) > TOLERANCE:
                msg = (
                    f"Line {idx}: quantity ({item.quantity}) x unit price ({item.unit_price}) "
                    f"= {expected_amt:.2f}, differs from amount ({item.amount:.2f})."
                )
                line_mismatch_messages.append(msg)
                flags.append(
                    ValidationFlag(
                        severity="warning",
                        code="line_item_mismatch",
                        message=msg,
                        field=f"line_items[{idx - 1}]",
                    )
                )

    # Sum of line item amounts
    line_sum: Optional[Decimal] = None
    if normalized.line_items and all(item.amount is not None for item in normalized.line_items):
        line_sum = sum((item.amount for item in normalized.line_items if item.amount is not None), Decimal("0"))

    # Subtotal vs sum of line amounts (error)
    subtotal_mismatch_msg: Optional[str] = None
    if normalized.subtotal is not None and line_sum is not None:
        if abs(normalized.subtotal - line_sum) > TOLERANCE:
            subtotal_mismatch_msg = (
                f"Subtotal ({normalized.subtotal:.2f}) differs from sum of line items ({line_sum:.2f})."
            )
            flags.append(
                ValidationFlag(
                    severity="error",
                    code="subtotal_mismatch",
                    message=subtotal_mismatch_msg,
                    field="subtotal",
                )
            )

    # Total vs base - discount + tax + other_charges (error, or warning if tax included / unverifiable)
    base = normalized.subtotal if normalized.subtotal is not None else line_sum
    total_mismatch_msg: Optional[str] = None

    if normalized.total is not None:
        if base is None:
            flags.append(
                ValidationFlag(
                    severity="warning",
                    code="total_unverifiable",
                    message="Total cannot be verified without subtotal or complete line item amounts.",
                    field="total",
                )
            )
        else:
            discount = normalized.discount or Decimal("0")
            tax = normalized.tax or Decimal("0")
            other = normalized.other_charges or Decimal("0")
            expected_total = base - discount + tax + other

            if abs(expected_total - normalized.total) > TOLERANCE:
                tax_included_total = base - discount + other
                if tax != Decimal("0") and abs(tax_included_total - normalized.total) <= TOLERANCE:
                    flags.append(
                        ValidationFlag(
                            severity="warning",
                            code="tax_included",
                            message=(
                                f"Tax ({tax:.2f}) appears included in prices: "
                                f"base without extra tax ({tax_included_total:.2f}) matches total ({normalized.total:.2f})."
                            ),
                            field="tax",
                        )
                    )
                else:
                    if discount == Decimal("0") and other == Decimal("0") and tax != Decimal("0"):
                        base_label = "items" if normalized.subtotal is None else "subtotal"
                        total_mismatch_msg = (
                            f"Mismatch: {base_label} plus tax = {expected_total:.2f}, "
                            f"total reads {normalized.total:.2f}. Flagged for human review before export."
                        )
                    elif discount == Decimal("0") and other == Decimal("0") and tax == Decimal("0"):
                        base_label = "items sum" if normalized.subtotal is None else "subtotal"
                        total_mismatch_msg = (
                            f"Mismatch: {base_label} = {expected_total:.2f}, "
                            f"total reads {normalized.total:.2f}. Flagged for human review before export."
                        )
                    else:
                        total_mismatch_msg = (
                            f"Mismatch: computed total = {expected_total:.2f}, "
                            f"total reads {normalized.total:.2f}. Flagged for human review before export."
                        )
                    flags.append(
                        ValidationFlag(
                            severity="error",
                            code="total_mismatch",
                            message=total_mismatch_msg,
                            field="total",
                        )
                    )

    has_mismatch = bool(total_mismatch_msg or subtotal_mismatch_msg or line_mismatch_messages)
    if total_mismatch_msg:
        mismatch_reason = total_mismatch_msg
    elif subtotal_mismatch_msg:
        mismatch_reason = f"Mismatch: {subtotal_mismatch_msg} Flagged for human review before export."
    elif line_mismatch_messages:
        mismatch_reason = f"Mismatch: {line_mismatch_messages[0]} Flagged for human review before export."
    else:
        mismatch_reason = None

    error_count = sum(1 for f in flags if f.severity == "error")
    warning_count = sum(1 for f in flags if f.severity == "warning")
    confidence = max(
        Decimal("0"),
        Decimal("1") - Decimal("0.25") * error_count - Decimal("0.10") * warning_count,
    )

    result = ValidationResult(
        flags=flags,
        has_mismatch=has_mismatch,
        mismatch_reason=mismatch_reason,
        needs_review=len(flags) > 0,
        confidence_score=float(confidence.quantize(Decimal("0.01"))),
    )
    return normalized, result
