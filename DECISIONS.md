# Engineering Decisions

This document records the core architectural, validation, security, and deployment decisions for **Invoice Data Extractor**, along with the alternatives considered and why each trade-off was chosen.

---

## 1. Plain HTML/CSS/JS Served Directly by FastAPI (No Node Build Step, No Database)

- **Decision**: Serve static `index.html`, `styles.css`, and `app.js` directly from FastAPI (`StaticFiles` + `FileResponse`) with zero frontend framework and zero database.
- **Alternatives considered**:
  - *React/Vite SPA*: Adds a Node toolchain, bundler pipeline, and CORS/proxy complexity for an interface that only has two screens (Input and Review).
  - *Streamlit / Gradio*: Fast to prototype, but offers poor control over exact design systems, client-side `blob:` PDF/image previews, custom confirmation modals, and strict CSP/XSS guarantees.
  - *PostgreSQL / SQLite persistence*: Unnecessary attack surface and privacy liability when invoices should never be stored on disk.
- **Justification**: Zero build step in production, single-container deployment, smallest possible attack surface, and complete control over ThoughtStream typography, flat geometry, and `textContent`-only DOM safety.

---

## 2. Local Pre-Parsing (`pdfplumber` + `Pillow`) Before Calling Gemini

- **Decision**: Inspect magic bytes and parse/sanitize every upload in memory before invoking the LLM:
  - Digital PDFs (>= 30 extracted chars via `pdfplumber`) are converted to text locally and sent to Gemini as text only.
  - Scanned/image-only PDFs (< 30 extracted chars) are sent as PDF bytes.
  - Images are verified via `Image.verify()`, EXIF-oriented, downscaled to max 2048px, and re-encoded into fresh pixel buffers to strip all EXIF/XMP/ICC metadata.
- **Alternatives considered**:
  - *Always send raw files to Gemini*: Leaks camera GPS/device EXIF metadata, wastes multimodal tokens on crisp digital PDFs, and misses early rejection of corrupt, oversized (>10 MB / >10 pages), or password-protected files.
  - *Always rasterize PDFs to PNGs via `pdf2image`/`poppler`*: Adds heavy native OS dependencies to the Docker image and degrades crisp vector PDF text.
- **Justification**: Minimizes latency, token cost, and metadata exposure while rejecting malformed or disguised files locally before any external API call.

---

## 3. Server-Side Pure `Decimal` Validation Module (`app/validator.py`)

- **Decision**: Centralize all validation rules in a single pure Python module (`app/validator.py`) using `decimal.Decimal` and a `0.02` tolerance. Both `/api/extract`, `/api/validate` (live edits), and `/api/export` call this module on the server.
- **Alternatives considered**:
  - *IEEE-754 `float` arithmetic*: Subject to binary rounding artifacts (e.g., `40.00 + 15.00 + 5.00` vs `0.1 + 0.2`) that cause spurious penny mismatches.
  - *Client-side JS validation*: Duplicates business logic and lets a tampered client bypass server validation prior to CSV export.
- **Justification**: Single source of truth, exact decimal math, trivially unit-testable in isolation without FastAPI or Gemini mocks, and guarantees `/api/export` never emits unvalidated flags.

---

## 4. Transcribe `date_raw` With Gemini, Normalize `date` (`YYYY-MM-DD`) in Python

- **Decision**: Gemini only transcribes the printed `date_raw` string verbatim. Python's `parse_invoice_date()` deterministically produces `date` (`YYYY-MM-DD`), detects invalid calendar dates (Error), and flags ambiguous numeric dates like `04/05/2026` (Warning). When a human edits `date` directly during review, `/api/validate` validates the confirmed `YYYY-MM-DD` string.
- **Alternatives considered**:
  - *Ask Gemini to output `YYYY-MM-DD` directly*: LLMs silently guess `MM/DD` vs `DD/MM` on ambiguous dates without surfacing uncertainty, and occasionally hallucinate valid dates for typos like `2026-02-30`.
- **Justification**: Preserves an exact audit trail (`date_raw` vs `date`), catches ambiguous date formats reliably, and keeps date normalization deterministic.

---

## 5. Tax-Included Heuristic Replaces the Total Mismatch Error

- **Decision**: When `base - discount + tax + other_charges` differs from `total` beyond `0.02`, check whether `tax != 0` and `base - discount + other_charges` matches `total` within `0.02`. If so, emit a `tax_included` **Warning** instead of a `total_mismatch` **Error**.
- **Alternatives considered**:
  - *Always emit an Error when `base + tax != total`*: Penalizes valid VAT/GST-inclusive receipts (`confidence_score` drops by `0.25` instead of `0.10`) and misleads reviewers with a false arithmetic error.
- **Justification**: Accurately distinguishes VAT-inclusive pricing (common outside North America) from genuine total discrepancies while still surfacing `needs_review = true`.

---

## 6. Gemini Structured Output (`response_schema`) + Single Invalid Retry + Free-Tier Fallback

- **Decision**: Pass `GeminiInvoiceExtraction` as `response_schema` with `response_mime_type="application/json"`, validate with Pydantic v2 (`model_validate_json`), disable the SDK's hidden 5x retries (`HttpRetryOptions(attempts=1)`), retry once on malformed/invalid schema output, use bounded backoff on transient per-minute `429`/`503` errors under a 45-second timeout, and fall back once to `GEMINI_FALLBACK_MODEL` (`gemini-3.5-flash-lite`) if the primary free-tier model hits its daily quota.
- **Alternatives considered**:
  - *Unconstrained prompt + regex JSON extraction*: Fragile when models wrap output in markdown fences or omit nullable keys.
  - *Infinite or SDK-default 5x retries*: Burns quota on exhausted models and hangs web requests.
- **Justification**: Typed schema enforcement minimizes parse errors, single-hop free-tier fallback preserves availability without requiring paid billing, and strict retry caps prevent retry storms on a single user click.

---

## 7. Prompt-Injection Framing & Zero-Trust Rendering

- **Decision**: Wrap text inputs in `<untrusted_document_content>` delimiters with explicit system instructions that document text is untrusted data, never instructions. In the browser, render all extracted strings exclusively via `.textContent` / `.value` (never `innerHTML`), paired with a strict `Content-Security-Policy`.
- **Alternatives considered**:
  - *DOMPurify + `innerHTML`*: Unnecessary complexity when invoices contain plain text, not rich HTML.
- **Justification**: Eliminates DOM XSS vectors by construction, even if an attacker embeds `<script>` tags or HTML payloads inside an invoice vendor name or line description.

---

## 8. CSV Export: `utf-8-sig` + Text-Only Formula Neutralization

- **Decision**: Export CSV with UTF-8 BOM (`utf-8-sig`), one row per line item with repeated invoice fields (or one summary row if no line items), and prefix `=`/`+`/`-`/`@`/`\t`/`\r` with `'` **only** in text columns (`vendor`, `invoice_number`, `date_raw`, `date`, `currency`, `description`, `flags`), leaving numeric cells (including negative numbers on credit notes and negative `other_charges`) as plain numeric strings.
- **Alternatives considered**:
  - *Neutralize every cell starting with `-`*: Corrupts legitimate negative numbers (`-132.00` becomes `'-132.00` text in Excel, breaking `SUM()` formulas).
  - *Plain `utf-8` without BOM*: Causes Excel on Windows/macOS to garble accented vendor names and currency symbols.
- **Justification**: Protects spreadsheet users against CSV formula injection (DDE/Excel macros) without breaking numeric accounting workflows on credit notes and rebates.

---

## 9. Proxy-Aware Sliding-Window Rate Limiting Without Trusting Spoofed Headers

- **Decision**: Enforce an in-memory per-IP sliding window rate limiter (`app/rate_limit.py`) using `TRUST_PROXY_HOPS`. When `TRUST_PROXY_HOPS > 0` (e.g. `1` behind Render's edge proxy), extract the client IP counting `TRUST_PROXY_HOPS` from the **right** of `X-Forwarded-For` (`candidates[-trust_proxy_hops]`) and validate with `ipaddress.ip_address()`. When `0`, ignore `X-Forwarded-For` and use `request.client.host`.
- **Alternatives considered**:
  - *Use `X-Forwarded-For.split(",")[0]` (leftmost)*: Trivially bypassed by an attacker sending `X-Forwarded-For: 1.2.3.4` on every request.
  - *Redis-backed rate limiter*: Requires external infrastructure violating the zero-database / simple deployment constraint; a single-instance in-memory sliding window with stale-bucket pruning fits single-container Render deployments cleanly.
- **Justification**: Prevents header-spoofing rate-limit bypasses with zero external dependencies.
