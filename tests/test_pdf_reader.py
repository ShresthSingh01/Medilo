import fitz
from unittest.mock import patch

from utils.pdf_reader import extract_text_from_pdf


def test_extract_text_from_digital_pdf_includes_page_markers_and_columns(tmp_path):
    pdf_path = tmp_path / "sample_lab.pdf"
    doc = fitz.open()
    page = doc.new_page()
    # Use enough text (>80 alnum chars) so digital extraction is used without OCR
    rows = [
        (70, "Patient Name: Ramesh Kumar", "Report ID: LAB-2026-001"),
        (100, "Hemoglobin", "13.8 g/dL"),
        (130, "Fasting Glucose", "112 mg/dL"),
        (160, "Cholesterol Total", "195 mg/dL"),
        (190, "Triglycerides", "140 mg/dL"),
    ]
    for y, left, right in rows:
        page.insert_text((50, y), left)
        page.insert_text((300, y), right)
    doc.save(str(pdf_path))
    doc.close()

    extracted = extract_text_from_pdf(str(pdf_path))
    assert "[Page 1]" in extracted
    assert "Hemoglobin" in extracted
    assert "13.8 g/dL" in extracted


def test_extract_text_triggers_ocr_fallback_for_scanned_pdf(tmp_path):
    pdf_path = tmp_path / "scanned_empty.pdf"
    doc = fitz.open()
    doc.new_page()  # blank / image-only page with no selectable text
    doc.save(str(pdf_path))
    doc.close()

    with patch("utils.pdf_reader._extract_text_via_ocr", return_value="[Page 1]\nHbA1c | 6.4%") as mock_ocr:
        extracted = extract_text_from_pdf(str(pdf_path))

    mock_ocr.assert_called_once()
    assert "HbA1c | 6.4%" in extracted


def test_extract_text_missing_file_returns_error():
    result = extract_text_from_pdf("does_not_exist_12345.pdf")
    assert result.startswith("Error:")


def test_extract_text_from_scanned_png_via_local_rapidocr(tmp_path):
    from PIL import Image, ImageDraw

    img_path = tmp_path / "lab_photo.png"
    img = Image.new("RGB", (700, 180), "white")
    draw = ImageDraw.Draw(img)
    draw.text((30, 40), "Patient: Arvind Verma", fill="black")
    draw.text((30, 90), "HbA1c 7.4 percent", fill="black")
    img.save(str(img_path))

    with patch("utils.pdf_reader._extract_text_via_gemini_vision", return_value=""):
        extracted = extract_text_from_pdf(str(img_path))

    assert "[Page 1]" in extracted
    assert "7.4" in extracted
