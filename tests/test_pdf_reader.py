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


def test_extract_text_preserves_table_rows_on_single_line(tmp_path):
    pdf_path = tmp_path / "table_lab.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((45, 70), "Patient: Mr. Arvind Verma | Age/Sex: 64 Yrs / Male | Date: 15 Dec 2026")
    page.insert_text((45, 110), "HbA1c (Glycated Hemoglobin)")
    page.insert_text((240, 110), "7.4 %")
    page.insert_text((360, 110), "4.0 - 5.6 %")
    page.insert_text((45, 140), "Vitamin D (25-OH)")
    page.insert_text((240, 140), "18 ng/mL")
    page.insert_text((360, 140), "30 - 100 ng/mL")
    doc.save(str(pdf_path))
    doc.close()

    extracted = extract_text_from_pdf(str(pdf_path))
    assert "HbA1c (Glycated Hemoglobin) | 7.4 % | 4.0 - 5.6 %" in extracted
    assert "Vitamin D (25-OH) | 18 ng/mL | 30 - 100 ng/mL" in extracted


def test_rapidocr_bbox_grouping_and_normalization():
    from utils.pdf_reader import _extract_text_via_rapidocr

    mock_boxes = [
        ([[[100, 100], [350, 100], [350, 150], [100, 150]], "Hemoglobin", 0.99]),
        ([[[500, 102], [1100, 102], [1100, 152], [500, 152]], "10.4 g/dL |Normal: 12.0 - 15.5 g/dL", 0.98]),
        ([[[100, 220], [320, 220], [320, 270], [100, 270]], "VitaminB12", 0.99]),
        ([[[500, 222], [1100, 222], [1100, 272], [500, 272]], "165pg/mL | Normal: 200-900 pg/mL", 0.98]),
        ([[[100, 340], [200, 340], [200, 390], [100, 390]], "TSH", 0.99]),
        ([[[450, 342], [1100, 342], [1100, 392], [450, 392]], "6.8 mlU/LNormal: 0.4 - 4.0 mlU/L", 0.97]),
    ]

    with patch("utils.pdf_reader._get_rapid_ocr", return_value=lambda _b: (mock_boxes, None)):
        out = _extract_text_via_rapidocr([(1, b"fake-img", "image/png")])

    assert "Hemoglobin | 10.4 g/dL | Normal: 12.0 - 15.5 g/dL" in out
    assert "Vitamin B12 | 165 pg/mL | Normal: 200-900 pg/mL" in out
    assert "TSH | 6.8 mIU/L | Normal: 0.4 - 4.0 mIU/L" in out
