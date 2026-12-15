"""
Medical imaging compatibility helper for Medilo.

Supports DICOM (.dcm) conversion, lab-photo vs. raw-scan classification,
and safe non-diagnostic visual observation generation via Gemini Vision (httpx).
"""
import base64
import io
import json
import logging
import re

import httpx
from PIL import Image

from config import Config

logger = logging.getLogger("Medilo.Imaging")

_LAB_KEYWORDS_RE = re.compile(
    r"\b(mg/dl|g/dl|miu/l|ng/ml|u/l|lakhs|hba1c|hemoglobin|haemoglobin|cholesterol|"
    r"triglycerides|creatinine|bilirubin|platelets|glucose|reference\s*range|biological\s*ref)\b",
    re.IGNORECASE,
)

_IMAGE_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def make_preview_data_url(img_bytes: bytes, max_dim: int = 900) -> str:
    """Resize image bytes cleanly and encode as a compact JPEG data URL for UI preview."""
    try:
        with Image.open(io.BytesIO(img_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((max_dim, max_dim))
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=84)
            b64 = base64.b64encode(out.getvalue()).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"
    except Exception as exc:
        logger.warning(f"Preview encoding skipped: {exc}")
        return ""


def convert_dicom_to_png(dcm_path: str) -> tuple[bytes, dict]:
    """Read a DICOM (.dcm) file and return (png_bytes, metadata_dict)."""
    import numpy as np
    import pydicom

    ds = pydicom.dcmread(dcm_path)
    meta = {
        "modality": str(getattr(ds, "Modality", "") or "Medical Scan").strip(),
        "body_part": str(getattr(ds, "BodyPartExamined", "") or "").strip(),
        "patient_name": str(getattr(ds, "PatientName", "") or "").replace("^", " ").strip(),
        "study_date": str(getattr(ds, "StudyDate", "") or "").strip(),
        "institution": str(getattr(ds, "InstitutionName", "") or "").strip(),
    }

    arr = ds.pixel_array.astype(np.float32)
    if arr.ndim == 3:
        # Multi-frame or RGB: pick middle slice if grayscale stack, else keep RGB
        if arr.shape[-1] not in (3, 4):
            arr = arr[arr.shape[0] // 2]

    slope = float(getattr(ds, "RescaleSlope", 1.0) or 1.0)
    intercept = float(getattr(ds, "RescaleIntercept", 0.0) or 0.0)
    arr = arr * slope + intercept

    if str(getattr(ds, "PhotometricInterpretation", "")).upper() == "MONOCHROME1":
        arr = -arr

    min_v = float(np.min(arr))
    max_v = float(np.max(arr))
    if max_v > min_v:
        arr = ((arr - min_v) / (max_v - min_v)) * 255.0
    else:
        arr = np.zeros_like(arr)

    img = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue(), meta


def classify_image_input(ocr_text: str) -> str:
    """Classify an uploaded image as 'lab_document' or 'imaging_scan' from OCR text."""
    text = (ocr_text or "").strip()
    if not text:
        return "imaging_scan"
    alnum = sum(1 for ch in text if ch.isalnum())
    lab_hits = len(_LAB_KEYWORDS_RE.findall(text))
    num_hits = len(re.findall(r"\b\d+(?:\.\d+)?\b", text))
    if lab_hits >= 2 or (alnum >= 180 and num_hits >= 6):
        return "lab_document"
    return "imaging_scan"


def _default_imaging_safety_note(language: str) -> str:
    if language == "hi":
        return (
            "यह केवल देखने योग्य विवरण और तैयारी के लिए है—निश्चित निदान नहीं। "
            "कृपया सटीक रिपोर्ट और इलाज के लिए अपने रेडियोलॉजिस्ट या डॉक्टर से पुष्टि अवश्य कराएं।"
        )
    return (
        "These are plain-language visual observations to help you prepare—not a medical diagnosis. "
        "Please have a qualified radiologist or physician confirm the scan."
    )


def _normalize_imaging_payload(
    raw_data: dict,
    language: str,
    preview_data_url: str,
    dicom_meta: dict | None = None,
) -> tuple[dict, str]:
    """Normalize Gemini Vision imaging output into Medilo's ReportData schema + RAG raw_text."""
    is_hi = language == "hi"
    meta = dicom_meta or {}
    p_info = raw_data.get("patient_info") if isinstance(raw_data.get("patient_info"), dict) else {}
    findings = raw_data.get("imaging_findings") if isinstance(raw_data.get("imaging_findings"), dict) else {}

    modality = str(findings.get("modality") or meta.get("modality") or ("मेडिकल स्कैन" if is_hi else "Medical Scan")).strip()
    body_part = str(findings.get("body_part") or meta.get("body_part") or ("सामान्य क्षेत्र" if is_hi else "General Region")).strip()
    scan_quality = str(findings.get("scan_quality") or ("समीक्षा के लिए उपयुक्त" if is_hi else "Readable for visual overview")).strip()

    raw_obs = findings.get("observations")
    observations = [str(o).strip() for o in raw_obs if str(o).strip()] if isinstance(raw_obs, list) else []
    if not observations:
        observations = [
            "स्कैन अपलोड हो गया है। सटीक व्याख्या के लिए रेडियोलॉजिस्ट की रिपोर्ट के साथ देखें।"
            if is_hi
            else "Scan uploaded. Review alongside your radiologist's formal report for full clinical context."
        ]

    raw_qs = findings.get("questions_for_doctor")
    questions = [str(q).strip() for q in raw_qs if str(q).strip()] if isinstance(raw_qs, list) else []
    if not questions:
        questions = (
            [
                "क्या इस स्कैन में कोई ऐसा हिस्सा है जिस पर तुरंत ध्यान देना ज़रूरी है?",
                "क्या मुझे पिछले स्कैन से तुलना या किसी और जांच की ज़रूरत है?",
            ]
            if is_hi
            else [
                "Are there any areas on this scan that need closer follow-up?",
                "Should we compare this image with any earlier scans or lab tests?",
            ]
        )

    safety_note = _default_imaging_safety_note(language)
    narrative = str(raw_data.get("narrative_summary") or "").strip()
    if not narrative:
        narrative = (
            f"यह {modality} ({body_part}) इमेज है। नीचे दिए गए बिंदु केवल सरल समझ के लिए हैं; अंतिम पुष्टि आपके डॉक्टर या रेडियोलॉजिस्ट करेंगे।"
            if is_hi
            else f"This appears to be a {modality} ({body_part}) image. Below are plain-language visual observations to help you discuss it with your radiologist or doctor."
        )

    patient_info = {
        "name": p_info.get("name") or meta.get("patient_name") or "Valued Patient",
        "age": p_info.get("age") or "N/A",
        "gender": p_info.get("gender") or "N/A",
        "centre": p_info.get("centre") or meta.get("institution") or "Imaging Center",
        "date": p_info.get("date") or meta.get("study_date") or "Today",
        "report_no": p_info.get("report_no") or "SCAN",
    }

    default_urgent = {
        "title": "रेडियोलॉजिस्ट की पुष्टि आवश्यक" if is_hi else "Radiologist Confirmation Needed",
        "description": safety_note,
    }
    urgent_action = raw_data.get("urgent_action") if isinstance(raw_data.get("urgent_action"), dict) else default_urgent

    summary_data = {
        "report_type": "imaging",
        "preview_data_url": preview_data_url,
        "patient_info": patient_info,
        "narrative_summary": narrative,
        "clinical_metrics": [],
        "imaging_findings": {
            "modality": modality,
            "body_part": body_part,
            "scan_quality": scan_quality,
            "observations": observations[:6],
            "questions_for_doctor": questions[:4],
            "safety_note": safety_note,
        },
        "urgent_action": urgent_action,
        "aiInsight": str(raw_data.get("ai_insight") or raw_data.get("aiInsight") or (f"{modality} — {body_part}")),
        "keyFocus": str(raw_data.get("key_focus") or raw_data.get("keyFocus") or safety_note),
    }

    raw_text = "\n".join(
        [
            "[Page 1]",
            f"Modality: {modality} | Body Part: {body_part} | Quality: {scan_quality}",
            f"Summary: {narrative}",
            "Visual Observations:",
            *[f"- {o}" for o in observations],
            "Questions for Doctor:",
            *[f"- {q}" for q in questions],
        ]
    )
    return summary_data, raw_text


def analyze_medical_imaging(
    img_bytes: bytes,
    mime_type: str = "image/jpeg",
    language: str = "en",
    dicom_meta: dict | None = None,
) -> tuple[dict, str]:
    """
    Analyze a raw medical imaging scan (X-Ray, MRI, CT, Ultrasound) using Gemini Vision
    with strict non-diagnostic safety framing, returning (summary_data, raw_text).
    """
    preview_data_url = make_preview_data_url(img_bytes)
    api_key = (Config.GEMINI_API_KEY or "").strip()
    is_hi = language == "hi"

    if not api_key or api_key.startswith("your_"):
        return _normalize_imaging_payload({}, language, preview_data_url, dicom_meta)

    lang_rule = (
        "Write ALL human-readable fields (narrative_summary, modality, body_part, scan_quality, observations, questions_for_doctor, urgent_action, ai_insight, key_focus) in simple, respectful Hindi (Devanagari script)."
        if is_hi
        else "Write ALL human-readable fields in simple, reassuring everyday English."
    )
    meta_hint = f"\nDICOM Metadata: {json.dumps(dicom_meta)}" if dicom_meta else ""

    prompt = (
        "You are Medilo, a compassionate medical imaging guide helping patients prepare for their doctor visit.\n"
        "CRITICAL SAFETY RULES:\n"
        "1. NEVER state a definitive diagnosis or claim a raw scan is 100% normal.\n"
        "2. Describe visible anatomical structures, image type (e.g., Chest X-Ray, Brain MRI, CT, Ultrasound), and any notable visual areas calmly using hedging language ('appears', 'visible', 'to confirm with your radiologist').\n"
        "3. Provide 3-4 practical questions the patient can ask their doctor or radiologist.\n"
        f"4. {lang_rule}\n"
        "Return ONLY valid JSON matching:\n"
        "{\n"
        '  "patient_info": {"name": "...", "age": "...", "gender": "...", "centre": "...", "date": "...", "report_no": "..."},\n'
        '  "narrative_summary": "2-3 warm plain-language sentences explaining what scan this is and what is visible.",\n'
        '  "imaging_findings": {\n'
        '    "modality": "X-Ray / MRI / CT / Ultrasound",\n'
        '    "body_part": "...",\n'
        '    "scan_quality": "...",\n'
        '    "observations": ["observation 1", "observation 2", "observation 3"],\n'
        '    "questions_for_doctor": ["question 1", "question 2", "question 3"]\n'
        "  },\n"
        '  "urgent_action": {"title": "...", "description": "..."},\n'
        '  "ai_insight": "1 concise sentence",\n'
        '  "key_focus": "1 concise next step"\n'
        "}"
        + meta_hint
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inlineData": {
                            "mimeType": mime_type or "image/jpeg",
                            "data": base64.b64encode(img_bytes).decode("ascii"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {"maxOutputTokens": 2048, "temperature": 0.2},
    }

    parsed: dict = {}
    for candidate_model in (Config.GEMINI_MODEL, Config.GEMINI_FALLBACK_MODEL):
        if not candidate_model:
            continue
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent?key={api_key}"
        try:
            resp = httpx.post(url, json=payload, timeout=25.0)
            if resp.status_code == 200:
                data = resp.json()
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                if text:
                    cleaned = re.sub(r"```json\s*|```\s*", "", text).strip()
                    m = re.search(r"(\{.*\})", cleaned, re.DOTALL)
                    if m:
                        parsed = json.loads(m.group(1))
                        break
        except Exception as exc:
            logger.warning(f"Imaging analysis error ({candidate_model}): {exc}")

    return _normalize_imaging_payload(parsed, language, preview_data_url, dicom_meta)
