import asyncio
import io
import json
import uuid
from unittest.mock import patch

import fitz
import httpx
import numpy as np
from PIL import Image, ImageDraw
import pydicom
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage

import app as medilo_app
from utils.ai_helper import normalize_summary_payload, translate_summary_payload
from utils.imaging_helper import (
    analyze_medical_imaging,
    classify_image_input,
    convert_dicom_to_png,
)
from utils.murf_helper import _clean_text_for_tts
from utils.pdf_reader import extract_text_from_pdf


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _run():
        transport = httpx.ASGITransport(app=medilo_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_run())


def _create_synthetic_dicom(path):
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    file_meta.MediaStorageSOPInstanceUID = pydicom.uid.generate_uid()
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    file_meta.ImplementationClassUID = pydicom.uid.generate_uid()

    ds = FileDataset(str(path), {}, file_meta=file_meta, preamble=b"\0" * 128)
    ds.Modality = "CR"
    ds.BodyPartExamined = "CHEST"
    ds.PatientName = "Verma^Arvind"
    ds.StudyDate = "20261215"
    ds.InstitutionName = "MetroCare Imaging"
    ds.PhotometricInterpretation = "MONOCHROME1"
    ds.SamplesPerPixel = 1
    ds.Rows = 64
    ds.Columns = 64
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0

    arr = np.linspace(100, 4000, 64 * 64, dtype=np.uint16).reshape((64, 64))
    ds.PixelData = arr.tobytes()
    ds.save_as(str(path), enforce_file_format=True)


def test_brutal_auth_security_and_cross_user_isolation():
    suffix = uuid.uuid4().hex[:6]
    ua, ub = f"jury_a_{suffix}", f"jury_b_{suffix}"

    # Validation checks
    assert _request("POST", "/auth/register", json={"username": "ab", "password": "secret123"}).status_code == 400
    assert _request("POST", "/auth/register", json={"username": ua, "password": "123"}).status_code == 400
    assert _request("GET", "/history").status_code == 401
    assert _request("GET", "/auth/me").status_code == 401

    reg_a = _request("POST", "/auth/register", json={"username": ua, "password": "secret123", "displayName": "Jury A"})
    assert reg_a.status_code == 200
    tok_a = reg_a.json()["token"]

    # Duplicate user & wrong password
    assert _request("POST", "/auth/register", json={"username": ua, "password": "secret123"}).status_code == 400
    assert _request("POST", "/auth/login", json={"username": ua, "password": "wrongpass"}).status_code == 401

    reg_b = _request("POST", "/auth/register", json={"username": ub, "password": "secret123", "displayName": "Jury B"})
    assert reg_b.status_code == 200
    tok_b = reg_b.json()["token"]

    # User A creates report
    demo_a = _request("POST", "/demo-report", json={"language": "en"}, headers={"Authorization": f"Bearer {tok_a}"})
    assert demo_a.status_code == 200
    rid_a = demo_a.json()["reportId"]

    # Cross-user 403 checks on every report route
    hb = {"Authorization": f"Bearer {tok_b}"}
    assert _request("GET", f"/status/{rid_a}", headers=hb).status_code == 403
    assert _request("GET", f"/report/{rid_a}", headers=hb).status_code == 403
    assert _request("POST", "/translate-report", json={"reportId": rid_a, "language": "hi"}, headers=hb).status_code == 403
    assert _request("POST", "/ask-followup", json={"reportId": rid_a, "question": "HbA1c?", "language": "en"}, headers=hb).status_code == 403
    assert _request("DELETE", f"/report/{rid_a}", headers=hb).status_code == 403

    # Logout revokes token
    assert _request("POST", "/auth/logout", headers={"Authorization": f"Bearer {tok_b}"}).status_code == 200
    assert _request("GET", "/auth/me", headers=hb).status_code == 401

    # Owner cleanup
    assert _request("DELETE", f"/report/{rid_a}", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 200
    assert _request("GET", f"/report/{rid_a}", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 404


def test_brutal_upload_validation_and_size_limit():
    # Missing file
    assert _request("POST", "/upload").status_code == 400
    # Unsupported extension
    bad = _request("POST", "/upload", files={"file": ("malware.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 400
    # Oversized >16 MB
    big = _request("POST", "/upload", files={"file": ("huge.pdf", b"0" * (16 * 1024 * 1024 + 10), "application/pdf")})
    assert big.status_code == 413


def test_brutal_mixed_digital_and_scanned_pdf_and_late_page_verification(tmp_path):
    pdf_path = tmp_path / "mixed_multipage.pdf"
    doc = fitz.open()

    # Pages 1-4: digital filler + Page 1 header
    p1 = doc.new_page()
    p1.insert_text((50, 60), "MetroCare Diagnostic Labs | Patient: Arvind Verma | Age: 64 Yrs")
    p1.insert_text((50, 90), "Comprehensive Health Panel - Multi-Page Report")

    # Page 2: image-only scanned page (0 selectable chars)
    img = Image.new("RGB", (600, 180), "white")
    draw = ImageDraw.Draw(img)
    draw.text((25, 45), "Hemoglobin | 13.8 g/dL | Normal: 13.0-17.0", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    p2 = doc.new_page(width=600, height=180)
    p2.insert_image(fitz.Rect(0, 0, 600, 180), stream=buf.getvalue())

    # Page 3: digital late-page metric
    p3 = doc.new_page()
    p3.insert_text((50, 70), "HbA1c (Glycated Hemoglobin) | 7.4 % | Normal: 4.0-5.6 % | Diabetic: >6.5%")
    p3.insert_text((50, 100), "Platelets | 2.35 lakhs/cumm | Normal: 150,000-450,000/mcL")
    doc.save(str(pdf_path))
    doc.close()

    with patch("utils.pdf_reader._extract_text_via_gemini_vision", return_value="[Page 2]\nHemoglobin | 13.8 g/dL"):
        extracted = extract_text_from_pdf(str(pdf_path))

    assert "[Page 1]" in extracted
    assert "[Page 2]" in extracted
    assert "[Page 3]" in extracted
    assert "7.4 %" in extracted

    # Misclassified AI output gets deterministically overridden and page-verified
    bad_ai = {
        "narrative_summary": "Summary.",
        "clinical_metrics": [
            {"label": "HbA1c", "status": "green", "value_badge": "7.4 %", "description": "Check sugar."},
            {"label": "Platelets", "status": "red", "value_badge": "2.35 lakhs/cumm", "description": "Platelets."},
            {"label": "Vitamin D", "status": "green", "value_badge": "999 ng/mL", "description": "Hallucinated"},
        ],
    }
    norm = normalize_summary_payload(bad_ai, extracted, language="en")
    m = {x["label"]: x for x in norm["clinical_metrics"]}
    assert m["HbA1c"]["status"] == "red"
    assert m["HbA1c"]["verified"] is True
    assert m["HbA1c"]["source_page"] == 3
    assert "Your reading is 7.4" in m["HbA1c"]["description"]
    assert m["Platelets"]["status"] == "green"
    assert m["Vitamin D"]["verified"] is False


def test_brutal_dicom_and_imaging_translation_pipeline(tmp_path):
    dcm_path = tmp_path / "chest_scan.dcm"
    _create_synthetic_dicom(dcm_path)

    png_bytes, meta = convert_dicom_to_png(str(dcm_path))
    assert len(png_bytes) > 100
    assert meta["modality"] == "CR"
    assert meta["body_part"] == "CHEST"
    assert "Arvind" in meta["patient_name"]

    assert classify_image_input("L PORTABLE") == "imaging_scan"
    assert classify_image_input("HbA1c 7.4 % mg/dL Hemoglobin 13.8 g/dL") == "lab_document"

    fake_vision_resp = {
        "narrative_summary": "This chest X-ray shows clear lung fields.",
        "imaging_findings": {
            "modality": "Chest X-Ray (CR)",
            "body_part": "Chest",
            "scan_quality": "Good contrast",
            "observations": ["Lung fields appear clear without obvious focal opacity."],
            "questions_for_doctor": ["Should we compare with an earlier chest X-ray?"],
        },
    }
    with patch("utils.imaging_helper.httpx.post") as mock_post:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": json.dumps(fake_vision_resp)}]}}]
        }
        summary, rag_text = analyze_medical_imaging(png_bytes, "image/png", language="en", dicom_meta=meta)

    assert summary["report_type"] == "imaging"
    assert summary["preview_data_url"].startswith("data:image/jpeg;base64,")
    assert "not a medical diagnosis" in summary["imaging_findings"]["safety_note"].lower()
    assert "[Page 1]" in rag_text

    # Translate imaging payload to Hindi while keeping preview_data_url and report_type
    hi_trans = json.dumps({
        "narrative_summary": "यह छाती का एक्स-रे है।",
        "imaging_findings": {
            "modality": "छाती का एक्स-रे",
            "body_part": "छाती",
            "scan_quality": "अच्छी गुणवत्ता",
            "observations": ["फेफड़े साफ दिखाई दे रहे हैं।"],
            "questions_for_doctor": ["क्या हमें पुराने एक्स-रे से तुलना करनी चाहिए?"],
        },
        "urgent_action": {"title": "डॉक्टर से पुष्टि", "description": "रिपोर्ट दिखाएं।"},
        "aiInsight": "छाती का एक्स-रे",
        "keyFocus": "रेडियोलॉजिस्ट से पुष्टि करें।",
    })
    with patch("utils.ai_helper._generate_with_gemini", return_value=(hi_trans, None)):
        hi_summary = translate_summary_payload(summary, "hi")

    assert hi_summary["report_type"] == "imaging"
    assert hi_summary["preview_data_url"] == summary["preview_data_url"]
    assert hi_summary["imaging_findings"]["modality"] == "छाती का एक्स-रे"


def test_brutal_truncated_hindi_json_and_tts_pronunciation():
    truncated = '{ "patient_info": {"name": "Arvind"}, "narrative_summary": "नमस्ते अरविंद जी, आपकी शुगर 7.4% है, लेकिन किडन'
    parsed = medilo_app._safe_parse_summary_json(truncated)
    assert not parsed.get("narrative_summary", "").lstrip().startswith("{")
    assert "नमस्ते अरविंद जी" in parsed.get("narrative_summary", "")

    en_spoken = _clean_text_for_tts("HbA1c 7.4%, normal 4.0-5.6%, LDL < 100 mg/dL", "en")
    hi_spoken = _clean_text_for_tts("HbA1c 7.4%, सामान्य 4.0-5.6%, LDL < 100 mg/dL", "hi")
    assert "7.4 percent" in en_spoken and "4.0 to 5.6 percent" in en_spoken and "under 100" in en_spoken
    assert "7.4 प्रतिशत" in hi_spoken and "4.0 से 5.6 प्रतिशत" in hi_spoken and "100 से कम" in hi_spoken


def test_brutal_full_upload_history_followup_delete_lifecycle(tmp_path):
    suffix = uuid.uuid4().hex[:6]
    username = f"e2e_{suffix}"
    reg = _request("POST", "/auth/register", json={"username": username, "password": "secret123", "displayName": "E2E User"})
    assert reg.status_code == 200
    headers = {"Authorization": f"Bearer {reg.json()['token']}"}

    pdf_path = tmp_path / "e2e_report.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Patient: Arvind Verma | MetroCare Labs | HbA1c: 7.4 % (4.0-5.6 %) | Hemoglobin: 13.8 g/dL")
    doc.save(str(pdf_path))
    doc.close()

    mock_summary_json = json.dumps({
        "patient_info": {"name": "Arvind Verma", "age": "64", "gender": "Male", "centre": "MetroCare Labs"},
        "narrative_summary": "Your HbA1c is 7.4%, while normal is 4.0-5.6%.",
        "clinical_metrics": [
            {"label": "HbA1c", "status": "red", "value_badge": "7.4 %", "description": "Your reading is 7.4; normal is 4.0-5.6%."},
            {"label": "Hemoglobin", "status": "green", "value_badge": "13.8 g/dL", "description": "Your reading is 13.8; normal is 13.0-17.0."},
        ],
        "urgent_action": {"title": "Consult Doctor", "description": "Discuss HbA1c."},
        "ai_insight": "HbA1c is elevated.",
        "key_focus": "Schedule follow-up.",
    })

    with patch("app.simplify_medical_report", return_value=mock_summary_json), \
         patch("app._index_report_background", return_value=None), \
         patch("app.generate_voice_summary", return_value={"audioUrl": None}):
        with open(pdf_path, "rb") as f:
            up = _request(
                "POST",
                "/upload",
                files={"file": ("e2e_report.pdf", f.read(), "application/pdf")},
                data={"language": "en"},
                headers=headers,
            )
        assert up.status_code == 200
        rid = up.json()["reportId"]

        # Wait briefly for background task in TestClient/ASGITransport
        for _ in range(10):
            st = _request("GET", f"/status/{rid}", headers=headers)
            if st.status_code == 200 and st.json().get("ready"):
                break

    rep = _request("GET", f"/report/{rid}", headers=headers)
    assert rep.status_code == 200
    assert rep.json()["ready"] is True
    assert len(rep.json()["data"]["clinical_metrics"]) == 2

    hist = _request("GET", "/history", headers=headers)
    assert hist.status_code == 200
    assert any(item["reportId"] == rid and item["filename"] == "e2e_report.pdf" for item in hist.json()["items"])

    with patch("app.answer_followup_question", return_value=("Your HbA1c is 7.4%.", {"source_type": "chunked_rag", "sources": [{"page": 1, "snippet": "HbA1c: 7.4 %"}], "verified_metrics": []})):
        qa = _request("POST", "/ask-followup", json={"reportId": rid, "question": "What is my HbA1c?", "language": "en", "includeVoice": False}, headers=headers)
        assert qa.status_code == 200
        assert "7.4" in qa.json()["answer"]

    assert _request("DELETE", f"/report/{rid}", headers=headers).status_code == 200
    assert _request("GET", f"/report/{rid}", headers=headers).status_code == 404
    hist_after = _request("GET", "/history", headers=headers)
    assert all(item["reportId"] != rid for item in hist_after.json()["items"])
