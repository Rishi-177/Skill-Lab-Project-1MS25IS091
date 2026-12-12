# Invoice Data Extractor

Upload an invoice or receipt (PDF, PNG, JPG) or paste its raw text, extract structured JSON via Google's Gemini API, validate arithmetic and dates deterministically in Python (`Decimal`), review and edit flagged inconsistencies side-by-side with the original document, and export a spreadsheet-safe UTF-8-SIG CSV.

## Features

- **Local-first ingestion**:
  - Magic-byte verification (`%PDF-`, PNG, JPEG) independent of file extension or `Content-Type`.
  - 10 MB upload cap and 10-page PDF limit; handles corrupt and password-protected PDFs cleanly.
  - Digital PDFs are parsed locally with `pdfplumber` and sent as text; scanned/image-only PDFs are sent as PDFs; images are verified, EXIF-transposed, resized, and stripped of all metadata with `Pillow`.
  - Nothing is ever written to disk, and invoice contents are never logged.
- **Strict transcription + pure server validation**:
  - Gemini (`gemini-4-hydrogen` by default, with single-hop free-tier fallback to `gemini-3.5-flash-lite` if daily quota is exhausted) transcribes printed values into a Pydantic v2 structured schema without calculating or fixing numbers, retrying once on invalid schema output and backing off on transient rate limits.
  - All validation rules live exclusively on the server (`app/validator.py`) using `Decimal` arithmetic with a `0.02` tolerance.
  - Flags missing required fields, invalid/ambiguous dates, missing/unrecognized currency, line-item math mismatches, subtotal/total mismatches, and tax-included pricing.
- **Human-in-the-loop review & CSV export**:
  - Side-by-side review screen with original document preview, live server revalidation during field editing, and a confirmation prompt before exporting flagged invoices.
  - UTF-8-SIG CSV export with one row per line item (or a single summary row if none) and formula-injection neutralization on text cells only (preserving negative numeric values).

## Quick Start

### Prerequisites

- Python 3.11+
- A `GEMINI_API_KEY` from Google AI Studio

### Local Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and set GEMINI_API_KEY=...

uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000` in your browser.

## Testing & Evaluation

Run the automated test suite (with Gemini mocked):

```bash
pytest -v
```

Run the live extraction benchmark against the 15 synthetic sample invoices in `samples/invoices/` (requires `GEMINI_API_KEY`):

```bash
python -m eval
```

Regenerate the synthetic sample invoices and expected JSON files:

```bash
python -m samples.generate_samples
```

## Deployment (Docker & Render)

Build and run locally with Docker:

```bash
docker build -t invoice-data-extractor .
docker run -p 8000:8000 -e GEMINI_API_KEY="your_key" invoice-data-extractor
```

For Render, deploy using the included `render.yaml` blueprint and configure `GEMINI_API_KEY` in the Render dashboard (`TRUST_PROXY_HOPS=1` is preconfigured for Render's proxy).

## Improvements I made

