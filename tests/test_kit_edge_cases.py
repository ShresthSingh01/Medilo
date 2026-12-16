"""Comprehensive edge-case matrix for Medilo features 1, 5, 6, and core pipelines."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
import sqlite3
from unittest.mock import patch
import uuid

import httpx
import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid
import pytest

import app as medilo_app
from config import Config
from utils.ai_helper import (
    BIOMARKERS_KB,
    _matches_range_expr,
    answer_followup_question,
    normalize_summary_payload,
    simplify_medical_report,
    translate_summary_payload,
)
from utils.imaging_helper import convert_dicom_series
from utils.privacy_helper import build_deterministic_local_summary, redact_medical_pii
import utils.session_store as session_store
from utils.trends_helper import build_user_trends, compare_reports, extract_numeric_reading


def _request(method: str, url: str, **kwargs) -> httpx.Response:
    async def _run():
        transport = httpx.ASGITransport(app=medilo_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)

    return asyncio.run(_run())


def _boundary_probe(expr: str) -> float | None:
    """Choose a deterministic numeric value guaranteed to satisfy a threshold expression."""
    cleaned = str(expr or "").replace(",", "").strip()
    if not cleaned:
        return None
    import re

    range_m = re.search(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)", cleaned)
    if range_m:
        lo, hi = float(range_m.group(1)), float(range_m.group(2))
        return round((lo + hi) / 2.0, 2)
    lt_m = re.search(r"<\s*=?\s*(\d+(?:\.\d+)?)", cleaned)
    if lt_m:
        bound = float(lt_m.group(1))
        return round(bound * 0.5, 2) if bound > 1 else round(max(0.05, bound - 0.1), 2)
    gt_m = re.search(r">\s*=?\s*(\d+(?:\.\d+)?)", cleaned)
    if gt_m:
        bound = float(gt_m.group(1))
        return round(bound + 1.5, 2)
    return None


def test_every_biomarker_urgency_threshold_triggers_critical_triage():
    assert len(BIOMARKERS_KB) >= 10
    tested = 0
    for entry in BIOMARKERS_KB:
        urgency = entry.get("urgency_threshold")
        probe = _boundary_probe(urgency)
        if probe is None:
            continue
        tested += 1
        marker = entry["marker"]
        raw_text = f"[Page 1]\n{marker} | {probe:g}\n"
        payload = {
            "patient_info": {"name": "Probe Patient", "gender": "Female"},
            "narrative_summary": "Summary",
            "clinical_metrics": [
                {"label": marker, "status": "green", "value_badge": f"{probe:g}", "description": "Check"}
            ],
        }
        norm = normalize_summary_payload(payload, raw_text, language="en")
        assert norm["clinical_metrics"][0]["status"] == "red", f"{marker} failed red override for {probe}"
        assert norm["clinical_metrics"][0]["urgency_triggered"] is True, f"{marker} failed urgency_triggered"
        assert norm["critical_triage"]["level"] == "critical"
    assert tested >= 8


def test_gender_specific_hemoglobin_normal_range():
    raw_text = "[Page 1]\nHemoglobin | 12.6 g/dL\n"
    base_payload = {
        "narrative_summary": "Check Hb.",
        "clinical_metrics": [{"label": "Hemoglobin", "status": "red", "value_badge": "12.6 g/dL", "description": "Hb"}],
    }
    female_norm = normalize_summary_payload({**base_payload, "patient_info": {"gender": "Female"}}, raw_text, "en")
    male_norm = normalize_summary_payload({**base_payload, "patient_info": {"gender": "Male"}}, raw_text, "en")
    assert female_norm["clinical_metrics"][0]["status"] == "green"
    assert male_norm["clinical_metrics"][0]["status"] in ("red", "yellow")


def test_matches_range_expr_edge_cases():
    assert _matches_range_expr(5.0, "4.0-5.6%") is True
    assert _matches_range_expr(6.5, ">6.5%") is False
    assert _matches_range_expr(6.5, ">=6.5%") is True
    assert _matches_range_expr(99.9, "<100 mg/dL") is True
    assert _matches_range_expr(100.0, "<=100 mg/dL") is True
    assert _matches_range_expr(5.0, "") is False


def test_pii_redaction_preserves_clinical_values_and_masks_identifiers():
    text = (
        "[Page 1]\n"
        "Lab Report Date: 16 Dec 2026 | Report No: LAB-88991\n"
        "Patient Name: Priya Deshmukh | UHID: UH992011 | DOB: 04/05/1956\n"
        "Phone: +91 98201 44556 | Email: priya.d@clinic.org\n"
        "Address: 42 MG Road, Pune 411001\n"
        "Aadhaar: 1234-5678-9012\n"
        "HbA1c | 8.3 % | Normal: 4.0 - 5.6 %\n"
        "Vitamin B12 | 210 pg/mL | Normal: 200 - 900 pg/mL\n"
        "Platelets | 2.15 lakhs/cumm | Normal: 1.5 - 4.5 lakhs/cumm\n"
    )
    redacted, stats = redact_medical_pii(text)
    assert stats["total"] >= 6
    for secret in ("Priya Deshmukh", "UH992011", "04/05/1956", "98201", "priya.d@clinic.org", "42 MG Road", "1234-5678-9012"):
        assert secret not in redacted
    for clinical in ("[Page 1]", "8.3 %", "4.0 - 5.6 %", "210 pg/mL", "2.15 lakhs/cumm", "16 Dec 2026"):
        assert clinical in redacted


def test_deterministic_local_summary_ignores_digits_inside_marker_names():
    raw_text = (
        "[Page 1]\n"
        "HbA1c 7.9 %\n"
        "Vitamin D 24 ng/mL\n"
        "Platelets 2.1 lakhs\n"
    )
    en_sum = build_deterministic_local_summary(raw_text, BIOMARKERS_KB, language="en")
    hi_sum = build_deterministic_local_summary(raw_text, BIOMARKERS_KB, language="hi")
    by_label = {m["label"]: m for m in en_sum["clinical_metrics"]}
    assert by_label["HbA1c"]["value_badge"].startswith("7.9")
    assert by_label["Vitamin D"]["value_badge"].startswith("24")
    assert by_label["Platelets"]["value_badge"].startswith("2.1")
    assert "स्थानीय मोड" in hi_sum["narrative_summary"]


def test_local_only_mode_makes_zero_cloud_calls():
    raw_text = "[Page 1]\nHbA1c | 8.7 % | Normal: 4.0 - 5.6 %\n"
    with (
        patch("utils.ai_helper._generate_with_gemini", side_effect=AssertionError("Gemini must not be called")),
        patch("utils.ai_helper.chat_with_report", side_effect=AssertionError("PageIndex must not be called")),
        patch("utils.ai_helper._generate_with_local_qwen", return_value=("", None)),
    ):
        summary_raw = simplify_medical_report(raw_text, language="en", local_only=True)
        parsed = json.loads(summary_raw)
        assert parsed["clinical_metrics"][0]["label"] == "HbA1c"

        norm = normalize_summary_payload(parsed, raw_text, language="en")
        ans, ev = answer_followup_question(
            report_id="local-zero-cloud",
            question="What is my HbA1c?",
            language="en",
            pi_doc_id="pi-should-be-ignored",
            kb_data=BIOMARKERS_KB,
            raw_text=raw_text,
            summary_data=norm,
            return_evidence=True,
            local_only=True,
        )
        assert "8.7" in ans
        assert ev["source_type"] == "chunked_rag"

        hi_trans = translate_summary_payload(norm, "hi", local_only=True)
        assert hi_trans["critical_triage"]["level"] == "critical"
        assert "गंभीर" in hi_trans["critical_triage"]["guidance"]


def test_redact_pii_skips_pageindex_cloud_upload(tmp_path):
    import fitz

    pdf_path = tmp_path / "pii_skip_pi.pdf"
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text(
        (40, 40),
        "Medilo Clinical Lab Report\n"
        "Patient Name: Kavita Nair | Phone: 9811122334\n"
        "Hemoglobin | 13.5 g/dL | Normal: 12.0 - 15.5 g/dL\n",
    )
    doc.save(str(pdf_path))
    doc.close()

    with (
        patch("app.index_report", side_effect=AssertionError("PageIndex must not receive unredacted PDF")) as _,
        patch("utils.ai_helper._generate_with_gemini", return_value=("", None)),
        patch("utils.ai_helper._generate_with_local_qwen", return_value=("", None)),
    ):
        with open(pdf_path, "rb") as f:
            res = _request(
                "POST",
                "/upload",
                files={"file": ("pii_skip_pi.pdf", f.read(), "application/pdf")},
                data={"language": "en", "redactPii": "true", "localOnly": "true"},
            )
    assert res.status_code == 200
    rid = res.json()["reportId"]
    rep = _request("GET", f"/report/{rid}")
    assert rep.status_code == 200
    assert rep.json()["privacyMode"] == "redacted" or rep.json()["privacyMode"] == "local_only"


def test_trends_and_compare_edge_cases():
    assert extract_numeric_reading("Reactive") == (None, "")
    assert extract_numeric_reading("2.35 lakhs/cumm") == (235000.0, "lakhs/cumm")

    empty = build_user_trends([])
    assert empty == {"reportCount": 0, "series": []}

    sessions = [
        {
            "report_id": "img-1",
            "summary_data": {"report_type": "imaging", "clinical_metrics": []},
            "created_at": "2026-10-01 10:00:00",
        },
        {
            "report_id": "lab-1",
            "filename": "Oct.pdf",
            "created_at": "2026-10-05 10:00:00",
            "summary_data": {
                "patient_info": {"date": "05 Oct 2026"},
                "clinical_metrics": [
                    {"label": "HbA1c", "status": "red", "value_badge": "7.6 %"},
                    {"label": "CRP", "status": "green", "value_badge": "Negative"},
                    {"label": "Vitamin D", "status": "yellow", "value_badge": "19 ng/mL"},
                ],
            },
        },
        {
            "report_id": "lab-2",
            "filename": "Dec.pdf",
            "created_at": "2026-12-10 10:00:00",
            "summary_data": {
                "patient_info": {"date": "2026-12-10"},
                "clinical_metrics": [
                    {"label": "HbA1c", "status": "yellow", "value_badge": "6.1 %"},
                    {"label": "LDL Cholesterol", "status": "red", "value_badge": "172 mg/dL"},
                ],
            },
        },
    ]

    trends = build_user_trends(sessions)
    assert trends["reportCount"] == 2
    hba1c = next(s for s in trends["series"] if s["marker"] == "HbA1c")
    assert len(hba1c["points"]) == 2
    assert hba1c["latestDelta"] == -1.5
    assert hba1c["trendDirection"] == "down"

    cmp_en = compare_reports(sessions[2], sessions[1], language="en")
    by_marker = {i["marker"]: i for i in cmp_en["items"]}
    assert by_marker["HbA1c"]["changeType"] == "improved"
    assert by_marker["LDL Cholesterol"]["changeType"] == "new"
    assert by_marker["Vitamin D"]["changeType"] == "missing"


def test_dicom_edge_cases_stack_rgb_and_flat_array(tmp_path):
    # 1) 30-frame stack -> sampled down to 24 slices
    stack_path = tmp_path / "stack30.dcm"
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.Modality = "MRI"
    ds.PhotometricInterpretation = "MONOCHROME1"
    ds.Rows = 16
    ds.Columns = 16
    ds.NumberOfFrames = 30
    ds.SamplesPerPixel = 1
    ds.BitsAllocated = 8
    ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PixelData = np.zeros((30, 16, 16), dtype=np.uint8).tobytes()  # flat zero-variance stack
    pydicom.dcmwrite(str(stack_path), ds, enforce_file_format=True)

    mid_png, slices, dicom_meta = convert_dicom_series(str(stack_path), max_slices=24)
    assert len(mid_png) > 0
    assert len(slices) == 24
    assert dicom_meta["slice_count"] == 30
    assert dicom_meta["pixel_spacing"] is None

    # 2) RGB single frame
    rgb_path = tmp_path / "rgb.dcm"
    ds2 = Dataset()
    ds2.file_meta = meta
    ds2.SOPClassUID = meta.MediaStorageSOPClassUID
    ds2.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds2.Modality = "US"
    ds2.PhotometricInterpretation = "RGB"
    ds2.Rows = 16
    ds2.Columns = 16
    ds2.SamplesPerPixel = 3
    ds2.PlanarConfiguration = 0
    ds2.BitsAllocated = 8
    ds2.BitsStored = 8
    ds2.HighBit = 7
    ds2.PixelRepresentation = 0
    ds2.PixelData = np.full((16, 16, 3), 120, dtype=np.uint8).tobytes()
    pydicom.dcmwrite(str(rgb_path), ds2, enforce_file_format=True)

    rgb_png, rgb_slices, rgb_meta = convert_dicom_series(str(rgb_path))
    assert len(rgb_png) > 0
    assert rgb_slices == []
    assert rgb_meta["slice_count"] == 1


def test_sources_and_compare_security_and_expired_token():
    uname = f"sec_{uuid.uuid4().hex[:6]}"
    reg = _request("POST", "/auth/register", json={"username": uname, "password": "Password123"})
    token = reg.json()["token"]

    # Expired token must be rejected
    expired_tok = "expired-test-token"
    with sqlite3.connect(session_store.DB_PATH) as conn:
        past = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO auth_tokens (token, user_id, expires_at) VALUES (?, ?, ?)",
            (expired_tok, reg.json()["user"]["id"], past),
        )
        conn.commit()
    assert _request("GET", "/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code == 401

    # Unmarked raw_text defaults cleanly to Page 1
    rid = f"src-nopage-{uuid.uuid4().hex[:6]}"
    medilo_app.REPORT_CONTEXTS[rid] = {
        "ready": True,
        "raw_text": "Hemoglobin 13.0 g/dL\nHbA1c 5.5 %\n",
        "summary_data": {"clinical_metrics": []},
        "user_id": reg.json()["user"]["id"],
        "filename": "plain.pdf",
    }
    res = _request("GET", f"/report/{rid}/sources", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert res.json()["pages"][0]["page"] == 1
    assert len(res.json()["pages"][0]["lines"]) == 2

    # Missing IDs return 404
    assert _request("GET", "/report/nonexistent-id/sources").status_code == 404
    assert _request("GET", "/compare-reports?currentId=missing1&previousId=missing2").status_code == 404
