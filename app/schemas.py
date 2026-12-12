"""Pydantic v2 schemas for invoice extraction, validation, and API payloads."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer

_US_THOUSANDS_RE = re.compile(r"^-?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
_EU_THOUSANDS_RE = re.compile(r"^-?\d{1,3}(?:\.\d{3})+,\d+$")
_EU_COMMA_DECIMAL_RE = re.compile(r"^-?\d+,\d{1,4}$")


def parse_optional_decimal(value: Any) -> Optional[Decimal]:
    """Parse an optional numeric value into a finite Decimal without guessing."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid numeric value")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite Decimal value")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        d = Decimal(str(value))
        if not d.is_finite():
            raise ValueError("Non-finite float value")
        return d
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        if _US_THOUSANDS_RE.match(s):
            s = s.replace(",", "")
        elif _EU_THOUSANDS_RE.match(s):
            s = s.replace(".", "").replace(",", ".")
        elif _EU_COMMA_DECIMAL_RE.match(s):
            s = s.replace(",", ".")
        try:
            d = Decimal(s)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid numeric value: {value!r}") from exc
        if not d.is_finite():
            raise ValueError("Non-finite numeric value")
        return d
    raise ValueError(f"Unsupported numeric type: {type(value).__name__}")


def _serialize_decimal(value: Optional[Decimal]) -> Optional[float]:
    if value is None:
        return None
    return float(value)


def _clean_optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def _clean_currency(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip().upper()
    return s if s else None


MoneyDecimal = Annotated[
    Optional[Decimal],
    BeforeValidator(parse_optional_decimal),
    PlainSerializer(_serialize_decimal, return_type=Optional[float], when_used="json"),
]

CleanStr = Annotated[Optional[str], BeforeValidator(_clean_optional_str)]
CurrencyStr = Annotated[Optional[str], BeforeValidator(_clean_currency)]


class GeminiLineItem(BaseModel):
    """Line item schema sent to Gemini structured output."""

    model_config = ConfigDict(extra="ignore")

    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None


class GeminiInvoiceExtraction(BaseModel):
    """Structured output schema enforced on Gemini responses."""

    model_config = ConfigDict(extra="ignore")

    is_invoice: Optional[bool] = True
    vendor: Optional[str] = None
    invoice_number: Optional[str] = None
    date_raw: Optional[str] = None
    currency: Optional[str] = None
    line_items: list[GeminiLineItem] = Field(default_factory=list)
    subtotal: Optional[float] = None
    discount: Optional[float] = None
    tax: Optional[float] = None
    other_charges: Optional[float] = None
    total: Optional[float] = None


class LineItem(BaseModel):
    """Normalized invoice line item using Decimal precision."""

    model_config = ConfigDict(extra="forbid")

    description: CleanStr = None
    quantity: MoneyDecimal = None
    unit_price: MoneyDecimal = None
    amount: MoneyDecimal = None


class InvoiceData(BaseModel):
    """Canonical invoice model used across validation, UI editing, and export."""

    model_config = ConfigDict(extra="ignore")

    vendor: CleanStr = None
    invoice_number: CleanStr = None
    date_raw: CleanStr = None
    date: CleanStr = None
    currency: CurrencyStr = None
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: MoneyDecimal = None
    discount: MoneyDecimal = None
    tax: MoneyDecimal = None
    other_charges: MoneyDecimal = None
    total: MoneyDecimal = None
    is_invoice: bool = True


class ValidationFlag(BaseModel):
    """A single validation error or warning."""

    severity: Literal["error", "warning"]
    code: str
    message: str
    field: Optional[str] = None


class ValidationResult(BaseModel):
    """Validation output returned by the pure validation module."""

    flags: list[ValidationFlag]
    has_mismatch: bool
    mismatch_reason: Optional[str] = None
    needs_review: bool
    confidence_score: float


class SourceMetadata(BaseModel):
    """Metadata about how the uploaded or pasted document was ingested."""

    kind: Literal["text", "digital_pdf", "scanned_pdf", "image"]
    page_count: Optional[int] = None
    extracted_text: Optional[str] = None


class ExtractResponse(BaseModel):
    """Response payload for POST /api/extract."""

    invoice: InvoiceData
    validation: ValidationResult
    source: SourceMetadata


class ValidateResponse(BaseModel):
    """Response payload for POST /api/validate."""

    invoice: InvoiceData
    validation: ValidationResult
