"""Deterministic clinical lab report parser for headers, tables, and reference ranges."""

import re
from typing import Any

_UNIT_TOKENS = (
    r"mg/dL|g/dL|mIU/L|uIU/mL|ng/mL|pg/mL|U/L|units/L|IU/L|mmol/L|µmol/L|umol/L|"
    r"mEq/L|mL/min/1\.73m[²2]?|mL/min|lakhs?/cumm|lakhs?/mcL|lakhs?|"
    r"million\s*cells/mcL|mill/cumm|cells/mcL|cells/µL|cells/uL|/cumm|/mcL|/uL|"
    r"mm/hr|fL|pg|%"
)
_UNIT_RE = re.compile(rf"({_UNIT_TOKENS})", re.IGNORECASE)
_VALUE_CELL_RE = re.compile(
    rf"^\s*(?:([<>]=?)\s*)?(\d+(?:,\d{{3}})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*({_UNIT_TOKENS})?(?:\s+.*)?$",
    re.IGNORECASE,
)
_RANGE_ONLY_CELL_RE = re.compile(
    r"^\s*(?:normal|ref(?:erence)?|biological\s*ref[^:]*|target)?\s*[:\-]?\s*"
    r"(?:\d+(?:,\d{3})*(?:\.\d+)?\s*[-–to]+\s*\d+(?:,\d{3})*(?:\.\d+)?|[<>]=?\s*\d+(?:,\d{3})*(?:\.\d+)?)",
    re.IGNORECASE,
)
_HEADER_SKIP_RE = re.compile(
    r"^(?:test\s*name|parameter|investigation|analyte|result|value|unit|units|"
    r"biological\s*ref|reference\s*(?:range|interval)|normal\s*range|"
    r"patient(?:\s*name)?\s*:|age(?:/sex)?\s*:|sex\s*:|gender\s*:|date\s*:|"
    r"report\s*(?:no|id|date)|lab\s*(?:no|id)|uhid\s*:|clinical\s*history|findings|impression)\b",
    re.IGNORECASE,
)


def find_kb_entry(label: str, kb_entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find best-matching biomarkers.json entry while preventing alias collisions."""
    lowered = (label or "").strip().lower()
    if not lowered or not kb_entries:
        return None

    # Normalize spacing around punctuation for matching
    norm = re.sub(r"\s+", " ", lowered)

    def _is_disqualified(marker_name: str) -> bool:
        m_low = marker_name.lower()
        if m_low == "total cholesterol":
            if any(k in norm for k in ("ldl", "hdl", "vldl", "non-hdl", "ratio")):
                return True
        elif m_low in ("ldl cholesterol", "hdl cholesterol"):
            if "vldl" in norm or "ratio" in norm:
                return True
        elif m_low == "hemoglobin":
            if any(k in norm for k in ("hba1c", "a1c", "glycated", "glycosylated", "mch", "mchc", "corpuscular")):
                return True
        elif m_low == "bun":
            if "urea" in norm and "nitrogen" not in norm and "bun" not in norm:
                return True
        return False

    best_entry = None
    best_len = 0

    for entry in kb_entries:
        marker = str(entry.get("marker") or "").strip()
        m_low = marker.lower()
        if _is_disqualified(marker):
            continue
        if m_low == norm:
            return entry
        if m_low and re.search(rf"(?<![a-z0-9]){re.escape(m_low)}(?![a-z0-9])", norm):
            if len(m_low) > best_len:
                best_entry = entry
                best_len = len(m_low)
        for alias in entry.get("aliases", []) or []:
            a = str(alias or "").strip().lower()
            if a == norm:
                return entry
            if len(a) >= 2 and re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", norm):
                if len(a) > best_len:
                    best_entry = entry
                    best_len = len(a)

    return best_entry


def _canonicalize_unit(unit: str) -> str:
    u = (unit or "").strip().lower().replace(" ", "")
    if not u:
        return ""
    u = u.replace("µ", "u").replace("mc", "u")
    if u in ("/cumm", "/ul", "cells/ul", "cells/cumm"):
        return "/ul"
    if u in ("lakhs/cumm", "lakhs/ul", "lakh/cumm", "lakh/ul", "lakhs", "lakh"):
        return "lakhs/ul"
    if u in ("units/l", "u/l", "iu/l"):
        return "u/l"
    if u in ("uiu/ml", "miu/l"):
        return "miu/l"
    return u


def _extract_unit_token(text: str) -> str:
    m = _UNIT_RE.search(text or "")
    return m.group(1) if m else ""


def units_compatible(unit_a: str, unit_b: str) -> bool:
    """Check whether two clinical units (or range strings) represent compatible scales."""
    ua = _extract_unit_token(unit_a) or (unit_a if "/" not in (unit_a or "") and "-" not in (unit_a or "") else "")
    ub = _extract_unit_token(unit_b) or (unit_b if "/" not in (unit_b or "") and "-" not in (unit_b or "") else "")
    ca = _canonicalize_unit(ua)
    cb = _canonicalize_unit(ub)
    if not ca or not cb:
        return True
    if ca == cb:
        return True
    if {ca, cb} == {"lakhs/ul", "/ul"}:
        return True
    if {ca, cb} == {"meq/l", "mmol/l"}:
        return True
    return False


def extract_numeric_reading(raw_value: str) -> tuple[float | None, str, str]:
    """
    Parse the measured numeric reading, unit, and clean display badge from a result string.
    Ignores trailing parenthetical reference ranges like '7.2% (4.0-5.6%)'.
    """
    raw = str(raw_value or "").strip()
    if not raw:
        return None, "", ""
    # Strip trailing parenthetical reference range if present
    cleaned = re.sub(r"\s*\((?:normal|ref|reference|target|[^)]*[-–<>])[^)]*\)\s*$", "", raw, flags=re.IGNORECASE).strip()
    # Ignore leading comparator for numeric magnitude while keeping clean badge
    m = _VALUE_CELL_RE.match(cleaned)
    if not m:
        # Fallback: find first numeric token + optional unit
        num_m = re.search(r"([<>]=?\s*)?(\d+(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*(" + _UNIT_TOKENS + r")?", cleaned, re.IGNORECASE)
        if not num_m:
            return None, "", raw
        comp = (num_m.group(1) or "").strip()
        num_txt = num_m.group(2)
        unit_txt = (num_m.group(3) or "").strip()
    else:
        comp = (m.group(1) or "").strip()
        num_txt = m.group(2)
        unit_txt = (m.group(3) or "").strip()

    try:
        val = float(num_txt.replace(",", ""))
    except ValueError:
        return None, "", raw

    prefix = f"{comp} " if comp else ""
    badge = f"{prefix}{num_txt} {unit_txt}".strip()
    return val, unit_txt, badge


def scale_value_for_range(val: float, value_unit: str, range_expr: str) -> float:
    """Scale Indian/SI count units (e.g. lakhs/cumm) to match a target reference range when needed."""
    u_low = (value_unit or "").lower()
    r_low = (range_expr or "").lower()
    if "lakh" in u_low and "lakh" not in r_low:
        # Reference range in /mcL or /cumm (e.g. 150,000 - 450,000)
        if any(k in r_low for k in ("/mcl", "/cumm", "/ul", "100,000", "150,000", "450,000")):
            return val * 100000.0
        # If reference upper bound is >= 10000, scale lakhs -> absolute count
        nums = [float(x.replace(",", "")) for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", r_low)]
        if nums and max(nums) >= 10000:
            return val * 100000.0
    if ("million" in u_low or "mill/" in u_low) and "million" not in r_low and "mill" not in r_low:
        nums = [float(x.replace(",", "")) for x in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", r_low)]
        if nums and max(nums) >= 100000:
            return val * 1000000.0
    return val


def parse_patient_info(raw_text: str) -> dict[str, str]:
    """Deterministically parse patient demographics and lab metadata from extracted report text."""
    text = raw_text or ""
    has_redacted_name = "[PATIENT]" in text
    has_redacted_id = "[ID]" in text

    name = "[REDACTED]" if has_redacted_name else "Valued Patient"
    age = "N/A"
    gender = "N/A"
    date = "Today"
    report_no = "[REDACTED]" if has_redacted_id else "NEW"
    centre = "Diagnostic Center"

    if not has_redacted_name:
        m_name = re.search(
            r"(?im)(?:^|\|)\s*(?:patient\s*name|patient|name)\s*[:\-]\s*([^|\n]+)",
            text,
        )
        if m_name:
            cand_name = m_name.group(1).strip()
            if cand_name and "[PATIENT]" not in cand_name:
                # Fix OCR missing space after Mr./Mrs./Ms.
                cand_name = re.sub(r"\b(Mr|Mrs|Ms|Dr)\.([A-Za-z])", r"\1. \2", cand_name)
                name = cand_name

    # Age & Gender (supports Age/Sex: 64 Yrs / Male, 52 Yrs / Female, or separate fields)
    m_age_sex = re.search(
        r"(?im)(?:age\s*/\s*sex|age\s*/\s*gender|age|yrs)\s*[:\-]?\s*(\d{1,3}\s*(?:yrs?|years?|y))\s*/\s*(male|female|other|m|f)\b",
        text,
    )
    if not m_age_sex:
        m_age_sex = re.search(
            r"(?im)\b(\d{1,3}\s*(?:yrs?|years?|y))\s*/\s*(male|female|other|m|f)\b",
            text,
        )
    if m_age_sex:
        age = re.sub(r"\s+", " ", m_age_sex.group(1).strip())
        g_raw = m_age_sex.group(2).strip().lower()
        gender = "Male" if g_raw in ("m", "male") else ("Female" if g_raw in ("f", "female") else g_raw.title())
    else:
        m_age = re.search(r"(?im)\bage\s*[:\-]\s*(\d{1,3}\s*(?:yrs?|years?|y)?)", text)
        if m_age:
            age = re.sub(r"\s+", " ", m_age.group(1).strip())
        m_gen = re.search(r"(?im)\b(?:gender|sex)\s*[:\-]\s*(male|female|other|m|f)\b", text)
        if m_gen:
            g_raw = m_gen.group(1).strip().lower()
            gender = "Male" if g_raw in ("m", "male") else ("Female" if g_raw in ("f", "female") else g_raw.title())

    m_date = re.search(
        r"(?im)(?:^|\|)\s*(?:report\s*date|collected\s*on|date)\s*[:\-]\s*([^|\n]+)",
        text,
    )
    if m_date:
        d_raw = m_date.group(1).strip()
        d_raw = re.sub(r"\b(\d{1,2})([A-Za-z]{3,9})(\d{4})\b", r"\1 \2 \3", d_raw)
        if d_raw and "[DOB]" not in d_raw:
            date = d_raw

    if not has_redacted_id:
        m_id = re.search(
            r"(?im)(?:^|\|)\s*(?:report\s*(?:no|id|#)|lab\s*(?:no|id)|uhid|mrn|id)\s*[:\-#]?\s*([A-Za-z0-9/_-]{2,})",
            text,
        )
        if m_id:
            report_no = m_id.group(1).strip()

    # Diagnostic centre from first non-page header line
    for raw_ln in text.splitlines()[:8]:
        ln = raw_ln.strip()
        if not ln or ln.startswith("[Page "):
            continue
        if re.search(r"(labs?|diagnostics?|clinic|hospital|centre|center|pathology|radiology|medical|healthcare)", ln, re.IGNORECASE):
            if not re.match(r"^(patient|name|age|date|id)\b", ln, re.IGNORECASE):
                centre = ln.split("|")[0].strip()[:80]
                break

    return {
        "name": name,
        "age": age,
        "gender": gender,
        "centre": centre,
        "date": date,
        "report_no": report_no,
    }


def _clean_ref_range(seg: str) -> str:
    cleaned = re.sub(
        r"^(?:normal|ref(?:erence)?\s*(?:range|interval)?|biological\s*ref(?:erence)?\s*interval|target)\s*[:\-]?\s*",
        "",
        (seg or "").strip(),
        flags=re.IGNORECASE,
    ).strip()
    return cleaned


def _looks_like_range_only(seg: str) -> bool:
    s = (seg or "").strip()
    if not s:
        return False
    if re.match(r"^(?:normal|ref(?:erence)?|biological\s*ref|target)\s*[:\-]", s, re.IGNORECASE):
        return True
    # E.g. "4.0 - 5.6 %" or "70 - 99 mg/dL" or "150,000 - 450,000 /mcL"
    if re.search(r"\d+(?:,\d{3})*(?:\.\d+)?\s*[-–to]+\s*\d+(?:,\d{3})*(?:\.\d+)?", s):
        return True
    return False


def _strip_parenthetical_qualifiers(text: str) -> str:
    """Remove parenthetical chemical qualifiers like (25-OH) so numbers inside names aren't read as results."""
    return re.sub(r"\([^)]*\)", " ", text or "")


def _clean_display_label(raw_label: str, kb_entry: dict[str, Any] | None) -> str:
    if kb_entry and kb_entry.get("marker"):
        return str(kb_entry["marker"])
    cleaned = re.sub(r"\s+", " ", (raw_label or "").strip(" :-|"))
    return cleaned or "Health Marker"


def parse_lab_rows(raw_text: str, kb_entries: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """
    Deterministically extract structured lab rows from [Page N]-annotated report text.
    Supports pipe-delimited tables, space-aligned lines, and split label/value adjacent lines.
    """
    kb = kb_entries or []
    rows: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    # Build normalized list of (page_num, line_text)
    page_lines: list[tuple[int, str]] = []
    current_page = 1
    for raw_ln in (raw_text or "").splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        pm = re.match(r"^\[Page\s+(\d+)\]$", ln, re.IGNORECASE)
        if pm:
            current_page = int(pm.group(1))
            continue
        page_lines.append((current_page, ln))

    idx = 0
    while idx < len(page_lines):
        page_num, line = page_lines[idx]
        idx += 1

        if _HEADER_SKIP_RE.match(line):
            continue
        # Skip metadata lines containing Patient/Age/Date headers
        if re.search(r"(?i)\b(patient\s*:|age/sex\s*:|report\s*no\s*:|uhid\s*:|clinical\s*history\s*:)", line):
            continue

        snippet = (line[:137] + "...") if len(line) > 140 else line

        # Case 1: Pipe-delimited table row (e.g. "HbA1c (Glycated Hemoglobin) | 7.4 % | 4.0 - 5.6 %")
        if "|" in line:
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if len(cells) >= 2:
                label_cell = cells[0]
                # Skip rows where cell 0 has no alphabetic chars or looks like pure date/footer
                if not re.search(r"[A-Za-z]{2,}", label_cell):
                    continue
                if re.match(r"^(page\s+\d+|note|remark|comment|method|interpretation)\b", label_cell, re.IGNORECASE):
                    continue

                # Find the measured value cell (typically cell 1, or cell 2 if cell 1 is method name)
                val_cell = None
                val_cell_idx = -1
                for c_i, seg in enumerate(cells[1:], start=1):
                    if _looks_like_range_only(seg):
                        continue
                    # Must contain a digit and match a measurement pattern (not a date)
                    if re.search(r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+\d{2,4}\b", seg, re.IGNORECASE):
                        continue
                    v_num, v_unit, v_badge = extract_numeric_reading(seg)
                    if v_num is not None and (_UNIT_RE.search(seg) or re.match(r"^\s*(?:[<>]=?\s*)?\d", seg)):
                        # Support 4-column tables: Test | Result | Unit | Ref Range
                        if not v_unit and (c_i + 1) < len(cells):
                            next_seg = cells[c_i + 1].strip()
                            if re.fullmatch(_UNIT_TOKENS, next_seg, re.IGNORECASE):
                                v_unit = next_seg
                                v_badge = f"{v_badge} {v_unit}".strip()
                        val_cell = (v_num, v_unit, v_badge)
                        val_cell_idx = c_i
                        break

                if val_cell is not None:
                    ref_parts = [
                        _clean_ref_range(seg)
                        for c_i, seg in enumerate(cells[1:], start=1)
                        if c_i != val_cell_idx and (_looks_like_range_only(seg) or re.search(r"\d", seg))
                    ]
                    report_ref = ref_parts[0] if ref_parts else None
                    kb_entry = find_kb_entry(label_cell, kb)
                    clean_label = _clean_display_label(label_cell, kb_entry)
                    dedup_key = clean_label.lower()
                    if dedup_key not in seen_keys:
                        seen_keys.add(dedup_key)
                        rows.append(
                            {
                                "raw_label": label_cell,
                                "label": clean_label,
                                "value_num": val_cell[0],
                                "unit": val_cell[1],
                                "value_badge": val_cell[2],
                                "report_ref_range": report_ref,
                                "source_page": page_num,
                                "source_snippet": snippet,
                                "kb_entry": kb_entry,
                            }
                        )
                    continue

        # Case 2: Space-separated line matching KB biomarker (e.g., "HbA1c 7.9 %", "Vitamin D (25-OH) 24 ng/mL")
        lowered = line.lower()
        matched_entry = None
        matched_end = 0
        best_len = 0
        for entry in kb:
            candidates = [entry.get("marker", ""), *(entry.get("aliases") or [])]
            for cand in candidates:
                c = str(cand or "").strip().lower()
                if len(c) < 2:
                    continue
                m_cand = re.search(rf"(?<![a-z0-9]){re.escape(c)}(?![a-z0-9])", lowered)
                if m_cand and len(c) > best_len:
                    # Guard against alias collisions via find_kb_entry check on prefix
                    prefix_text = line[: m_cand.end() + 20]
                    if find_kb_entry(prefix_text, [entry]) is not None:
                        matched_entry = entry
                        matched_end = m_cand.end()
                        best_len = len(c)

        if matched_entry:
            clean_label = str(matched_entry.get("marker") or "").strip()
            dedup_key = clean_label.lower()
            if dedup_key not in seen_keys:
                trailing = _strip_parenthetical_qualifiers(line[matched_end:]).replace(",", "")
                m_val = re.search(
                    rf"(?<![a-zA-Z0-9])([<>]=?\s*)?(\d+(?:\.\d+)?)\s*({_UNIT_TOKENS})?",
                    trailing,
                    re.IGNORECASE,
                )
                # Case 3: Label alone on this line, value+unit on immediate next line
                combined_snippet = snippet
                if not m_val and idx < len(page_lines) and page_lines[idx][0] == page_num:
                    next_line = page_lines[idx][1]
                    if re.match(r"^\s*(?:[<>]=?\s*)?\d", next_line):
                        m_val = re.search(
                            rf"^\s*(?:([<>]=?)\s*)?(\d+(?:,\d{{3}})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*({_UNIT_TOKENS})?",
                            next_line,
                            re.IGNORECASE,
                        )
                        if m_val:
                            combined_snippet = f"{line} | {next_line}"[:140]
                            idx += 1

                if m_val:
                    comp = (m_val.group(1) or "").strip()
                    num_raw = m_val.group(2).replace(",", "")
                    unit_str = (m_val.group(3) or "").strip()
                    prefix = f"{comp} " if comp else ""
                    val_badge = f"{prefix}{m_val.group(2)} {unit_str}".strip()
                    seen_keys.add(dedup_key)
                    rows.append(
                        {
                            "raw_label": clean_label,
                            "label": clean_label,
                            "value_num": float(num_raw),
                            "unit": unit_str,
                            "value_badge": val_badge,
                            "report_ref_range": None,
                            "source_page": page_num,
                            "source_snippet": combined_snippet,
                            "kb_entry": matched_entry,
                        }
                    )

    return rows
