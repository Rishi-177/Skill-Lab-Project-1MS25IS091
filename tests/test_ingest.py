"""Unit tests for file ingestion, magic-byte validation, PDF parsing, and Pillow sanitization."""

import io

import pytest
from fpdf import FPDF
from PIL import Image

from app.ingest import IngestionError, detect_magic_type, prepare_file_input, prepare_text_input


def _make_pdf_bytes(num_pages: int, text_per_page: str = "") -> bytes:
    pdf = FPDF()
    for i in range(num_pages):
        pdf.add_page()
        if text_per_page:
            pdf.set_font("Helvetica", size=12)
            pdf.cell(0, 10, text=f"{text_per_page} page {i + 1}")
    return bytes(pdf.output())


def test_magic_byte_detection_rejects_disguised_files():
    assert detect_magic_type(b"%PDF-1.7\n...") == "pdf"
    assert detect_magic_type(b"\x89PNG\r\n\x1a\n...") == "png"
    assert detect_magic_type(b"\xff\xd8\xff\xe0...") == "jpeg"
    assert detect_magic_type(b"<html><body>not a pdf</body></html>") is None
    assert detect_magic_type(b"MZ\x90\x00") is None

    with pytest.raises(IngestionError) as exc_info:
        prepare_file_input(b"<html>fake.pdf</html>", 10_000_000, 10, 2048)
    assert exc_info.value.status_code == 400


def test_empty_text_and_empty_file_rejected():
    with pytest.raises(IngestionError) as exc1:
        prepare_text_input("   \n\t ", 200_000)
    assert exc1.value.status_code == 400

    with pytest.raises(IngestionError) as exc2:
        prepare_file_input(b"", 10_000_000, 10, 2048)
    assert exc2.value.status_code == 400


def test_file_size_limit_10mb():
    oversized = b"%PDF-1.4\n" + (b"0" * (10 * 1024 * 1024))
    with pytest.raises(IngestionError) as exc_info:
        prepare_file_input(oversized, 10 * 1024 * 1024, 10, 2048)
    assert exc_info.value.status_code == 413


def test_pdf_page_limit_and_corrupt_and_encrypted():
    eleven_pages = _make_pdf_bytes(11, "Sample Invoice Line")
    with pytest.raises(IngestionError) as exc_pages:
        prepare_file_input(eleven_pages, 10 * 1024 * 1024, 10, 2048)
    assert exc_pages.value.status_code == 400
    assert "10-page limit" in exc_pages.value.message

    with pytest.raises(IngestionError) as exc_corrupt:
        prepare_file_input(b"%PDF-1.7\ncorrupt-payload-without-xref", 10 * 1024 * 1024, 10, 2048)
    assert exc_corrupt.value.status_code == 400

    # Password-protected / encrypted PDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, text="Secret invoice")
    pdf.set_encryption(owner_password="owner", user_password="secret")
    encrypted_bytes = bytes(pdf.output())

    with pytest.raises(IngestionError) as exc_enc:
        prepare_file_input(encrypted_bytes, 10 * 1024 * 1024, 10, 2048)
    assert exc_enc.value.status_code == 400
    assert "password-protected" in exc_enc.value.message.lower()


def test_digital_vs_scanned_pdf_routing():
    digital = _make_pdf_bytes(1, "ACME Supplies Invoice INV-100 Total 50.00")
    doc_digital = prepare_file_input(digital, 10 * 1024 * 1024, 10, 2048)
    assert doc_digital.kind == "digital_pdf"
    assert doc_digital.text is not None and "ACME Supplies" in doc_digital.text
    assert doc_digital.data_bytes is None

    img = Image.new("RGB", (400, 400), (255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PDF")
    doc_scanned = prepare_file_input(buf.getvalue(), 10 * 1024 * 1024, 10, 2048)
    assert doc_scanned.kind == "scanned_pdf"
    assert doc_scanned.data_bytes is not None
    assert doc_scanned.mime_type == "application/pdf"


def test_image_resize_and_exif_strip_and_corrupt():
    img = Image.new("RGB", (3200, 1600), (240, 240, 240))
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMake"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())

    doc = prepare_file_input(buf.getvalue(), 10 * 1024 * 1024, 10, 2048)
    assert doc.kind == "image"
    assert doc.mime_type == "image/jpeg"
    assert doc.data_bytes is not None
    assert b"SecretCameraMake" not in doc.data_bytes

    with Image.open(io.BytesIO(doc.data_bytes)) as clean_img:
        assert max(clean_img.size) <= 2048
        assert len(clean_img.getexif()) == 0

    with pytest.raises(IngestionError) as exc_bad_img:
        prepare_file_input(b"\x89PNG\r\n\x1a\ncorrupt", 10 * 1024 * 1024, 10, 2048)
    assert exc_bad_img.value.status_code == 400
