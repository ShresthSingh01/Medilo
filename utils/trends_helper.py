"""Longitudinal biomarker trend aggregation and report-to-report comparison."""

from datetime import datetime
import re
from typing import Any

from utils.ai_helper import _find_kb_entry, _normalize_status


def extract_numeric_reading(value_badge: str) -> tuple[float | None, str]:
    """Parse the primary numeric reading and unit string from a value_badge."""
    raw = str(value_badge or "").strip()
    if not raw:
        return None, ""
    # Strip trailing parenthetical normal range if present
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", raw).strip()
    nums = re.findall(r"\d+(?:\.\d+)?", cleaned.replace(",", ""))
    if not nums:
        return None, ""
    val = float(nums[0])
    if re.search(r"\blakhs?\b", cleaned, re.IGNORECASE):
        val *= 100000.0
    unit = re.sub(r"^\s*\d[\d,.]*\s*", "", cleaned).strip()
    return val, unit


def _parse_report_sort_key(summary: dict[str, Any], created_at: str | None) -> tuple[str, str]:
    """Return an ISO-sortable date key preferring report patient_info.date when valid."""
    p_date = str((summary.get("patient_info") or {}).get("date") or "").strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        if p_date:
            try:
                dt = datetime.strptime(p_date, fmt)
                return dt.strftime("%Y-%m-%d"), str(created_at or "")
            except ValueError:
                pass
    return str(created_at or ""), str(created_at or "")


def _parse_normal_bounds(normal_range: str | None) -> tuple[float | None, float | None]:
    """Extract numeric (min, max) bounds from a reference range string when available."""
    if not normal_range:
        return None, None
    cleaned = str(normal_range).replace(",", "")
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)", cleaned)
    if range_match:
        lo, hi = float(range_match.group(1)), float(range_match.group(2))
        if lo <= hi:
            return lo, hi
    lt_match = re.search(r"<\s*=?\s*(\d+(?:\.\d+)?)", cleaned)
    if lt_match:
        return None, float(lt_match.group(1))
    gt_match = re.search(r">\s*=?\s*(\d+(?:\.\d+)?)", cleaned)
    if gt_match:
        return float(gt_match.group(1)), None
    return None, None


def build_user_trends(sessions_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate canonical biomarker trajectories chronologically across a user's lab reports."""
    sorted_rows = sorted(
        sessions_rows,
        key=lambda row: _parse_report_sort_key(row.get("summary_data") or {}, row.get("created_at")),
    )

    series_map: dict[str, dict[str, Any]] = {}
    lab_report_count = 0

    for row in sorted_rows:
        summary = row.get("summary_data") or {}
        if summary.get("report_type") == "imaging":
            continue
        metrics = summary.get("clinical_metrics") or []
        if not metrics:
            continue
        lab_report_count += 1

        report_id = row.get("report_id")
        p_info = summary.get("patient_info") or {}
        display_date = str(p_info.get("date") or "").strip()
        if not display_date or display_date.lower() == "today":
            display_date = str(row.get("created_at") or "")[:10] or "Recent"

        for m in metrics:
            raw_label = str(m.get("label") or "").strip()
            if not raw_label:
                continue
            entry = _find_kb_entry(raw_label)
            canonical = entry["marker"] if entry else raw_label
            val, unit = extract_numeric_reading(str(m.get("value_badge") or ""))
            if val is None:
                continue

            status = _normalize_status(str(m.get("status") or "green"))
            norm_range = m.get("reference_range") or (entry.get("normal_range") if entry else None)
            lo_bound, hi_bound = _parse_normal_bounds(norm_range)

            bucket = series_map.setdefault(
                canonical,
                {
                    "marker": canonical,
                    "category": (entry.get("category") if entry else "general"),
                    "unit": unit,
                    "normalRange": norm_range,
                    "normalMin": lo_bound,
                    "normalMax": hi_bound,
                    "points": [],
                },
            )
            if not bucket["unit"] and unit:
                bucket["unit"] = unit
            if not bucket["normalRange"] and norm_range:
                bucket["normalRange"] = norm_range
                bucket["normalMin"], bucket["normalMax"] = lo_bound, hi_bound

            bucket["points"].append(
                {
                    "reportId": report_id,
                    "filename": row.get("filename") or "Lab Report",
                    "date": display_date,
                    "createdAt": row.get("created_at"),
                    "value": round(val, 2),
                    "valueBadge": m.get("value_badge") or f"{val:g} {unit}".strip(),
                    "status": status,
                }
            )

    series_list = []
    for bucket in series_map.values():
        pts = bucket["points"]
        latest = pts[-1]
        prev = pts[-2] if len(pts) >= 2 else None
        delta = round(latest["value"] - prev["value"], 2) if prev else None
        direction = (
            "up" if delta is not None and delta > 0
            else ("down" if delta is not None and delta < 0 else "stable")
        )
        series_list.append(
            {
                **bucket,
                "latestValue": latest["value"],
                "latestBadge": latest["valueBadge"],
                "latestStatus": latest["status"],
                "latestDelta": delta,
                "trendDirection": direction,
            }
        )

    # Sort multi-point series first, then flagged markers
    series_list.sort(
        key=lambda s: (
            -(len(s["points"])),
            0 if s["latestStatus"] == "red" else (1 if s["latestStatus"] == "yellow" else 2),
            s["marker"],
        )
    )
    return {
        "reportCount": lab_report_count,
        "series": series_list,
    }


_STATUS_SEVERITY = {"green": 0, "yellow": 1, "red": 2}


def compare_reports(
    current_ctx: dict[str, Any],
    previous_ctx: dict[str, Any],
    language: str = "en",
) -> dict[str, Any]:
    """Compare two report contexts by canonical biomarker and produce a calm summary."""
    is_hi = language == "hi"
    cur_summary = current_ctx.get("summary_data") or {}
    prev_summary = previous_ctx.get("summary_data") or {}

    def _index_metrics(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for m in summary.get("clinical_metrics") or []:
            label = str(m.get("label") or "").strip()
            if not label:
                continue
            entry = _find_kb_entry(label)
            canonical = entry["marker"] if entry else label
            if canonical not in out:
                out[canonical] = m
        return out

    cur_map = _index_metrics(cur_summary)
    prev_map = _index_metrics(prev_summary)
    all_keys = list(dict.fromkeys([*cur_map.keys(), *prev_map.keys()]))

    items = []
    improved_names = []
    worsened_names = []

    for key in all_keys:
        c = cur_map.get(key)
        p = prev_map.get(key)
        if c and not p:
            items.append(
                {
                    "marker": key,
                    "changeType": "new",
                    "currentValue": c.get("value_badge"),
                    "previousValue": None,
                    "currentStatus": _normalize_status(c.get("status", "green")),
                    "previousStatus": None,
                    "delta": None,
                    "unit": "",
                }
            )
            continue
        if p and not c:
            items.append(
                {
                    "marker": key,
                    "changeType": "missing",
                    "currentValue": None,
                    "previousValue": p.get("value_badge"),
                    "currentStatus": None,
                    "previousStatus": _normalize_status(p.get("status", "green")),
                    "delta": None,
                    "unit": "",
                }
            )
            continue

        assert c is not None and p is not None
        c_val, c_unit = extract_numeric_reading(str(c.get("value_badge") or ""))
        p_val, p_unit = extract_numeric_reading(str(p.get("value_badge") or ""))
        c_status = _normalize_status(c.get("status", "green"))
        p_status = _normalize_status(p.get("status", "green"))
        delta = round(c_val - p_val, 2) if (c_val is not None and p_val is not None) else None

        c_sev = _STATUS_SEVERITY.get(c_status, 0)
        p_sev = _STATUS_SEVERITY.get(p_status, 0)
        if c_sev < p_sev:
            change_type = "improved"
            improved_names.append(key)
        elif c_sev > p_sev:
            change_type = "worsened"
            worsened_names.append(key)
        elif delta is not None and abs(delta) > 0 and c_status == "green":
            change_type = "unchanged"
        else:
            change_type = "unchanged"

        items.append(
            {
                "marker": key,
                "changeType": change_type,
                "currentValue": c.get("value_badge"),
                "previousValue": p.get("value_badge"),
                "currentStatus": c_status,
                "previousStatus": p_status,
                "delta": delta,
                "unit": c_unit or p_unit,
            }
        )

    if is_hi:
        parts = []
        if improved_names:
            parts.append(f"सुधार हुआ: {', '.join(improved_names[:3])}।")
        if worsened_names:
            parts.append(f"अधिक ध्यान देने की ज़रूरत: {', '.join(worsened_names[:3])}।")
        if not parts:
            parts.append("पिछली रिपोर्ट की तुलना में मुख्य मापदंडों की स्थिति स्थिर है।")
        summary_text = " ".join(parts)
    else:
        parts = []
        if improved_names:
            parts.append(f"Improved since your prior report: {', '.join(improved_names[:3])}.")
        if worsened_names:
            parts.append(f"Needs closer attention now: {', '.join(worsened_names[:3])}.")
        if not parts:
            parts.append("Overall biomarker status categories remained steady compared with your prior report.")
        summary_text = " ".join(parts)

    return {
        "currentReportId": current_ctx.get("report_id"),
        "previousReportId": previous_ctx.get("report_id"),
        "currentDate": (cur_summary.get("patient_info") or {}).get("date") or "Current",
        "previousDate": (prev_summary.get("patient_info") or {}).get("date") or "Previous",
        "summary": summary_text,
        "improvedCount": len(improved_names),
        "worsenedCount": len(worsened_names),
        "items": items,
    }
