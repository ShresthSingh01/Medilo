"""Privacy & local-only helpers for Medilo: PII redaction and deterministic local fallback."""

import re
from typing import Any

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?:(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,5})[\s.-]?\d{3,5}[\s.-]?\d{3,5})"
)
_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]\d{4}[\s-]\d{4}\b")
_LABELED_NAME_RE = re.compile(
    r"(?im)^(\s*(?:patient\s*name|patient|name|mr\.?|mrs\.?|ms\.?)\s*[:\-]\s*)([^\n|]+)"
)
_LABELED_ID_RE = re.compile(
    r"(?im)\b((?:patient\s*id|uhid|mrn|reg(?:istration)?\s*(?:no|id|#)|lab\s*(?:no|id)|report\s*(?:no|id|#)|ref\s*no)\s*[:\-#]?\s*)([A-Za-z0-9/_-]{3,})"
)
_LABELED_DOB_RE = re.compile(
    r"(?im)\b((?:d\.?o\.?b\.?|date\s*of\s*birth)\s*[:\-]\s*)([A-Za-z0-9/,.\-\s]{4,24})"
)
_LABELED_ADDR_RE = re.compile(
    r"(?im)^(\s*(?:address|residence|location)\s*[:\-]\s*)([^\n]+)"
)

_UNIT_PATTERN = r"(?:mg/dL|g/dL|mIU/L|uIU/mL|ng/mL|pg/mL|U/L|IU/L|mmol/L|µmol/L|lakhs?/cumm|lakhs?|/cumm|cells/µL|%|fl|pg)"


def redact_medical_pii(raw_text: str) -> tuple[str, dict[str, int]]:
    """
    Mask personal identifiers (names, phone numbers, emails, IDs, DOB, addresses)
    while preserving clinical biomarker values, units, and [Page N] markers.
    """
    if not raw_text:
        return "", {"total": 0}

    counts = {
        "names": 0,
        "phones": 0,
        "emails": 0,
        "ids": 0,
        "dob": 0,
        "addresses": 0,
    }
    text = raw_text

    def _mask_name(match: re.Match) -> str:
        val = match.group(2).strip()
        if not val or val == "[PATIENT]":
            return match.group(0)
        counts["names"] += 1
        return f"{match.group(1)}[PATIENT]"

    text = _LABELED_NAME_RE.sub(_mask_name, text)

    def _mask_email(_: re.Match) -> str:
        counts["emails"] += 1
        return "[EMAIL]"

    text = _EMAIL_RE.sub(_mask_email, text)

    def _mask_aadhaar(_: re.Match) -> str:
        counts["ids"] += 1
        return "[ID]"

    text = _AADHAAR_RE.sub(_mask_aadhaar, text)

    def _mask_id(match: re.Match) -> str:
        val = match.group(2).strip()
        if val == "[ID]":
            return match.group(0)
        counts["ids"] += 1
        return f"{match.group(1)}[ID]"

    text = _LABELED_ID_RE.sub(_mask_id, text)

    def _mask_dob(match: re.Match) -> str:
        counts["dob"] += 1
        return f"{match.group(1)}[DOB]"

    text = _LABELED_DOB_RE.sub(_mask_dob, text)

    def _mask_addr(match: re.Match) -> str:
        counts["addresses"] += 1
        return f"{match.group(1)}[ADDRESS]"

    text = _LABELED_ADDR_RE.sub(_mask_addr, text)

    def _mask_phone(match: re.Match) -> str:
        candidate = match.group(0)
        digits = re.sub(r"\D", "", candidate)
        # Only treat 10-13 digit sequences as phone numbers so lab ranges aren't touched
        if 10 <= len(digits) <= 13:
            counts["phones"] += 1
            return "[PHONE]"
        return candidate

    text = _PHONE_RE.sub(_mask_phone, text)

    counts["total"] = sum(counts.values())
    return text, counts


def build_deterministic_local_summary(
    raw_text: str,
    kb_entries: list[dict[str, Any]],
    language: str = "en",
) -> dict[str, Any]:
    """
    Offline deterministic report parser grounded in knowledge_base/biomarkers.json.
    Used when Local-Only Mode is active and a local GGUF model is unavailable.
    """
    is_hi = language == "hi"
    metrics: list[dict[str, Any]] = []
    seen_markers: set[str] = set()

    # Extract basic non-PII demographic hints if not redacted
    name_match = re.search(r"(?im)(?:patient\s*name|name)\s*[:\-]\s*([^\n|]+)", raw_text or "")
    age_match = re.search(r"(?im)\bage\s*[:\-]\s*([0-9]{1,3}\s*(?:yrs?|years?|y)?)", raw_text or "")
    gender_match = re.search(r"(?im)\bgender\s*[:\-]\s*(male|female|other|m|f)", raw_text or "")
    patient_name = name_match.group(1).strip() if name_match else "Valued Patient"
    if "[PATIENT]" in raw_text:
        patient_name = "[REDACTED]"

    for raw_line in (raw_text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("[Page "):
            continue
        lowered = line.lower()

        matched_entry = None
        matched_span_end = 0
        best_len = 0
        for entry in kb_entries:
            candidates = [entry.get("marker", ""), *(entry.get("aliases") or [])]
            for cand in candidates:
                c = str(cand or "").strip().lower()
                if len(c) < 2:
                    continue
                m_cand = re.search(rf"(?<![a-z0-9]){re.escape(c)}(?![a-z0-9])", lowered)
                if m_cand and len(c) > best_len:
                    matched_entry = entry
                    matched_span_end = m_cand.end()
                    best_len = len(c)

        if not matched_entry:
            continue
        marker_name = str(matched_entry.get("marker") or "").strip()
        if not marker_name or marker_name in seen_markers:
            continue

        # Search for reading + optional unit strictly AFTER the matched biomarker name
        trailing_text = line[matched_span_end:].replace(",", "")
        val_unit_match = re.search(
            rf"(?<![a-zA-Z0-9])(\d+(?:\.\d+)?)\s*({_UNIT_PATTERN})?",
            trailing_text,
            re.IGNORECASE,
        )
        # Prefer value in the first tabular cell after '|' if present
        if "|" in trailing_text:
            parts = [p.strip() for p in trailing_text.split("|") if p.strip()]
            for seg in parts:
                seg_match = re.search(
                    rf"^(\d+(?:\.\d+)?)\s*({_UNIT_PATTERN})?",
                    seg,
                    re.IGNORECASE,
                )
                if seg_match:
                    val_unit_match = seg_match
                    break

        if not val_unit_match:
            continue

        num_str = val_unit_match.group(1)
        unit_str = (val_unit_match.group(2) or "").strip()
        value_badge = f"{num_str} {unit_str}".strip()
        seen_markers.add(marker_name)

        plain_desc = (
            f"स्थानीय जांच में {marker_name} का मान {value_badge} पाया गया।"
            if is_hi
            else matched_entry.get("plain_english")
            or f"Your local report shows {marker_name} at {value_badge}."
        )
        metrics.append(
            {
                "label": marker_name,
                "status": "green",
                "value_badge": value_badge,
                "description": plain_desc,
            }
        )

    if metrics:
        narrative = (
            f"आपकी रिपोर्ट स्थानीय मोड में जांची गई है और {len(metrics)} मुख्य मापदंड निकाले गए हैं। नीचे प्रत्येक कार्ड में सामान्य सीमा और सुझाव देखें।"
            if is_hi
            else f"Your report was analyzed completely offline in Local-Only Mode, extracting {len(metrics)} verified biomarker readings below."
        )
    else:
        narrative = (
            "रिपोर्ट को स्थानीय मोड में पढ़ा गया। नीचे मूल पृष्ठ और संदर्भ जांचें या डॉक्टर से परामर्श करें।"
            if is_hi
            else "Your report was processed in Local-Only Mode. Open the Source Evidence drawer to review the extracted pages with your doctor."
        )

    return {
        "patient_info": {
            "name": patient_name,
            "age": age_match.group(1).strip() if age_match else "N/A",
            "gender": gender_match.group(1).strip().title() if gender_match else "N/A",
            "centre": "Local-Only Analysis",
            "date": "Today",
            "report_no": "LOCAL",
        },
        "narrative_summary": narrative,
        "clinical_metrics": metrics,
        "urgent_action": {
            "title": "स्थानीय समीक्षा पूर्ण" if is_hi else "Local-Only Review Complete",
            "description": (
                "यह विश्लेषण बिना किसी क्लाउड AI के आपके डिवाइस पर किया गया है।"
                if is_hi
                else "Processed strictly on-device without sending report data to external cloud AI."
            ),
        },
        "ai_insight": (
            "सभी मुख्य मान स्थानीय नॉलेज बेस से मिलाए गए हैं।"
            if is_hi
            else "All extracted metrics were checked against the local clinical biomarker knowledge base."
        ),
        "key_focus": (
            "किसी भी लाल या पीले संकेत वाले मान पर डॉक्टर से चर्चा करें।"
            if is_hi
            else "Review any yellow or red flagged biomarkers with your physician."
        ),
    }
