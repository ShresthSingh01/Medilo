from unittest.mock import patch

from utils.imaging_helper import (
    _normalize_imaging_payload,
    analyze_medical_imaging,
    classify_image_input,
)


def test_classify_image_input_separates_lab_reports_from_scans():
    lab_text = (
        "Patient: Arvind Verma\n"
        "HbA1c 7.4 %\n"
        "Fasting Blood Sugar 134 mg/dL\n"
        "Hemoglobin 13.8 g/dL\n"
        "Total Cholesterol 215 mg/dL\n"
    )
    assert classify_image_input(lab_text) == "lab_document"
    assert classify_image_input("L PORTABLE AP") == "imaging_scan"
    assert classify_image_input("") == "imaging_scan"


def test_normalize_imaging_payload_enforces_non_diagnostic_safety_note():
    raw = {
        "narrative_summary": "This chest X-ray shows the lung fields and rib cage.",
        "imaging_findings": {
            "modality": "Chest X-Ray",
            "body_part": "Chest",
            "scan_quality": "Clear PA view",
            "observations": ["Lung fields appear mostly clear."],
            "questions_for_doctor": ["Should we compare with an earlier X-ray?"],
        },
    }
    summary, rag_text = _normalize_imaging_payload(raw, "en", "data:image/jpeg;base64,abc")
    assert summary["report_type"] == "imaging"
    assert summary["clinical_metrics"] == []
    assert "not a medical diagnosis" in summary["imaging_findings"]["safety_note"].lower()
    assert "[Page 1]" in rag_text
    assert "Chest X-Ray" in rag_text


def test_analyze_medical_imaging_hindi_fallback_safe():
    with patch("utils.imaging_helper.httpx.post", side_effect=RuntimeError("offline")):
        summary, _ = analyze_medical_imaging(b"fake-bytes", "image/png", language="hi")
    assert summary["report_type"] == "imaging"
    assert "निदान नहीं" in summary["imaging_findings"]["safety_note"]
