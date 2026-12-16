import asyncio
import uuid
import httpx
import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid

import app as medilo_app
from utils.ai_helper import normalize_summary_payload, simplify_medical_report
from utils.imaging_helper import convert_dicom_series
from utils.privacy_helper import redact_medical_pii
from utils.trends_helper import build_user_trends, compare_reports


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _run():
        transport = httpx.ASGITransport(app=medilo_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_run())


def test_pii_redaction_preserves_biomarkers_and_pages():
    sample = (
        "[Page 1]\n"
        "Patient Name: Arvind Verma | Patient ID: UHID-998812\n"
        "Phone: +91 98765 43210 | Email: arvind.verma@example.com\n"
        "DOB: 12-04-1958\n"
        "HbA1c | 8.6 % | Normal: 4.0 - 5.6 %\n"
        "LDL Cholesterol | 142 mg/dL | Optimal: < 100 mg/dL\n"
    )
    redacted, counts = redact_medical_pii(sample)
    assert "[PATIENT]" in redacted
    assert "[ID]" in redacted
    assert "[PHONE]" in redacted
    assert "[EMAIL]" in redacted
    assert "[DOB]" in redacted
    assert "Arvind Verma" not in redacted
    assert "98765 43210" not in redacted
    assert "8.6 %" in redacted
    assert "142 mg/dL" in redacted
    assert counts["total"] >= 5


def test_critical_triage_triggers_on_urgency_threshold():
    raw_text = "[Page 1]\nHbA1c | 8.9 %\nHemoglobin | 14.1 g/dL\n"
    payload = {
        "patient_info": {"name": "Test Patient", "gender": "Male"},
        "narrative_summary": "Summary",
        "clinical_metrics": [
            {"label": "HbA1c", "status": "red", "value_badge": "8.9 %", "description": "High"},
            {"label": "Hemoglobin", "status": "green", "value_badge": "14.1 g/dL", "description": "OK"},
        ],
    }
    normalized = normalize_summary_payload(payload, raw_text, language="en")
    triage = normalized["critical_triage"]
    assert triage["level"] == "critical"
    assert len(triage["triggered_markers"]) == 1
    assert triage["triggered_markers"][0]["label"] == "HbA1c"
    assert normalized["clinical_metrics"][0]["urgency_triggered"] is True


def test_local_only_summary_and_followup_never_require_cloud():
    raw_text = (
        "[Page 1]\n"
        "Patient Name: Sunita Rao | Age: 64 Yrs | Gender: Female\n"
        "HbA1c | 8.5 % | Normal: 4.0 - 5.6 %\n"
        "Hemoglobin | 12.8 g/dL | Normal: 12.0 - 15.5 g/dL\n"
    )
    out = simplify_medical_report(raw_text, language="en", local_only=True)
    assert "HbA1c" in out
    rid = f"local-test-{uuid.uuid4().hex[:6]}"
    medilo_app.REPORT_CONTEXTS[rid] = {
        "ready": True,
        "status": "Complete",
        "raw_text": raw_text,
        "summary_data": normalize_summary_payload(
            {"clinical_metrics": [{"label": "HbA1c", "status": "red", "value_badge": "8.5 %", "description": "Elevated"}]},
            raw_text,
            language="en",
        ),
        "language": "en",
        "privacy_mode": "local_only",
    }
    try:
        res = _request(
            "POST",
            "/ask-followup",
            json={"reportId": rid, "question": "What is my HbA1c?", "language": "en", "includeVoice": True},
        )
        assert res.status_code == 200
        body = res.json()
        assert "8.5" in body["answer"]
        assert body["audioUrl"] is None
    finally:
        medilo_app.REPORT_CONTEXTS.pop(rid, None)


def test_trends_compare_and_sources_endpoints():
    uname = f"trenduser_{uuid.uuid4().hex[:6]}"
    reg = _request("POST", "/auth/register", json={"username": uname, "password": "Password123", "displayName": "Trend User"})
    assert reg.status_code == 200
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    r1 = _request("POST", "/demo-report", json={"language": "en"}, headers=headers)
    assert r1.status_code == 200
    rid1 = r1.json()["reportId"]

    rid2 = f"demo-improved-{uuid.uuid4().hex[:6]}"
    improved_raw = "[Page 1]\nHbA1c | 5.4 % | Normal: 4.0 - 5.6 %\nLDL Cholesterol | 95 mg/dL\n"
    improved_summary = normalize_summary_payload(
        {
            "patient_info": {"name": "Ramesh Sharma", "date": "16 Dec 2026"},
            "clinical_metrics": [
                {"label": "HbA1c", "status": "green", "value_badge": "5.4 %", "description": "Back to normal"},
                {"label": "LDL Cholesterol", "status": "green", "value_badge": "95 mg/dL", "description": "Optimal"},
            ],
        },
        improved_raw,
        language="en",
    )
    medilo_app.REPORT_CONTEXTS[rid2] = {
        "ready": True,
        "status": "Complete",
        "raw_text": improved_raw,
        "summary_data": improved_summary,
        "language": "en",
        "user_id": reg.json()["user"]["id"],
        "filename": "Followup_Lab.pdf",
        "privacy_mode": "standard",
    }
    medilo_app.save_session(
        rid2,
        improved_summary,
        "en",
        raw_text=improved_raw,
        user_id=reg.json()["user"]["id"],
        filename="Followup_Lab.pdf",
    )

    try:
        trends_res = _request("GET", "/trends", headers=headers)
        assert trends_res.status_code == 200
        trends_body = trends_res.json()
        assert trends_body["reportCount"] >= 2
        hba1c_series = next((s for s in trends_body["series"] if s["marker"] == "HbA1c"), None)
        assert hba1c_series is not None
        assert len(hba1c_series["points"]) >= 2

        cmp_res = _request("GET", f"/compare-reports?currentId={rid2}&previousId={rid1}&language=en", headers=headers)
        assert cmp_res.status_code == 200
        cmp_body = cmp_res.json()
        assert cmp_body["improvedCount"] >= 1
        assert "HbA1c" in cmp_body["summary"]

        src_res = _request("GET", f"/report/{rid1}/sources", headers=headers)
        assert src_res.status_code == 200
        src_body = src_res.json()
        assert len(src_body["pages"]) == 2
        assert src_body["pages"][0]["page"] == 1

        # Unit check on direct helper
        direct_cmp = compare_reports(
            {"report_id": rid2, "summary_data": improved_summary},
            {"report_id": rid1, "summary_data": r1.json()["data"]},
            language="hi",
        )
        assert "सुधार" in direct_cmp["summary"]
        direct_trends = build_user_trends([
            {"report_id": rid1, "summary_data": r1.json()["data"], "created_at": "2026-12-01"},
            {"report_id": rid2, "summary_data": improved_summary, "created_at": "2026-12-16"},
        ])
        assert direct_trends["reportCount"] == 2
    finally:
        _request("DELETE", f"/report/{rid1}", headers=headers)
        _request("DELETE", f"/report/{rid2}", headers=headers)


def test_multislice_dicom_extraction(tmp_path):
    dcm_path = tmp_path / "multislice.dcm"
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    file_meta.MediaStorageSOPInstanceUID = generate_uid()
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = Dataset()
    ds.file_meta = file_meta
    ds.is_little_endian = True
    ds.is_implicit_VR = False
    ds.SOPClassUID = file_meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = file_meta.MediaStorageSOPInstanceUID
    ds.Modality = "CT"
    ds.BodyPartExamined = "CHEST"
    ds.PixelSpacing = [0.75, 0.75]
    ds.Rows = 32
    ds.Columns = 32
    ds.NumberOfFrames = 6
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 8
    ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    arr = np.linspace(0, 255, 6 * 32 * 32, dtype=np.uint8).reshape((6, 32, 32))
    ds.PixelData = arr.tobytes()
    pydicom.dcmwrite(str(dcm_path), ds, enforce_file_format=True)

    mid_png, slices, meta = convert_dicom_series(str(dcm_path))
    assert len(mid_png) > 0
    assert len(slices) == 6
    assert meta["slice_count"] == 6
    assert meta["pixel_spacing"] == [0.75, 0.75]


def test_pwa_routes_and_upload_privacy_flags(tmp_path):
    manifest_res = _request("GET", "/manifest.webmanifest")
    assert manifest_res.status_code == 200
    assert manifest_res.json()["short_name"] == "Medilo"

    sw_res = _request("GET", "/sw.js")
    assert sw_res.status_code == 200
    assert "medilo-observatory-v1" in sw_res.text

    import fitz

    pdf_path = tmp_path / "privacy_lab.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 50),
        "Medilo Diagnostics Laboratory Report\n"
        "Patient Name: Ramesh Kumar | Age: 67 Yrs | Gender: Male\n"
        "Phone: +91 98765 43210 | Email: ramesh@example.com\n"
        "HbA1c (Glycated Hemoglobin) | 8.4 % | Normal: 4.0 - 5.6 %\n"
        "Hemoglobin (Hb) | 14.2 g/dL | Normal: 13.5 - 17.5 g/dL\n",
    )
    doc.save(str(pdf_path))
    doc.close()

    with open(pdf_path, "rb") as f:
        up = _request(
            "POST",
            "/upload",
            files={"file": ("privacy_lab.pdf", f.read(), "application/pdf")},
            data={"language": "en", "redactPii": "true", "localOnly": "true"},
        )
    assert up.status_code == 200
    rid = up.json()["reportId"]
    try:
        rep = _request("GET", f"/report/{rid}")
        assert rep.status_code == 200
        body = rep.json()
        assert body["privacyMode"] == "local_only"
        assert body["data"]["critical_triage"]["level"] == "critical"

        src = _request("GET", f"/report/{rid}/sources")
        assert src.status_code == 200
        joined = "\n".join(src.json()["pages"][0]["lines"])
        assert "Ramesh Kumar" not in joined
        assert "98765 43210" not in joined
        assert "8.4 %" in joined
    finally:
        _request("DELETE", f"/report/{rid}")
