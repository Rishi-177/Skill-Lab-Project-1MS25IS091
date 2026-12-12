"""Generate 15 synthetic invoices (text, digital PDF, scanned PDF, PNG, JPG) and expected JSON."""

from __future__ import annotations

import io
import json
import random
from pathlib import Path
from typing import Any

from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
INVOICES_DIR = ROOT / "invoices"
EXPECTED_DIR = ROOT / "expected"

SANS_REG = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
SANS_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
MONO_REG = "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"


def _font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(path, size=size)
    except OSError:
        return ImageFont.load_default()


def _write_text(name: str, content: str) -> None:
    (INVOICES_DIR / name).write_text(content, encoding="utf-8")


def _write_expected(stem: str, payload: dict[str, Any]) -> None:
    (EXPECTED_DIR / f"{stem}.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )


def _render_invoice_image(
    lines: list[tuple[str, bool]],
    *,
    width: int = 1000,
    bg: tuple[int, int, int] = (252, 251, 248),
    mono: bool = False,
    noisy: bool = False,
    tilt: float = 0.0,
) -> Image.Image:
    height = max(720, 120 + len(lines) * 38)
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    f_reg = _font(MONO_REG if mono else SANS_REG, 22)
    f_bold = _font(MONO_REG if mono else SANS_BOLD, 25)

    y = 56
    for text, is_bold in lines:
        draw.text((56, y), text, fill=(24, 24, 24), font=f_bold if is_bold else f_reg)
        y += 36

    if noisy:
        rng = random.Random(42)
        px = img.load()
        for _ in range(2500):
            nx = rng.randint(0, width - 1)
            ny = rng.randint(0, height - 1)
            px[nx, ny] = (170, 170, 170)

    if tilt != 0.0:
        img = img.rotate(tilt, expand=False, fillcolor=bg)

    return img


def _make_digital_pdf(path: Path, pages: list[list[str]]) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    for page_lines in pages:
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        for idx, line in enumerate(page_lines):
            if idx == 0:
                pdf.set_font("Helvetica", style="B", size=15)
            else:
                pdf.set_font("Courier" if "|" in line else "Helvetica", size=11)
            pdf.cell(0, 8, text=line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))


def _make_scanned_pdf(path: Path, lines: list[tuple[str, bool]], tilt: float = 1.2) -> None:
    img = _render_invoice_image(lines, width=1100, mono=False, noisy=True, tilt=tilt)
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=150.0)
    path.write_bytes(buf.getvalue())


def generate_all() -> None:
    INVOICES_DIR.mkdir(parents=True, exist_ok=True)
    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Text: ACME Supplies Demo (wrong total)
    _write_text(
        "01_acme_demo.txt",
        "\n".join([
            "ACME Supplies",
            "Invoice #: INV-2041",
            "Date: 2026-11-18",
            "Currency: USD",
            "",
            "Widgets x 4 = 40.00",
            "Cables x 2 = 15.00",
            "",
            "Tax: 5.00",
            "Total: 62.00",
        ]) + "\n",
    )
    _write_expected(
        "01_acme_demo",
        {
            "layout": "text",
            "invoice": {
                "vendor": "ACME Supplies",
                "invoice_number": "INV-2041",
                "date_raw": "2026-11-18",
                "date": "2026-11-18",
                "currency": "USD",
                "line_items": [
                    {"description": "Widgets", "quantity": 4.0, "unit_price": None, "amount": 40.0},
                    {"description": "Cables", "quantity": 2.0, "unit_price": None, "amount": 15.0},
                ],
                "subtotal": None,
                "discount": None,
                "tax": 5.0,
                "other_charges": None,
                "total": 62.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": True,
                "needs_review": True,
                "mismatch_reason": "Mismatch: items plus tax = 60.00, total reads 62.00. Flagged for human review before export.",
                "flag_codes": ["total_mismatch"],
            },
        },
    )

    # 2. Text: Clean services invoice with discount & tax
    _write_text(
        "02_northwind_clean.txt",
        "\n".join([
            "Northwind Advisory LLC",
            "Invoice Number: NW-2026-088",
            "Date: Nov 12, 2026",
            "Currency: USD",
            "",
            "Architecture Review | Qty: 6 | Unit Price: 150.00 | Amount: 900.00",
            "Security Audit Report | Qty: 1 | Unit Price: 450.00 | Amount: 450.00",
            "",
            "Subtotal: 1350.00",
            "Discount: 100.00",
            "Tax: 100.00",
            "Total: 1350.00",
        ]) + "\n",
    )
    _write_expected(
        "02_northwind_clean",
        {
            "layout": "text",
            "invoice": {
                "vendor": "Northwind Advisory LLC",
                "invoice_number": "NW-2026-088",
                "date_raw": "Nov 12, 2026",
                "date": "2026-11-12",
                "currency": "USD",
                "line_items": [
                    {"description": "Architecture Review", "quantity": 6.0, "unit_price": 150.0, "amount": 900.0},
                    {"description": "Security Audit Report", "quantity": 1.0, "unit_price": 450.0, "amount": 450.0},
                ],
                "subtotal": 1350.0,
                "discount": 100.0,
                "tax": 100.0,
                "other_charges": None,
                "total": 1350.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 3. Text: Tax-included receipt
    _write_text(
        "03_bistro_vat_included.txt",
        "\n".join([
            "Bistro Lumiere",
            "Receipt #: BL-4419",
            "Date: 18.11.2026",
            "Currency: EUR",
            "",
            "1 x Tasting Menu @ 65.00 = 65.00",
            "2 x Espresso @ 10.00 = 20.00",
            "",
            "Subtotal (VAT included): 85.00",
            "Included VAT (20%): 14.17",
            "Total Paid: 85.00",
        ]) + "\n",
    )
    _write_expected(
        "03_bistro_vat_included",
        {
            "layout": "text",
            "invoice": {
                "vendor": "Bistro Lumiere",
                "invoice_number": "BL-4419",
                "date_raw": "18.11.2026",
                "date": "2026-11-18",
                "currency": "EUR",
                "line_items": [
                    {"description": "Tasting Menu", "quantity": 1.0, "unit_price": 65.0, "amount": 65.0},
                    {"description": "Espresso", "quantity": 2.0, "unit_price": 10.0, "amount": 20.0},
                ],
                "subtotal": 85.0,
                "discount": None,
                "tax": 14.17,
                "other_charges": None,
                "total": 85.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": True,
                "flag_codes": ["tax_included"],
            },
        },
    )

    # 4. Text: Credit note (negative values)
    _write_text(
        "04_apex_credit_note.txt",
        "\n".join([
            "Apex Hardware Co.",
            "Credit Note: CN-9012",
            "Date: 2026-10-05",
            "Currency: USD",
            "",
            "Returned Server Rack Shelf | Qty: 2 | Unit Price: -60.00 | Amount: -120.00",
            "",
            "Subtotal: -120.00",
            "Tax: -12.00",
            "Total Credit: -132.00",
        ]) + "\n",
    )
    _write_expected(
        "04_apex_credit_note",
        {
            "layout": "text",
            "invoice": {
                "vendor": "Apex Hardware Co.",
                "invoice_number": "CN-9012",
                "date_raw": "2026-10-05",
                "date": "2026-10-05",
                "currency": "USD",
                "line_items": [
                    {"description": "Returned Server Rack Shelf", "quantity": 2.0, "unit_price": -60.0, "amount": -120.0},
                ],
                "subtotal": -120.0,
                "discount": None,
                "tax": -12.0,
                "other_charges": None,
                "total": -132.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 5. Text: Ambiguous date, missing currency, negative other_charges, wrong total
    _write_text(
        "05_ambiguous_date_wrong_total.txt",
        "\n".join([
            "Valley Courier Services",
            "Invoice No: VCS-712",
            "Date: 04/05/2026",
            "",
            "Same-Day Freight | Qty: 3 | Unit Price: 30.00 | Amount: 90.00",
            "Packaging Materials | Qty: 1 | Unit Price: 10.00 | Amount: 10.00",
            "",
            "Subtotal: 100.00",
            "Loyalty Rebate (other charges): -5.00",
            "Tax: 8.00",
            "Total: 110.00",
        ]) + "\n",
    )
    _write_expected(
        "05_ambiguous_date_wrong_total",
        {
            "layout": "text",
            "invoice": {
                "vendor": "Valley Courier Services",
                "invoice_number": "VCS-712",
                "date_raw": "04/05/2026",
                "date": "2026-04-05",
                "currency": None,
                "line_items": [
                    {"description": "Same-Day Freight", "quantity": 3.0, "unit_price": 30.0, "amount": 90.0},
                    {"description": "Packaging Materials", "quantity": 1.0, "unit_price": 10.0, "amount": 10.0},
                ],
                "subtotal": 100.0,
                "discount": None,
                "tax": 8.0,
                "other_charges": -5.0,
                "total": 110.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": True,
                "needs_review": True,
                "flag_codes": ["ambiguous_date", "missing_currency", "total_mismatch"],
            },
        },
    )

    # 6. Digital PDF: Clean SaaS invoice
    _make_digital_pdf(
        INVOICES_DIR / "06_cloudscale_digital.pdf",
        [[
            "CloudScale Infrastructure Inc.",
            "Invoice Number: CS-77310",
            "Issue Date: 2026-09-30",
            "Currency: USD",
            "------------------------------------------------------------",
            "Compute Cluster Nodes | Qty: 4 | Unit: 125.00 | Amt: 500.00",
            "Managed Object Storage | Qty: 2 | Unit: 45.00 | Amt: 90.00",
            "Dedicated Support Plan | Qty: 1 | Unit: 110.00 | Amt: 110.00",
            "------------------------------------------------------------",
            "Subtotal: 700.00",
            "Tax: 56.00",
            "Total Due: 756.00",
        ]],
    )
    _write_expected(
        "06_cloudscale_digital",
        {
            "layout": "digital_pdf",
            "invoice": {
                "vendor": "CloudScale Infrastructure Inc.",
                "invoice_number": "CS-77310",
                "date_raw": "2026-09-30",
                "date": "2026-09-30",
                "currency": "USD",
                "line_items": [
                    {"description": "Compute Cluster Nodes", "quantity": 4.0, "unit_price": 125.0, "amount": 500.0},
                    {"description": "Managed Object Storage", "quantity": 2.0, "unit_price": 45.0, "amount": 90.0},
                    {"description": "Dedicated Support Plan", "quantity": 1.0, "unit_price": 110.0, "amount": 110.0},
                ],
                "subtotal": 700.0,
                "discount": None,
                "tax": 56.0,
                "other_charges": None,
                "total": 756.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 7. Digital PDF: Wrong subtotal & wrong total
    _make_digital_pdf(
        INVOICES_DIR / "07_metro_wrong_subtotal.pdf",
        [[
            "Metro Office Depot",
            "Invoice #: MOD-5521",
            "Date: 15 Oct 2026",
            "Currency: USD",
            "------------------------------------------------------------",
            "Ergonomic Desk Chair | Qty: 2 | Unit: 220.00 | Amt: 440.00",
            "Monitor Arm Dual | Qty: 3 | Unit: 80.00 | Amt: 240.00",
            "------------------------------------------------------------",
            "Subtotal: 650.00",
            "Tax: 52.00",
            "Total: 715.00",
        ]],
    )
    _write_expected(
        "07_metro_wrong_subtotal",
        {
            "layout": "digital_pdf",
            "invoice": {
                "vendor": "Metro Office Depot",
                "invoice_number": "MOD-5521",
                "date_raw": "15 Oct 2026",
                "date": "2026-10-15",
                "currency": "USD",
                "line_items": [
                    {"description": "Ergonomic Desk Chair", "quantity": 2.0, "unit_price": 220.0, "amount": 440.0},
                    {"description": "Monitor Arm Dual", "quantity": 3.0, "unit_price": 80.0, "amount": 240.0},
                ],
                "subtotal": 650.0,
                "discount": None,
                "tax": 52.0,
                "other_charges": None,
                "total": 715.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": True,
                "needs_review": True,
                "flag_codes": ["subtotal_mismatch", "total_mismatch"],
            },
        },
    )

    # 8. Digital PDF: 2-page multipage invoice
    _make_digital_pdf(
        INVOICES_DIR / "08_pacific_multipage.pdf",
        [
            [
                "Pacific Freight Logistics",
                "Invoice Number: PFL-3094",
                "Date: 2026-11-01",
                "Currency: CAD",
                "Page 1 of 2",
                "------------------------------------------------------------",
                "Container Drayage | Qty: 2 | Unit: 400.00 | Amt: 800.00",
                "Customs Brokerage | Qty: 1 | Unit: 150.00 | Amt: 150.00",
                "Pallet Wrapping | Qty: 5 | Unit: 20.00 | Amt: 100.00",
            ],
            [
                "Pacific Freight Logistics (Continued)",
                "Invoice Number: PFL-3094 - Page 2 of 2",
                "------------------------------------------------------------",
                "Cold Storage Holding | Qty: 2 | Unit: 75.00 | Amt: 150.00",
                "Port Handling Fee | Qty: 1 | Unit: 50.00 | Amt: 50.00",
                "------------------------------------------------------------",
                "Subtotal: 1250.00",
                "Fuel Surcharge (Other Charges): 35.00",
                "Tax: 64.25",
                "Total: 1349.25",
            ],
        ],
    )
    _write_expected(
        "08_pacific_multipage",
        {
            "layout": "digital_pdf",
            "invoice": {
                "vendor": "Pacific Freight Logistics",
                "invoice_number": "PFL-3094",
                "date_raw": "2026-11-01",
                "date": "2026-11-01",
                "currency": "CAD",
                "line_items": [
                    {"description": "Container Drayage", "quantity": 2.0, "unit_price": 400.0, "amount": 800.0},
                    {"description": "Customs Brokerage", "quantity": 1.0, "unit_price": 150.0, "amount": 150.0},
                    {"description": "Pallet Wrapping", "quantity": 5.0, "unit_price": 20.0, "amount": 100.0},
                    {"description": "Cold Storage Holding", "quantity": 2.0, "unit_price": 75.0, "amount": 150.0},
                    {"description": "Port Handling Fee", "quantity": 1.0, "unit_price": 50.0, "amount": 50.0},
                ],
                "subtotal": 1250.0,
                "discount": None,
                "tax": 64.25,
                "other_charges": 35.0,
                "total": 1349.25,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 9. Scanned PDF: Line item mismatch + wrong total
    _make_scanned_pdf(
        INVOICES_DIR / "09_summit_scanned_wrong_math.pdf",
        [
            ("SUMMIT BUILDERS SUPPLY", True),
            ("Invoice #: SBS-1182", False),
            ("Date: 2026-08-19", False),
            ("Currency: USD", False),
            ("", False),
            ("Cedar Lumber 2x4    Qty 10   @ 12.00   Amount: 130.00", False),
            ("Galvanized Nails    Qty 2    @ 15.00   Amount: 30.00", False),
            ("", False),
            ("Subtotal: 160.00", False),
            ("Tax: 16.00", False),
            ("Total: 185.00", True),
        ],
        tilt=1.1,
    )
    _write_expected(
        "09_summit_scanned_wrong_math",
        {
            "layout": "scanned_pdf",
            "invoice": {
                "vendor": "SUMMIT BUILDERS SUPPLY",
                "invoice_number": "SBS-1182",
                "date_raw": "2026-08-19",
                "date": "2026-08-19",
                "currency": "USD",
                "line_items": [
                    {"description": "Cedar Lumber 2x4", "quantity": 10.0, "unit_price": 12.0, "amount": 130.0},
                    {"description": "Galvanized Nails", "quantity": 2.0, "unit_price": 15.0, "amount": 30.0},
                ],
                "subtotal": 160.0,
                "discount": None,
                "tax": 16.0,
                "other_charges": None,
                "total": 185.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": True,
                "needs_review": True,
                "flag_codes": ["line_item_mismatch", "total_mismatch"],
            },
        },
    )

    # 10. Scanned PDF: GBP with discount, clean
    _make_scanned_pdf(
        INVOICES_DIR / "10_oakwood_scanned.pdf",
        [
            ("Oakwood Dental Clinic", True),
            ("Invoice No: ODC-409", False),
            ("Date: 22/11/2026", False),
            ("Currency: GBP", False),
            ("", False),
            ("Routine Checkup      1 x 80.00   =  80.00", False),
            ("Hygiene Cleaning     1 x 60.00   =  60.00", False),
            ("", False),
            ("Subtotal: 140.00", False),
            ("Member Discount: 20.00", False),
            ("Total: 120.00", True),
        ],
        tilt=-0.9,
    )
    _write_expected(
        "10_oakwood_scanned",
        {
            "layout": "scanned_pdf",
            "invoice": {
                "vendor": "Oakwood Dental Clinic",
                "invoice_number": "ODC-409",
                "date_raw": "22/11/2026",
                "date": "2026-11-22",
                "currency": "GBP",
                "line_items": [
                    {"description": "Routine Checkup", "quantity": 1.0, "unit_price": 80.0, "amount": 80.0},
                    {"description": "Hygiene Cleaning", "quantity": 1.0, "unit_price": 60.0, "amount": 60.0},
                ],
                "subtotal": 140.0,
                "discount": 20.0,
                "tax": None,
                "other_charges": None,
                "total": 120.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 11. Image PNG: Thermal POS receipt
    img11 = _render_invoice_image(
        [
            ("ROAST & CRUMB CAFE", True),
            ("Receipt: RC-8821", False),
            ("Date: 2026-11-20", False),
            ("Currency: USD", False),
            ("--------------------------------------", False),
            ("2 x Oat Latte      @ 5.50    11.00", False),
            ("1 x Almond Croissant @ 4.50   4.50", False),
            ("3 x Cold Brew      @ 4.00    12.00", False),
            ("--------------------------------------", False),
            ("Subtotal: 27.50", False),
            ("Tax: 2.20", False),
            ("Total: 29.70", True),
        ],
        width=780,
        mono=True,
    )
    img11.save(INVOICES_DIR / "11_roast_receipt.png", format="PNG")
    _write_expected(
        "11_roast_receipt",
        {
            "layout": "image",
            "invoice": {
                "vendor": "ROAST & CRUMB CAFE",
                "invoice_number": "RC-8821",
                "date_raw": "2026-11-20",
                "date": "2026-11-20",
                "currency": "USD",
                "line_items": [
                    {"description": "Oat Latte", "quantity": 2.0, "unit_price": 5.5, "amount": 11.0},
                    {"description": "Almond Croissant", "quantity": 1.0, "unit_price": 4.5, "amount": 4.5},
                    {"description": "Cold Brew", "quantity": 3.0, "unit_price": 4.0, "amount": 12.0},
                ],
                "subtotal": 27.5,
                "discount": None,
                "tax": 2.2,
                "other_charges": None,
                "total": 29.7,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 12. Image JPG: Corporate invoice with discount & shipping
    img12 = _render_invoice_image(
        [
            ("Redwood Print Studio", True),
            ("Invoice #: RPS-2026-19", False),
            ("Date: November 3, 2026", False),
            ("Currency: USD", False),
            ("", False),
            ("Archival Poster Print   Qty: 5   Unit: 30.00   Amount: 150.00", False),
            ("Linen Binding Booklet   Qty: 10  Unit: 12.00   Amount: 120.00", False),
            ("", False),
            ("Subtotal: 270.00", False),
            ("Discount: 20.00", False),
            ("Shipping (Other Charges): 18.50", False),
            ("Tax: 21.48", False),
            ("Total: 289.98", True),
        ],
        width=980,
    )
    img12.save(INVOICES_DIR / "12_redwood_freight.jpg", format="JPEG", quality=92)
    _write_expected(
        "12_redwood_freight",
        {
            "layout": "image",
            "invoice": {
                "vendor": "Redwood Print Studio",
                "invoice_number": "RPS-2026-19",
                "date_raw": "November 3, 2026",
                "date": "2026-11-03",
                "currency": "USD",
                "line_items": [
                    {"description": "Archival Poster Print", "quantity": 5.0, "unit_price": 30.0, "amount": 150.0},
                    {"description": "Linen Binding Booklet", "quantity": 10.0, "unit_price": 12.0, "amount": 120.0},
                ],
                "subtotal": 270.0,
                "discount": 20.0,
                "tax": 21.48,
                "other_charges": 18.5,
                "total": 289.98,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 13. Image PNG: Wrong total
    img13 = _render_invoice_image(
        [
            ("Harbor Stationery", True),
            ("Invoice #: HS-6104", False),
            ("Date: 2026-11-14", False),
            ("Currency: USD", False),
            ("", False),
            ("Fountain Pen Ink       Qty: 2   Unit: 18.00   Amount: 36.00", False),
            ("Dot Grid Notebook      Qty: 4   Unit: 11.00   Amount: 44.00", False),
            ("", False),
            ("Subtotal: 80.00", False),
            ("Tax: 6.40", False),
            ("Total: 92.40", True),
        ],
        width=920,
    )
    img13.save(INVOICES_DIR / "13_harbor_wrong_total.png", format="PNG")
    _write_expected(
        "13_harbor_wrong_total",
        {
            "layout": "image",
            "invoice": {
                "vendor": "Harbor Stationery",
                "invoice_number": "HS-6104",
                "date_raw": "2026-11-14",
                "date": "2026-11-14",
                "currency": "USD",
                "line_items": [
                    {"description": "Fountain Pen Ink", "quantity": 2.0, "unit_price": 18.0, "amount": 36.0},
                    {"description": "Dot Grid Notebook", "quantity": 4.0, "unit_price": 11.0, "amount": 44.0},
                ],
                "subtotal": 80.0,
                "discount": None,
                "tax": 6.4,
                "other_charges": None,
                "total": 92.4,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": True,
                "needs_review": True,
                "flag_codes": ["total_mismatch"],
            },
        },
    )

    # 14. Image JPG: European comma number format
    img14 = _render_invoice_image(
        [
            ("Atelier Nord GmbH", True),
            ("Rechnung Nr: AN-2026-312", False),
            ("Datum: 17.11.2026", False),
            ("Waehrung: EUR", False),
            ("", False),
            ("Design System Workshop   1 x 1.000,00   = 1.000,00 EUR", False),
            ("Typography License       1 x   250,00   =   250,00 EUR", False),
            ("", False),
            ("Zwischensumme (Subtotal): 1.250,00 EUR", False),
            ("MwSt 19% (Tax): 237,50 EUR", False),
            ("Gesamtbetrag (Total): 1.487,50 EUR", True),
        ],
        width=980,
    )
    img14.save(INVOICES_DIR / "14_atelier_eur_comma.jpg", format="JPEG", quality=92)
    _write_expected(
        "14_atelier_eur_comma",
        {
            "layout": "image",
            "invoice": {
                "vendor": "Atelier Nord GmbH",
                "invoice_number": "AN-2026-312",
                "date_raw": "17.11.2026",
                "date": "2026-11-17",
                "currency": "EUR",
                "line_items": [
                    {"description": "Design System Workshop", "quantity": 1.0, "unit_price": 1000.0, "amount": 1000.0},
                    {"description": "Typography License", "quantity": 1.0, "unit_price": 250.0, "amount": 250.0},
                ],
                "subtotal": 1250.0,
                "discount": None,
                "tax": 237.5,
                "other_charges": None,
                "total": 1487.5,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": False,
                "flag_codes": [],
            },
        },
    )

    # 15. Image PNG: Missing invoice_number
    img15 = _render_invoice_image(
        [
            ("Corner Hardware", True),
            ("Date: 2026-10-29", False),
            ("Currency: USD", False),
            ("", False),
            ("Brass Hinges (Pack)   Qty: 2   Unit: 9.00    Amount: 18.00", False),
            ("Wood Glue 250ml       Qty: 1   Unit: 7.00    Amount: 7.00", False),
            ("", False),
            ("Subtotal: 25.00", False),
            ("Total: 25.00", True),
        ],
        width=860,
    )
    img15.save(INVOICES_DIR / "15_corner_missing_invnum.png", format="PNG")
    _write_expected(
        "15_corner_missing_invnum",
        {
            "layout": "image",
            "invoice": {
                "vendor": "Corner Hardware",
                "invoice_number": None,
                "date_raw": "2026-10-29",
                "date": "2026-10-29",
                "currency": "USD",
                "line_items": [
                    {"description": "Brass Hinges (Pack)", "quantity": 2.0, "unit_price": 9.0, "amount": 18.0},
                    {"description": "Wood Glue 250ml", "quantity": 1.0, "unit_price": 7.0, "amount": 7.0},
                ],
                "subtotal": 25.0,
                "discount": None,
                "tax": None,
                "other_charges": None,
                "total": 25.0,
                "is_invoice": True,
            },
            "expected_validation": {
                "has_mismatch": False,
                "needs_review": True,
                "flag_codes": ["missing_invoice_number"],
            },
        },
    )


if __name__ == "__main__":
    generate_all()
    print(f"Generated {len(list(INVOICES_DIR.iterdir()))} invoices in {INVOICES_DIR}")
