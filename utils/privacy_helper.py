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


from utils.report_parser import parse_lab_rows, parse_patient_info


def build_deterministic_local_summary(
    raw_text: str,
    kb_entries: list[dict[str, Any]],
    language: str = "en",
) -> dict[str, Any]:
    """
    Offline deterministic report parser grounded in knowledge_base/biomarkers.json
    and report-printed reference ranges. Used in Local-Only Mode or when LLMs are unavailable.
    """
    from utils.ai_helper import _evaluate_biomarker_signal, build_critical_triage

    is_hi = language == "hi"
    p_info = parse_patient_info(raw_text)
    if "[PATIENT]" in (raw_text or ""):
        p_info["name"] = "[REDACTED]"
    if p_info.get("centre") == "Diagnostic Center":
        p_info["centre"] = "Local-Only Analysis"
    if p_info.get("report_no") == "NEW":
        p_info["report_no"] = "LOCAL"

    parsed_rows = parse_lab_rows(raw_text, kb_entries)
    metrics: list[dict[str, Any]] = []
    gender = str(p_info.get("gender") or "")

    for row in parsed_rows:
        kb_entry = row.get("kb_entry")
        label = row["label"]
        value_badge = row["value_badge"]
        report_ref = row.get("report_ref_range")

        if kb_entry:
            plain_desc = (
                f"स्थानीय जांच में {label} का मान {value_badge} पाया गया।"
                if is_hi
                else str(kb_entry.get("plain_english") or f"Your report shows {label} at {value_badge}.")
            )
        else:
            ref_hint = f" (सामान्य सीमा: {report_ref})" if (is_hi and report_ref) else (f" (Reference range: {report_ref})" if report_ref else "")
            plain_desc = (
                f"रिपोर्ट में {label} का मान {value_badge} दर्ज है{ref_hint}।"
                if is_hi
                else f"Your report lists {label} at {value_badge}{ref_hint}."
            )

        base_metric = {
            "label": label,
            "status": "green",
            "value_badge": value_badge,
            "description": plain_desc,
            "verified": True,
            "source_page": row.get("source_page"),
            "source_snippet": row.get("source_snippet"),
            "report_ref_range": report_ref,
        }
        evaluated = _evaluate_biomarker_signal(base_metric, gender=gender, language=language)
        metrics.append(evaluated)

    flagged = [m for m in metrics if str(m.get("status", "")).lower() in ("red", "yellow")]
    triage = build_critical_triage(metrics, {"report_type": "lab"}, language=language)

    if metrics:
        if flagged:
            top_names = ", ".join(f"{m['label']} ({m['value_badge']})" for m in flagged[:3])
            narrative = (
                f"आपकी रिपोर्ट स्थानीय मोड में जांची गई है और {len(metrics)} मान निकाले गए हैं। इनमें से {len(flagged)} पर ध्यान देने की जरूरत है: {top_names}।"
                if is_hi
                else f"Your report was analyzed offline, extracting {len(metrics)} verified biomarker readings. {len(flagged)} reading(s) need attention: {top_names}."
            )
        else:
            narrative = (
                f"आपकी रिपोर्ट स्थानीय मोड में जांची गई है और सभी {len(metrics)} निकाले गए मान सामान्य सीमा के भीतर हैं।"
                if is_hi
                else f"Your report was analyzed offline, extracting {len(metrics)} verified biomarker readings—all within expected ranges."
            )
    else:
        imp_match = re.search(r"(?im)^impression\s*[:\-]\s*(.+)$", raw_text or "")
        if imp_match:
            imp_text = imp_match.group(1).strip()
            narrative = (
                f"रिपोर्ट का मुख्य निष्कर्ष: {imp_text}"
                if is_hi
                else f"Report Impression: {imp_text}"
            )
            if re.search(r"\b(opacity|haziness|effusion|lesion|nodule|fracture|consolidation|infective|abnormal)\b", imp_text, re.IGNORECASE):
                triage = {
                    "level": "priority",
                    "headline": "डॉक्टर के साथ समीक्षा की सलाह" if is_hi else "Routine Physician Review Recommended",
                    "guidance": (
                        "रिपोर्ट के निष्कर्ष के लिए कृपया अपने डॉक्टर से परामर्श करें।"
                        if is_hi
                        else "Please share this radiology impression with your physician for clinical correlation."
                    ),
                    "triggered_markers": [],
                }
        else:
            narrative = (
                "रिपोर्ट को स्थानीय मोड में पढ़ा गया। नीचे मूल पृष्ठ और संदर्भ जांचें या डॉक्टर से परामर्श करें।"
                if is_hi
                else "Your report was processed in Local-Only Mode. Open the Source Evidence drawer to review the extracted pages with your doctor."
            )

    return {
        "patient_info": p_info,
        "narrative_summary": narrative,
        "clinical_metrics": metrics,
        "urgent_action": {
            "title": triage.get("headline") or ("स्थानीय समीक्षा पूर्ण" if is_hi else "Local-Only Review Complete"),
            "description": triage.get("guidance")
            or (
                "यह विश्लेषण बिना किसी क्लाउड AI के आपके डिवाइस पर किया गया है।"
                if is_hi
                else "Processed strictly on-device without sending report data to external cloud AI."
            ),
        },
        "ai_insight": (
            f"{len(flagged)} मान सामान्य सीमा से बाहर हैं।"
            if (is_hi and flagged)
            else (
                f"{len(flagged)} biomarker(s) fall outside normal limits and should be reviewed with your doctor."
                if flagged
                else (
                    "सभी मुख्य मान स्थानीय नॉलेज बेस से मिलाए गए हैं।"
                    if is_hi
                    else "All extracted metrics were verified against report and clinical reference ranges."
                )
            )
        ),
        "key_focus": (
            "किसी भी लाल या पीले संकेत वाले मान पर डॉक्टर से चर्चा करें।"
            if is_hi
            else "Review any yellow or red flagged biomarkers with your physician."
        ),
    }
