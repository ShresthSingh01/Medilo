"""End-to-end sample report verification across all 5 files in sample_test_reports/."""

import asyncio
import os
import httpx

import app as medilo_app
from config import Config
from utils.imaging_helper import analyze_medical_imaging, classify_image_input, convert_dicom_series
from utils.pdf_reader import _extract_text_via_rapidocr, extract_text_from_pdf

SAMPLES_DIR = os.path.join(Config.BASE_DIR, "sample_test_reports")


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _run():
        transport = httpx.ASGITransport(app=medilo_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_run())


def test_sample_01_digital_lab_pdf_full_local_upload():
    path = os.path.join(SAMPLES_DIR, "01_Arvind_Verma_Lab_Report_Digital.pdf")
    assert os.path.isfile(path)

    extracted = extract_text_from_pdf(path, local_only=True)
    assert "[Page 1]" in extracted
    assert len(extracted) > 100

    with open(path, "rb") as f:
        res = _request(
            "POST",
            "/upload",
            files={"file": (os.path.basename(path), f.read(), "application/pdf")},
            data={"language": "en", "redactPii": "true", "localOnly": "true"},
        )
    assert res.status_code == 200
    rid = res.json()["reportId"]
    rep = _request("GET", f"/report/{rid}")
    assert rep.status_code == 200
    data = rep.json()["data"]
    assert data["patient_info"]["age"] == "64 Yrs"
    assert data["patient_info"]["gender"] == "Male"
    by_label = {m["label"]: m for m in data["clinical_metrics"]}
    assert len(by_label) == 12
    assert by_label["HbA1c"]["value_badge"] == "7.4 %"
    assert by_label["HbA1c"]["status"] == "red"
    assert by_label["Vitamin D"]["value_badge"] == "18 ng/mL"
    assert by_label["Vitamin D"]["status"] == "red"
    assert by_label["Platelets"]["value_badge"] == "2.35 lakhs/cumm"
    assert by_label["Platelets"]["status"] == "green"
    assert by_label["Hemoglobin"]["value_badge"] == "13.8 g/dL"
    assert by_label["Hemoglobin"]["status"] == "green"
    assert "critical_triage" in data

    src = _request("GET", f"/report/{rid}/sources")
    assert src.status_code == 200
    assert len(src.json()["pages"]) >= 1


def test_sample_02_scanned_lab_pdf_rapidocr_local_only():
    path = os.path.join(SAMPLES_DIR, "02_Priya_Sharma_Scanned_Lab_Report.pdf")
    assert os.path.isfile(path)

    extracted = extract_text_from_pdf(path, local_only=True)
    assert not extracted.startswith("Error:")
    assert "[Page 1]" in extracted
    assert len(extracted) > 50

    with open(path, "rb") as f:
        res = _request(
            "POST",
            "/upload",
            files={"file": (os.path.basename(path), f.read(), "application/pdf")},
            data={"language": "en", "localOnly": "true"},
        )
    assert res.status_code == 200
    rid = res.json()["reportId"]
    rep = _request("GET", f"/report/{rid}")
    assert rep.status_code == 200
    data = rep.json()["data"]
    assert data["patient_info"]["age"] == "52 Yrs"
    assert data["patient_info"]["gender"] == "Female"
    by_label = {m["label"]: m for m in data["clinical_metrics"]}
    assert len(by_label) == 5
    assert by_label["Hemoglobin"]["value_badge"] == "10.4 g/dL"
    assert by_label["Hemoglobin"]["status"] == "red"
    assert by_label["TSH"]["value_badge"] == "6.8 mIU/L"
    assert by_label["TSH"]["status"] == "yellow"
    assert by_label["Vitamin B12"]["value_badge"] == "165 pg/mL"
    assert by_label["Vitamin B12"]["status"] == "yellow"
    assert by_label["Fasting Blood Sugar"]["value_badge"] == "94 mg/dL"
    assert by_label["Fasting Blood Sugar"]["status"] == "green"
    assert by_label["Total Cholesterol"]["value_badge"] == "188 mg/dL"
    assert by_label["Total Cholesterol"]["status"] == "green"


def test_sample_03_radiology_report_pdf_extraction_and_sources():
    path = os.path.join(SAMPLES_DIR, "03_Rohan_Mehta_Radiology_Report.pdf")
    assert os.path.isfile(path)

    extracted = extract_text_from_pdf(path, local_only=True)
    assert "[Page 1]" in extracted

    with open(path, "rb") as f:
        res = _request(
            "POST",
            "/upload",
            files={"file": (os.path.basename(path), f.read(), "application/pdf")},
            data={"language": "en", "localOnly": "true"},
        )
    assert res.status_code == 200
    rid = res.json()["reportId"]
    rep = _request("GET", f"/report/{rid}")
    assert rep.status_code == 200
    assert rep.json()["ready"] is True


def test_sample_04_chest_xray_png_imaging_pipeline():
    path = os.path.join(SAMPLES_DIR, "04_Chest_XRay_PA_Sample.png")
    assert os.path.isfile(path)

    with open(path, "rb") as f:
        img_bytes = f.read()

    quick_ocr = _extract_text_via_rapidocr([(1, img_bytes, "image/png")])
    assert classify_image_input(quick_ocr) == "imaging_scan"

    summary, raw_text = analyze_medical_imaging(img_bytes, mime_type="image/png", language="en", local_only=True)
    assert summary["report_type"] == "imaging"
    assert summary["preview_data_url"].startswith("data:image/jpeg;base64,")
    assert "not a medical diagnosis" in summary["imaging_findings"]["safety_note"].lower()
    assert "[Page 1]" in raw_text


def test_sample_05_chest_xray_dicom_pipeline_and_upload():
    path = os.path.join(SAMPLES_DIR, "05_Chest_XRay_Sample.dcm")
    assert os.path.isfile(path)

    png_bytes, slices, meta = convert_dicom_series(path)
    assert len(png_bytes) > 100
    assert isinstance(slices, list)
    assert meta["modality"]

    with open(path, "rb") as f:
        res = _request(
            "POST",
            "/upload",
            files={"file": (os.path.basename(path), f.read(), "application/dicom")},
            data={"language": "hi", "redactPii": "true", "localOnly": "true"},
        )
    assert res.status_code == 200
    rid = res.json()["reportId"]
    rep = _request("GET", f"/report/{rid}")
    assert rep.status_code == 200
    data = rep.json()["data"]
    assert data["report_type"] == "imaging"
    assert data["preview_data_url"].startswith("data:image/jpeg;base64,")
    assert data["patient_info"]["name"] in ("[REDACTED]", "Valued Patient")
