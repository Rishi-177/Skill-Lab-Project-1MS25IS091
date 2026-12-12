"""Local file ingestion: magic-byte validation, limits, pdfplumber text extraction, and Pillow sanitization."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Literal, Optional

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError
from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000

DIGITAL_PDF_MIN_CHARS = 30


class IngestionError(Exception):
    """Raised when uploaded file or text fails validation or cannot be parsed."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class PreparedDocument:
    kind: Literal["text", "digital_pdf", "scanned_pdf", "image"]
    text: Optional[str] = None
    data_bytes: Optional[bytes] = None
    mime_type: Optional[str] = None
    page_count: Optional[int] = None


def detect_magic_type(data: bytes) -> Optional[Literal["pdf", "png", "jpeg"]]:
    """Identify file format strictly from leading magic bytes."""
    if len(data) >= 5 and data[:5] == b"%PDF-":
        return "pdf"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    return None


def prepare_text_input(raw_text: str, max_text_bytes: int) -> PreparedDocument:
    """Validate pasted invoice text."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise IngestionError("Please upload a file or paste invoice text.", status_code=400)
    encoded_len = len(cleaned.encode("utf-8"))
    if encoded_len > max_text_bytes:
        raise IngestionError(
            f"Pasted text exceeds the {max_text_bytes // 1024} KB limit.",
            status_code=413,
        )
    return PreparedDocument(kind="text", text=cleaned)


def prepare_file_input(
    file_bytes: bytes,
    max_file_bytes: int,
    max_pdf_pages: int,
    max_image_dim: int,
) -> PreparedDocument:
    """Verify magic bytes, enforce limits, and parse/sanitize PDFs and images in memory."""
    if not file_bytes:
        raise IngestionError("Uploaded file is empty.", status_code=400)
    if len(file_bytes) > max_file_bytes:
        raise IngestionError("File exceeds the 10 MB size limit.", status_code=413)

    file_kind = detect_magic_type(file_bytes)
    if file_kind is None:
        raise IngestionError(
            "Unsupported file type. Upload a valid PDF, PNG, or JPG file.",
            status_code=400,
        )

    if file_kind == "pdf":
        return _process_pdf(file_bytes, max_pdf_pages=max_pdf_pages)
    return _process_image(file_bytes, file_kind=file_kind, max_dim=max_image_dim)


def _process_pdf(file_bytes: bytes, max_pdf_pages: int) -> PreparedDocument:
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                raise IngestionError("PDF contains no pages.", status_code=400)
            if page_count > max_pdf_pages:
                raise IngestionError(
                    f"PDF has {page_count} pages, exceeding the {max_pdf_pages}-page limit.",
                    status_code=400,
                )
            page_texts: list[str] = []
            for page in pdf.pages:
                txt = page.extract_text() or ""
                if txt.strip():
                    page_texts.append(txt.strip())
    except IngestionError:
        raise
    except PDFPasswordIncorrect as exc:
        raise IngestionError(
            "This PDF is password-protected. Please remove the password and try again.",
            status_code=400,
        ) from exc
    except (PDFSyntaxError, ValueError, OSError) as exc:
        raise IngestionError(
            "Could not read PDF. The file may be corrupt or malformed.",
            status_code=400,
        ) from exc
    except Exception as exc:
        inner = exc.args[0] if getattr(exc, "args", None) else None
        if isinstance(inner, PDFPasswordIncorrect) or "PDFPasswordIncorrect" in repr(exc) or "Password" in type(exc).__name__:
            raise IngestionError(
                "This PDF is password-protected. Please remove the password and try again.",
                status_code=400,
            ) from exc
        raise IngestionError(
            "Could not read PDF. The file may be corrupt or malformed.",
            status_code=400,
        ) from exc

    combined_text = "\n\n".join(page_texts).strip()
    if len(combined_text) >= DIGITAL_PDF_MIN_CHARS:
        return PreparedDocument(
            kind="digital_pdf",
            text=combined_text,
            page_count=page_count,
        )

    return PreparedDocument(
        kind="scanned_pdf",
        data_bytes=file_bytes,
        mime_type="application/pdf",
        page_count=page_count,
    )


def _process_image(
    file_bytes: bytes,
    file_kind: Literal["png", "jpeg"],
    max_dim: int,
) -> PreparedDocument:
    try:
        with Image.open(io.BytesIO(file_bytes)) as img_verify:
            img_verify.verify()
        with Image.open(io.BytesIO(file_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.width <= 0 or img.height <= 0:
                raise IngestionError("Image has invalid dimensions.", status_code=400)

            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

            out_buf = io.BytesIO()
            if file_kind == "png":
                if img.mode not in ("RGB", "RGBA", "L"):
                    img = img.convert("RGBA")
                clean_img = Image.frombytes(img.mode, img.size, img.tobytes())
                clean_img.save(out_buf, format="PNG", optimize=True)
                mime_type = "image/png"
            else:
                if img.mode != "RGB":
                    img = img.convert("RGB")
                clean_img = Image.frombytes("RGB", img.size, img.tobytes())
                clean_img.save(out_buf, format="JPEG", quality=90)
                mime_type = "image/jpeg"
    except IngestionError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise IngestionError(
            "Could not process image. The file may be corrupt or too large.",
            status_code=400,
        ) from exc

    return PreparedDocument(
        kind="image",
        data_bytes=out_buf.getvalue(),
        mime_type=mime_type,
        page_count=1,
    )
