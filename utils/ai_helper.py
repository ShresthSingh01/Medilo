import logging
import os
import re
import threading
import time
import json
import traceback
import hashlib
import httpx
from openai import OpenAI
from functools import wraps

# PageIndex RAG Import
from config import Config
from utils.pageindex_store import chat_with_report, lookup_kb
from utils.rag_retriever import retrieve_relevant_chunks_with_sources
from utils.rate_limiter import acquire_api_slot, get_rate_limit_status, reset_rate_limits
from utils.report_parser import (
    extract_numeric_reading,
    find_kb_entry,
    parse_lab_rows,
    parse_patient_info,
    scale_value_for_range,
    units_compatible,
)

logger = logging.getLogger("Medilo.AI")

# Configure OpenRouter Client (skip unset or placeholder keys)
_openrouter_key = (Config.OPENROUTER_API_KEY or "").strip()
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=_openrouter_key,
) if _openrouter_key and not _openrouter_key.startswith("your_") else None

# ============ API USAGE TRACKING ============
API_USAGE = {
    "openrouter_calls": 0,
    "gemini_calls": 0,
    "local_qwen_calls": 0,
    "pageindex_calls": 0,
    "murf_calls": 0,
    "cache_hits": 0,
    "requests_today": 0
}

# ============ CIRCUIT BREAKER FOR MODELS ============
CIRCUIT_BREAKER = {
    "google/gemini-2.0-flash-lite:free": {"failures": 0, "last_failure": 0, "skip_until": 0},
    "google/gemini-2.0-flash:free": {"failures": 0, "last_failure": 0, "skip_until": 0},
    "meta-llama/llama-3.3-70b-instruct:free": {"failures": 0, "last_failure": 0, "skip_until": 0},
    "google/gemma-2-9b-it:free": {"failures": 0, "last_failure": 0, "skip_until": 0},
}
CIRCUIT_BREAKER_THRESHOLD = 3  # Skip model after 3 consecutive failures
CIRCUIT_BREAKER_COOLDOWN = 300  # 5 minutes cooldown

def is_model_available(model_name: str) -> bool:
    """Check if model is not in circuit breaker state."""
    if model_name not in CIRCUIT_BREAKER:
        return True
    cb = CIRCUIT_BREAKER[model_name]
    if cb["failures"] >= CIRCUIT_BREAKER_THRESHOLD:
        if time.time() - cb["last_failure"] < CIRCUIT_BREAKER_COOLDOWN:
            return False
        # Reset after cooldown
        cb["failures"] = 0
    return True

def record_model_failure(model_name: str):
    """Record a model failure for circuit breaker."""
    if model_name in CIRCUIT_BREAKER:
        CIRCUIT_BREAKER[model_name]["failures"] += 1
        CIRCUIT_BREAKER[model_name]["last_failure"] = time.time()
        logger.warning(f"Circuit breaker - {model_name} failures: {CIRCUIT_BREAKER[model_name]['failures']}")

def record_model_success(model_name: str):
    """Record a model success, resetting failure count."""
    if model_name in CIRCUIT_BREAKER:
        CIRCUIT_BREAKER[model_name]["failures"] = 0

# Load Knowledge Base for local reference (Normalizer/Labeler)
try:
    with open(Config.KB_PATH, 'r', encoding='utf-8') as f:
        BIOMARKERS_KB = json.load(f)
except Exception as e:
    logger.error(f"Error loading biomarkers for AI helper: {e}")
    BIOMARKERS_KB = []

SYSTEM_PROMPT = """You are Medilo, a compassionate medical report technician for seniors. 
Goal: Analyze the medical report and output a structured JSON object that is extremely easy for a 70-year-old to understand.
Tone: Warm, respectful, clear, and reassuring. Address the patient directly.
CRITICAL ACCURACY RULES:
- Extract EVERY lab test/biomarker present in the report (do not omit any test).
- Copy each measured value and unit verbatim from the RESULT column (never copy the reference range as the measured value).
- Copy patient_info (name, age, gender, centre, date, report_no) accurately from the report header.

JSON Structure:
{
  "patient_info": {"name": "...", "age": "...", "gender": "...", "centre": "...", "date": "...", "report_no": "..."},
  "narrative_summary": "Friendly 2-3 sentence explanation of overall health in simple language. Explicitly state each key reading and what the healthy/normal range should be.",
  "clinical_metrics": [
    {"label": "...", "status": "red|yellow|green", "value_badge": "Exact Value + Unit", "description": "1-2 simple sentences explaining what this test checks, what your reading is, and how much it should normally be."}
  ],
  "urgent_action": {"title": "...", "description": "..."},
  "ai_insight": "1 concise sentence on the most important finding.",
  "key_focus": "1 concise sentence on the recommended next step."
}"""

# Hybrid (Report + Web) Conversational Doctor Prompt
FOLLOW_UP_SYSTEM_PROMPT = """You are Medilo, a warm, caring family doctor explaining lab results directly to your patient.
RULES:
1. Patient Data: For specific questions about the patient's results, ONLY use the Provided Context. Always state the exact reading AND what the healthy/normal range should be in simple everyday words.
2. Medical Terms: For general medical questions (e.g., 'What is LDL?'), explain like a kind doctor using simple everyday examples instead of jargon.
3. Tone: Warm, calm, conversational, and reassuring — as if speaking aloud to the patient.
4. Conciseness: Keep answers to 2-3 short, natural spoken sentences so voice playback feels clear and unhurried.
5. If information is missing from BOTH the report and your knowledge, kindly advise checking with their physician.
6. Language: Respond in natural conversational English or respectful conversational Hindi matching the requested language."""

MAX_INPUT_CHARS = 24000
LOCAL_MAX_INPUT_CHARS = 3200
REQUEST_TIMEOUT = 10  # seconds - abort request if not responding
FOLLOW_UP_MODELS = Config.OPENROUTER_FOLLOWUP_MODELS
SUMMARY_MODELS = Config.OPENROUTER_SUMMARY_MODELS

def _get_gemini_client():
    if not Config.GEMINI_API_KEY: return None
    try:
        from google import genai
        return genai.Client(api_key=Config.GEMINI_API_KEY)
    except Exception as e:
        logger.error(f"Gemini SDK Client Error: {e}")
        return None

_GEMINI_SKIP_UNTIL = 0.0


def _generate_with_gemini(prompt_text, model_name=None, max_tokens=1000, json_mode=False):
    """Generate content using Google Gemini REST API via httpx with fallback model support."""
    global API_USAGE, _GEMINI_SKIP_UNTIL
    if time.time() < _GEMINI_SKIP_UNTIL:
        return "", "Gemini temporarily bypassed after transport error"

    api_key = (Config.GEMINI_API_KEY or "").strip()
    if not api_key or api_key.startswith("your_"):
        return "", "Missing Credentials"

    allowed, retry_after = acquire_api_slot("gemini")
    if not allowed:
        logger.warning(f"Gemini rate limit reached; retry after {retry_after}s. Falling back.")
        return "", f"Rate limit exceeded (retry after {retry_after}s)"

    candidates = []
    if model_name and model_name != "gemini-2.0-flash":
        candidates.append(model_name)
    for m in (Config.GEMINI_MODEL, Config.GEMINI_FALLBACK_MODEL):
        if m and m not in candidates:
            candidates.append(m)

    gen_cfg = {"maxOutputTokens": max_tokens, "temperature": 0.1 if json_mode else 0.2}
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"

    payload = {
        "contents": [{"parts": [{"text": prompt_text}]}],
        "generationConfig": gen_cfg,
    }

    last_err = "Gemini request failed"
    for candidate_model in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent?key={api_key}"
        try:
            API_USAGE["gemini_calls"] += 1
            resp = httpx.post(url, json=payload, timeout=12.0)
            if resp.status_code == 200:
                data = resp.json()
                parts = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [])
                )
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                if text:
                    return text, None
                last_err = f"Empty response from {candidate_model}"
                continue

            last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
            if resp.status_code in (404, 429, 500, 502, 503, 504):
                logger.warning(f"Gemini {candidate_model} returned {resp.status_code}; trying fallback.")
                continue
            logger.error(f"Gemini Generation Error ({candidate_model}): {last_err}")
            return "", last_err
        except Exception as e:
            last_err = str(e)
            logger.error(f"Gemini Generation Error ({candidate_model}): {e}")
            if "SSL" in last_err or "CERTIFICATE" in last_err.upper():
                _GEMINI_SKIP_UNTIL = time.time() + 120
                return "", last_err

    return "", last_err


_LOCAL_LLM = None
_LOCAL_LLM_LOCK = threading.Lock()


def _get_local_llm():
    """Lazily load local Qwen2.5-3B GGUF model as a thread-safe singleton."""
    global _LOCAL_LLM
    if _LOCAL_LLM is not None:
        return _LOCAL_LLM
    if not os.path.exists(Config.LOCAL_MODEL_PATH):
        logger.warning(f"Local GGUF model not found at {Config.LOCAL_MODEL_PATH}")
        return None
    with _LOCAL_LLM_LOCK:
        if _LOCAL_LLM is not None:
            return _LOCAL_LLM
        try:
            from llama_cpp import Llama
            logger.info(f"Loading local hybrid GGUF model: {Config.LOCAL_MODEL_PATH}")
            _LOCAL_LLM = Llama(
                model_path=Config.LOCAL_MODEL_PATH,
                n_ctx=Config.LOCAL_MODEL_N_CTX,
                n_threads=max(4, os.cpu_count() or 4),
                n_batch=512,
                verbose=False,
            )
            return _LOCAL_LLM
        except Exception as e:
            logger.error(f"Failed to load local GGUF model: {e}")
            return None


def prewarm_local_llm_async():
    """Pre-load the local GGUF model in a background thread at startup."""
    if Config.GEMINI_API_KEY or not os.path.exists(Config.LOCAL_MODEL_PATH):
        return
    t = threading.Thread(target=_get_local_llm, daemon=True)
    t.start()


def _generate_with_local_qwen(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 1000,
    json_mode: bool = False,
):
    """Generate content using the local Qwen2.5-3B-Instruct GGUF model."""
    global API_USAGE
    llm = _get_local_llm()
    if llm is None:
        return "", "Local Qwen model unavailable"
    try:
        API_USAGE["local_qwen_calls"] += 1
        kwargs = {
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        with _LOCAL_LLM_LOCK:
            resp = llm.create_chat_completion(**kwargs)
        text = resp["choices"][0]["message"]["content"].strip()
        return text, None
    except Exception as e:
        logger.error(f"Local Qwen Generation Error: {e}")
        return "", str(e)

def _extract_text_from_response(response):
    try: return response.choices[0].message.content.strip()
    except: return ""

def _clean_json_string(text):
    text = text.strip()
    if text.startswith("```json"):
        text = re.sub(r"```json\s*", "", text)
        text = re.sub(r"\s*```", "", text)
    elif text.startswith("```"):
        text = re.sub(r"```\s*", "", text)
        text = re.sub(r"\s*```", "", text)
    return text.strip()

def _find_kb_entry(label: str) -> dict | None:
    """Find best-matching biomarkers.json entry, preferring exact and longest alias matches."""
    return find_kb_entry(label, BIOMARKERS_KB)


def _canonical_metric_key(label):
    entry = _find_kb_entry(label)
    return entry["marker"] if entry else label


def _display_metric_label(label):
    canonical = _canonical_metric_key(label)
    if canonical and canonical != label:
        return canonical
    return label.title() if isinstance(label, str) and label.islower() else label


SENIOR_TIPS_HI = {
    "HbA1c": "आप क्या खाते हैं इसका छोटा रिकॉर्ड रखें। दोपहर और रात के खाने के बाद 15 मिनट की हल्की सैर शुगर को प्राकृतिक रूप से नियंत्रित करती है।",
    "Fasting Blood Sugar": "सटीक जांच के लिए इस टेस्ट से पहले कम से कम 8 से 10 घंटे तक केवल पानी पिएं और कुछ न खाएं।",
    "Post-Prandial Blood Sugar": "जांच से ठीक पहले बहुत भारी मिठाई या मैदे वाली चीजें खाने से बचें।",
    "Total Cholesterol": "खाने में ऑलिव ऑयल और अधिक फाइबर वाली सब्जियां शामिल करने से कोलेस्ट्रॉल संतुलित रहता है।",
    "LDL Cholesterol": "हरी पत्तेदार सब्जियां और रोज़ाना हल्की सैर खराब कोलेस्ट्रॉल को कम करने में मदद करती हैं।",
    "HDL Cholesterol": "नियमित हल्का व्यायाम और अखरोट जैसे स्वस्थ वसा अच्छे कोलेस्ट्रॉल को बढ़ाने में मदद करते हैं।",
    "Triglycerides": "मीठे पेय पदार्थ और तला-भुना कम करना ट्राइग्लिसराइड्स सुधारने का सबसे तेज़ तरीका है।",
    "Hemoglobin": "ऊर्जा और खून की ताकत बनाए रखने के लिए पालक, सेब या अनार जैसे आयरन युक्त आहार लें।",
    "TSH": "यदि आपको बहुत थकान या अचानक वजन में बदलाव महसूस हो, तो डॉक्टर को यह रिपोर्ट दिखाएं।",
    "Creatinine": "अपनी किडनी को स्वस्थ रखने के लिए पर्याप्त पानी पिएं और बिना डॉक्टर की सलाह के दर्द की दवाएं न लें।",
    "Vitamin D": "सुबह 15 से 20 मिनट की हल्की धूप लेना विटामिन डी बढ़ाने का सबसे आसान तरीका है।",
    "Platelets": "संतुलित आहार और पर्याप्त पानी पीना स्वस्थ रक्त कणिकाओं के लिए अच्छा है।",
}


def _normalize_status(raw_status: str) -> str:
    """Normalize LLM status labels (including EN/HI variants) to green | yellow | red."""
    s = (raw_status or "").strip().lower()
    if s in ("red", "लाल", "high", "low", "critical", "urgent", "abnormal", "elevated", "danger", "positive", "very high", "very low"):
        return "red"
    if s in ("yellow", "पीला", "नारंगी", "orange", "amber", "borderline", "medium", "attention", "mild", "moderate", "slightly high", "slightly low"):
        return "yellow"
    if s in ("green", "हरा", "normal", "ok", "optimal", "negative", "within range", "healthy"):
        return "green"
    return "yellow"


def _matches_single_range_expr(val: float, clause: str) -> bool:
    """Evaluate a single numeric threshold or interval clause."""
    cleaned = clause.replace(",", "").strip()
    if not cleaned:
        return False
    # Range: e.g., 4.0-5.6 or 70 - 100
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)", cleaned)
    if range_match:
        lo, hi = float(range_match.group(1)), float(range_match.group(2))
        if lo <= hi:
            return lo <= val <= hi
    # Upper bound: < X or <= X
    lt_match = re.search(r"(<=|<)\s*(\d+(?:\.\d+)?)", cleaned)
    if lt_match:
        bound = float(lt_match.group(2))
        return val <= bound if lt_match.group(1) == "<=" else val < bound
    # Lower bound: > X or >= X
    gt_match = re.search(r"(>=|>)\s*(\d+(?:\.\d+)?)", cleaned)
    if gt_match:
        bound = float(gt_match.group(2))
        return val >= bound if gt_match.group(1) == ">=" else val > bound
    return False


def _matches_range_expr(val: float, expr: str) -> bool:
    """Check whether a numeric value satisfies a threshold/range expression (including 'or' clauses)."""
    if not expr:
        return False
    clauses = re.split(r"\s+(?:or|OR)\s+|;", str(expr))
    return any(_matches_single_range_expr(val, c) for c in clauses if c.strip())


def _extract_report_ref_from_snippet(metric: dict) -> str | None:
    if metric.get("report_ref_range"):
        return str(metric["report_ref_range"]).strip()
    snippet = str(metric.get("source_snippet") or "").strip()
    if "|" in snippet:
        parts = [p.strip() for p in snippet.split("|") if p.strip()]
        for seg in reversed(parts[1:]):
            if re.search(r"\d+(?:,\d{3})*(?:\.\d+)?\s*[-–to]+\s*\d+|[<>]=?\s*\d+", seg):
                cleaned = re.sub(
                    r"^(?:normal|ref(?:erence)?\s*(?:range|interval)?|biological\s*ref(?:erence)?\s*interval|target)\s*[:\-]?\s*",
                    "",
                    seg,
                    flags=re.IGNORECASE,
                ).strip()
                if cleaned:
                    return cleaned
    return None


def _evaluate_biomarker_signal(metric: dict, gender: str = "", language: str = "en") -> dict:
    """
    Ground biomarker status and attach reference_range, signal_reason, and senior_tip
    using report-printed reference ranges and knowledge_base/biomarkers.json.
    """
    entry = _find_kb_entry(metric.get("label", ""))
    value_badge = str(metric.get("value_badge") or "")
    val, val_unit, _ = extract_numeric_reading(value_badge)
    report_ref = _extract_report_ref_from_snippet(metric)
    is_hi = language == "hi"

    if not entry:
        updated_status = metric["status"]
        signal_reason = None
        if val is not None and report_ref and units_compatible(val_unit, report_ref):
            cmp_val = scale_value_for_range(val, val_unit, report_ref)
            if _matches_range_expr(cmp_val, report_ref):
                updated_status = "green"
                signal_reason = (
                    f"{val:g} रिपोर्ट की सामान्य सीमा के भीतर है ({report_ref})"
                    if is_hi
                    else f"{val:g} is within report reference range ({report_ref})"
                )
            else:
                updated_status = "red"
                signal_reason = (
                    f"{val:g} रिपोर्ट की सामान्य सीमा से बाहर है ({report_ref})"
                    if is_hi
                    else f"{val:g} is outside report reference range ({report_ref})"
                )
        return {
            **metric,
            "status": updated_status,
            "reference_range": report_ref,
            "signal_reason": signal_reason,
            "senior_tip": None,
            "urgency_triggered": False,
            "urgency_threshold": None,
        }

    normal_expr = str(entry.get("normal_range") or "")
    # Handle gender-specific normal ranges (e.g., Hemoglobin Male/Female)
    is_gender_split = "male" in normal_expr.lower() and "female" in normal_expr.lower()
    if is_gender_split:
        g = (gender or "").strip().lower()
        if g.startswith("f"):
            m = re.search(r"(\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?[^,;]*female[^,;]*|female[^:]*:\s*\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?)", normal_expr, re.IGNORECASE)
            if m:
                normal_expr = m.group(0)
        elif g.startswith("m"):
            m = re.search(r"(\d+(?:\.\d+)?\s*-\s*\d+(?:\.\d+)?[^,;]*male)", normal_expr, re.IGNORECASE)
            if m:
                normal_expr = m.group(0)
        else:
            # Conservative union bounds when gender is unknown
            normal_expr = "12.0-17.5 g/dL"

    updated_status = metric["status"]
    signal_reason = None
    urgency_triggered = False
    matched_urgency_threshold = None

    if val is not None and units_compatible(val_unit, normal_expr):
        kb_val = scale_value_for_range(val, val_unit, normal_expr)
        urgency_expr = str(entry.get("urgency_threshold") or "")
        abnormal_expr = str(entry.get("abnormal") or "")
        borderline_expr = str(entry.get("borderline") or "")

        if urgency_expr and _matches_range_expr(kb_val, urgency_expr):
            updated_status = "red"
            urgency_triggered = True
            matched_urgency_threshold = urgency_expr
            signal_reason = (
                f"{val:g} तत्काल ध्यान देने योग्य सीमा में है ({urgency_expr})"
                if is_hi
                else f"{val:g} reaches urgent threshold ({urgency_expr})"
            )
        elif abnormal_expr and _matches_range_expr(kb_val, abnormal_expr):
            updated_status = "red"
            signal_reason = (
                f"{val:g} असामान्य सीमा में है ({abnormal_expr})"
                if is_hi
                else f"{val:g} is in abnormal range ({abnormal_expr})"
            )
        elif normal_expr and _matches_range_expr(kb_val, normal_expr):
            updated_status = "green"
            signal_reason = (
                f"{val:g} सामान्य सीमा के भीतर है ({entry.get('normal_range')})"
                if is_hi
                else f"{val:g} is within normal range ({entry.get('normal_range')})"
            )
        elif borderline_expr and _matches_range_expr(kb_val, borderline_expr):
            updated_status = "yellow"
            signal_reason = (
                f"{val:g} सीमा के पास (बॉर्डरलाइन) है ({borderline_expr})"
                if is_hi
                else f"{val:g} is borderline ({borderline_expr})"
            )
        elif is_gender_split:
            # E.g. Male Hemoglobin 12.6 g/dL (below 13.5-17.5 normal, above 11.0 abnormal)
            updated_status = "yellow"
            signal_reason = (
                f"{val:g} सामान्य सीमा के पास है ({normal_expr})"
                if is_hi
                else f"{val:g} is below expected male range ({normal_expr})"
            )

        # Cross-check against report's own printed reference range if unit-compatible
        if report_ref and units_compatible(val_unit, report_ref):
            rep_val = scale_value_for_range(val, val_unit, report_ref)
            in_report_ref = _matches_range_expr(rep_val, report_ref)
            if updated_status == "green" and not in_report_ref:
                updated_status = "yellow"
                signal_reason = (
                    f"{val:g} रिपोर्ट में दी गई सामान्य सीमा ({report_ref}) से बाहर है"
                    if is_hi
                    else f"{val:g} falls outside report reference range ({report_ref})"
                )

    marker_name = entry.get("marker", "")
    senior_tip = SENIOR_TIPS_HI.get(marker_name) if is_hi else entry.get("senior_tip")
    if is_hi and not senior_tip:
        senior_tip = entry.get("senior_tip")

    desc = str(metric.get("description") or "").strip()
    normal_range_str = entry.get("normal_range")
    if val is not None and normal_range_str and (len(desc) < 48 or not re.search(r"\d", desc)):
        plain_addition = (
            f" आपका मान {val:g} है; सामान्य रूप से यह {normal_range_str} होना चाहिए।"
            if is_hi
            else f" Your reading is {val:g}; it should normally be {normal_range_str}."
        )
        desc = f"{desc}{plain_addition}".strip() if desc else plain_addition.strip()

    return {
        **metric,
        "description": desc,
        "status": updated_status,
        "reference_range": normal_range_str,
        "signal_reason": signal_reason,
        "senior_tip": senior_tip,
        "urgency_triggered": urgency_triggered,
        "urgency_threshold": matched_urgency_threshold,
    }


def build_critical_triage(metrics: list[dict], summary_data: dict | None = None, language: str = "en") -> dict:
    """Build deterministic red-flag triage guidance when critical thresholds are exceeded."""
    is_hi = language == "hi"
    triggered = [
        {
            "label": m.get("label", "Marker"),
            "value_badge": m.get("value_badge", ""),
            "threshold": m.get("urgency_threshold") or "",
        }
        for m in (metrics or [])
        if m.get("urgency_triggered")
    ]

    if triggered:
        names = ", ".join(f"{t['label']} ({t['value_badge']})" for t in triggered[:3])
        return {
            "level": "critical",
            "headline": (
                "तत्काल डॉक्टर से संपर्क करने योग्य मान"
                if is_hi
                else "Critical Value Alert — Contact Your Doctor Promptly"
            ),
            "guidance": (
                f"{names} गंभीर सीमा में हैं। कृपया आज ही अपने डॉक्टर या नजदीकी क्लिनिक से संपर्क करें। यदि सीने में दर्द, चक्कर या सांस लेने में तकलीफ हो, तो तुरंत आपातकालीन सेवा लें।"
                if is_hi
                else f"{names} crossed a critical clinical threshold. Please contact your physician today to review these results, or seek urgent medical care if you feel chest pain, dizziness, or shortness of breath."
            ),
            "triggered_markers": triggered,
        }

    has_flagged = any(str(m.get("status", "")).lower() in ("red", "yellow", "orange", "amber") for m in (metrics or []))
    is_imaging = isinstance(summary_data, dict) and summary_data.get("report_type") == "imaging"
    if has_flagged or is_imaging:
        return {
            "level": "priority",
            "headline": "डॉक्टर के साथ समीक्षा की सलाह" if is_hi else "Routine Physician Review Recommended",
            "guidance": (
                "कुछ मान या अवलोकन सामान्य सीमा से बाहर हैं; अपनी अगली नियमित विजिट में इन्हें डॉक्टर को दिखाएं।"
                if is_hi
                else "Some findings fall outside the standard range; share this snapshot at your next scheduled appointment."
            ),
            "triggered_markers": [],
        }

    return {
        "level": "routine",
        "headline": "कोई गंभीर रेड-फ्लैग नहीं" if is_hi else "No Critical Red Flags Detected",
        "guidance": (
            "सभी जांचे गए मान स्थिर दिखाई देते हैं; नियमित जांच जारी रखें।"
            if is_hi
            else "Reviewed values do not cross emergency thresholds; continue routine follow-up."
        ),
        "triggered_markers": [],
    }


def _parse_page_lines(report_text: str) -> list[tuple[int | None, str]]:
    """Split extracted report text into (page_number, line_text) tuples."""
    if not report_text:
        return []
    current_page: int | None = None
    parsed: list[tuple[int | None, str]] = []
    for raw_line in report_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        page_match = re.match(r"^\[Page\s+(\d+)\]$", line, re.IGNORECASE)
        if page_match:
            current_page = int(page_match.group(1))
            continue
        parsed.append((current_page, line))
    return parsed


def verify_metrics_against_source(metrics: list[dict], report_text: str) -> list[dict]:
    """Deterministically verify metric numbers against raw PDF text and attach page citations."""
    page_lines = _parse_page_lines(report_text)
    if not page_lines:
        return [
            {**m, "verified": False, "source_page": None, "source_snippet": None}
            for m in metrics
        ]

    verified_metrics = []
    for metric in metrics:
        value_badge = str(metric.get("value_badge") or "")
        val_num, _, _ = extract_numeric_reading(value_badge)
        numbers = re.findall(r"\d+(?:\.\d+)?", value_badge.replace(",", ""))
        primary_numbers = [f"{val_num:g}"] if val_num is not None else (numbers[:1] if numbers else [])
        if numbers and numbers[0] not in primary_numbers:
            primary_numbers.insert(0, numbers[0])

        label_str = str(metric.get("label", ""))
        label_tokens = {
            tok for tok in re.split(r"[^a-z0-9]+", label_str.lower())
            if len(tok) >= 2
        }
        kb_entry = _find_kb_entry(label_str)
        if kb_entry:
            for alias in kb_entry.get("aliases", []):
                for tok in re.split(r"[^a-z0-9]+", alias.lower()):
                    if len(tok) >= 2:
                        label_tokens.add(tok)

        matched_page: int | None = None
        matched_snippet: str | None = None
        best_score = 0

        for num in primary_numbers:
            num_pattern = re.compile(rf"(?<!\d){re.escape(num)}(?!\d)")
            for page_num, line in page_lines:
                lower_line = line.lower()
                label_hits = sum(
                    1 for tok in label_tokens
                    if re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", lower_line)
                )
                if label_hits == 0:
                    continue

                # Prefer checking the value cell (not parenthetical qualifiers or Normal/Ref columns)
                search_target = re.sub(r"\([^)]*\)", " ", line)
                if "|" in search_target:
                    segs = [s.strip() for s in search_target.split("|") if s.strip()]
                    non_ref_segs = [
                        s for s in segs[1:]
                        if not re.match(r"^(?:normal|ref|biological\s*ref|target)\s*[:\-]", s, re.IGNORECASE)
                        and not re.search(r"\d+\s*[-–]\s*\d+", s)
                    ]
                    search_target = " | ".join(non_ref_segs) if non_ref_segs else " | ".join(segs[1:])

                if not num_pattern.search(search_target.replace(",", "")):
                    continue

                score = 1 + (label_hits * 2)
                if score > best_score:
                    best_score = score
                    matched_page = page_num
                    matched_snippet = (line[:137] + "...") if len(line) > 140 else line
                if label_hits > 0:
                    break
            if best_score > 1:
                break

        verified_metrics.append({
            **metric,
            "verified": best_score > 0,
            "source_page": matched_page,
            "source_snippet": matched_snippet,
        })

    return verified_metrics


def _reconcile_patient_info(raw_p_info: dict, parsed_p_info: dict, redact_pii: bool = False) -> dict:
    """Fill missing or inaccurate LLM patient_info fields from deterministic source parsing."""
    p_in = raw_p_info if isinstance(raw_p_info, dict) else {}

    def _is_generic(val: str | None, generics: tuple[str, ...]) -> bool:
        s = str(val or "").strip()
        return (not s) or s.lower() in generics

    name = str(p_in.get("name") or "").strip()
    if redact_pii or parsed_p_info.get("name") == "[REDACTED]":
        name = "[REDACTED]"
    elif _is_generic(name, ("valued patient", "n/a", "unknown", "patient")):
        name = parsed_p_info.get("name") or "Valued Patient"

    age = str(p_in.get("age") or "").strip()
    if parsed_p_info.get("age") and parsed_p_info["age"] != "N/A":
        if _is_generic(age, ("n/a", "unknown")) or not re.search(r"\d+", age):
            age = parsed_p_info["age"]
    elif not age:
        age = "N/A"

    gender = str(p_in.get("gender") or "").strip()
    if parsed_p_info.get("gender") and parsed_p_info["gender"] != "N/A":
        if _is_generic(gender, ("n/a", "unknown")) or gender.lower() != parsed_p_info["gender"].lower():
            gender = parsed_p_info["gender"]
    elif not gender:
        gender = "N/A"

    centre = str(p_in.get("centre") or "").strip()
    if _is_generic(centre, ("diagnostic center", "n/a", "unknown")) and parsed_p_info.get("centre") not in (None, "Diagnostic Center"):
        centre = parsed_p_info["centre"]
    elif not centre:
        centre = parsed_p_info.get("centre") or "Diagnostic Center"

    date = str(p_in.get("date") or "").strip()
    if _is_generic(date, ("today", "n/a", "unknown")) and parsed_p_info.get("date") not in (None, "Today"):
        date = parsed_p_info["date"]
    elif not date:
        date = parsed_p_info.get("date") or "Today"

    report_no = str(p_in.get("report_no") or "").strip()
    if redact_pii or parsed_p_info.get("report_no") == "[REDACTED]":
        report_no = "[REDACTED]"
    elif _is_generic(report_no, ("new", "n/a", "unknown")) and parsed_p_info.get("report_no") not in (None, "NEW"):
        report_no = parsed_p_info["report_no"]
    elif not report_no:
        report_no = parsed_p_info.get("report_no") or "NEW"

    return {
        "name": name,
        "age": age,
        "gender": gender,
        "centre": centre,
        "date": date,
        "report_no": report_no,
    }


def normalize_summary_payload(summary_data, report_text="", language="en", redact_pii: bool = False):
    """Ensures AI output matches expected UI schema, reconciles values against source rows, and grounds signals."""
    payload = summary_data if isinstance(summary_data, dict) else {}
    parsed_patient = parse_patient_info(report_text) if report_text else {}
    patient_info = _reconcile_patient_info(payload.get("patient_info", {}), parsed_patient, redact_pii=redact_pii)
    gender = str(patient_info.get("gender") or "")

    parsed_rows = parse_lab_rows(report_text, BIOMARKERS_KB) if report_text else []
    row_by_key: dict[str, dict] = {}
    for r in parsed_rows:
        r_key = _canonical_metric_key(r["label"]).lower()
        row_by_key.setdefault(r_key, r)

    metrics = []
    covered_keys: set[str] = set()

    for item in payload.get("clinical_metrics", []):
        raw_label = item.get("label", "Health Marker")
        disp_label = _display_metric_label(raw_label)
        canon_key = _canonical_metric_key(disp_label).lower()
        value_badge = str(item.get("value_badge") or item.get("value", "N/A"))
        desc = str(item.get("description") or "Analyzed value.")

        matched_row = row_by_key.get(canon_key)
        if not matched_row and canon_key:
            # Fuzzy token overlap fallback for non-KB marker names
            disp_toks = {t for t in re.split(r"[^a-z0-9]+", disp_label.lower()) if len(t) >= 2}
            for rk, rv in row_by_key.items():
                r_toks = {t for t in re.split(r"[^a-z0-9]+", rk) if len(t) >= 2}
                if disp_toks and (disp_toks <= r_toks or r_toks <= disp_toks):
                    matched_row = rv
                    canon_key = rk
                    break

        extra_fields: dict = {}
        if matched_row:
            covered_keys.add(canon_key)
            llm_val, llm_unit, _ = extract_numeric_reading(value_badge)
            src_val = matched_row.get("value_num")
            src_unit = matched_row.get("unit") or ""
            # Correct mismatched/hallucinated value or unit against exact source row
            if src_val is not None:
                val_mismatch = (llm_val is None) or (abs(llm_val - src_val) > 1e-6)
                unit_mismatch = bool(src_unit and llm_unit and not units_compatible(llm_unit, src_unit))
                if val_mismatch or unit_mismatch:
                    value_badge = matched_row["value_badge"]
                    kb_m = matched_row.get("kb_entry")
                    if kb_m and language != "hi":
                        desc = str(kb_m.get("plain_english") or f"Your report shows {disp_label} at {value_badge}.")
                    elif language == "hi":
                        desc = f"रिपोर्ट में {disp_label} का मान {value_badge} पाया गया।"
                    else:
                        desc = f"Your report shows {disp_label} at {value_badge}."
            if matched_row.get("report_ref_range"):
                extra_fields["report_ref_range"] = matched_row["report_ref_range"]

        metrics.append({
            "label": disp_label,
            "status": _normalize_status(item.get("status", "green")),
            "value_badge": value_badge,
            "description": desc,
            **extra_fields,
        })

    # Append any source biomarkers that the LLM omitted
    is_hi = language == "hi"
    for rk, row in row_by_key.items():
        if rk in covered_keys:
            continue
        kb_entry = row.get("kb_entry")
        label = row["label"]
        val_badge = row["value_badge"]
        report_ref = row.get("report_ref_range")
        if kb_entry:
            desc = (
                f"रिपोर्ट में {label} का मान {val_badge} पाया गया।"
                if is_hi
                else str(kb_entry.get("plain_english") or f"Your report shows {label} at {val_badge}.")
            )
        else:
            ref_hint = f" (सामान्य सीमा: {report_ref})" if (is_hi and report_ref) else (f" (Reference range: {report_ref})" if report_ref else "")
            desc = (
                f"रिपोर्ट में {label} का मान {val_badge} दर्ज है{ref_hint}।"
                if is_hi
                else f"Your report lists {label} at {val_badge}{ref_hint}."
            )
        metrics.append({
            "label": label,
            "status": "green",
            "value_badge": val_badge,
            "description": desc,
            **({"report_ref_range": report_ref} if report_ref else {}),
        })

    metrics = verify_metrics_against_source(metrics, report_text)
    metrics = [_evaluate_biomarker_signal(m, gender=gender, language=language) for m in metrics]
    critical_triage = build_critical_triage(metrics, payload, language=language)

    default_insight = "रिपोर्ट विश्लेषण पूरा हुआ।" if language == "hi" else "Report analysis complete."
    default_focus = "मुख्य मापदंडों की जांच करें।" if language == "hi" else "Review flagged metrics below."

    return {
        "patient_info": patient_info,
        "narrative_summary": payload.get("narrative_summary", "Report processed."),
        "clinical_metrics": metrics,
        "urgent_action": payload.get("urgent_action", {"title": "Advice", "description": "Review with doctor."}),
        "critical_triage": critical_triage,
        "aiInsight": payload.get("ai_insight") or payload.get("aiInsight") or default_insight,
        "keyFocus": payload.get("key_focus") or payload.get("keyFocus") or default_focus,
    }

def _get_lang_meta(language: str) -> dict:
    """Resolve centralized language config with safe English fallback."""
    return Config.LANGUAGE_CONFIG.get(language, Config.LANGUAGE_CONFIG["en"])


def simplify_medical_report(report_text, language='en', local_only: bool = False):
    """Initial report simplification with summary caching and fast cloud-first failover."""
    global API_USAGE
    
    if not report_text:
        return "Error: No text provided."

    report_hash = hashlib.md5(report_text[:MAX_INPUT_CHARS].encode("utf-8")).hexdigest()[:16]
    cache_lang_key = f"v2:{language}:local" if local_only else f"v2:{language}"
    try:
        from utils.session_store import get_cached_response, cache_response
        cached = get_cached_response(report_hash, "__summary__", cache_lang_key, cache_type="summary")
        if cached and cached.get("text"):
            try:
                parsed_cached = json.loads(_clean_json_string(cached["text"]))
                if isinstance(parsed_cached, dict) and parsed_cached.get("clinical_metrics"):
                    API_USAGE["cache_hits"] += 1
                    return cached["text"]
            except Exception:
                pass
    except Exception:
        cache_response = None  # type: ignore

    lang_meta = _get_lang_meta(language)
    lang_instr = lang_meta["name"]
    lang_rule = lang_meta["prompt_rule"]
    effective_system = f"{SYSTEM_PROMPT}\n\n{lang_rule}"
    prompt = f"{effective_system}\n\nLanguage: {lang_instr}\n\nReport:\n{report_text[:MAX_INPUT_CHARS]}"

    def _cache_and_return(raw_out: str, source: str, model_used: str) -> str:
        try:
            parsed_out = json.loads(raw_out)
            if isinstance(parsed_out, dict) and parsed_out.get("clinical_metrics"):
                from utils.session_store import cache_response as _cr
                _cr(report_hash, "__summary__", cache_lang_key, raw_out,
                    api_source=source, model_used=model_used, cache_type="summary")
        except Exception:
            pass
        return raw_out

    if not local_only:
        # 1a. Try Gemini first (fastest cloud path) with JSON mode
        text, err = _generate_with_gemini(prompt, max_tokens=4096, json_mode=True)
        if text:
            return _cache_and_return(_clean_json_string(text), "gemini_summary", Config.GEMINI_MODEL)

        # 1b. Try OpenRouter fast cloud models BEFORE slow CPU Local Qwen
        if client:
            for model in SUMMARY_MODELS:
                if not is_model_available(model):
                    continue
                try:
                    allowed, retry_after = acquire_api_slot("openrouter")
                    if not allowed:
                        logger.warning(f"OpenRouter rate limit reached; retry after {retry_after}s.")
                        break
                    API_USAGE["openrouter_calls"] += 1
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": prompt}],
                        timeout=7,
                    )
                    res_text = _extract_text_from_response(resp)
                    if res_text:
                        record_model_success(model)
                        return _cache_and_return(_clean_json_string(res_text), "openrouter_summary", model)
                except TimeoutError:
                    record_model_failure(model)
                    continue
                except Exception as e:
                    logger.error(f"OpenRouter summary error ({model}): {e}")
                    record_model_failure(model)
                    continue

    # 1c. Offline Local Fallback: Qwen2.5-3B GGUF
    logger.info("Using local offline summary path (local_only=%s).", local_only)
    if language == "hi":
        hi_sys = (
            "You are Medilo, a compassionate medical report assistant for seniors. "
            "Write all explanations in simple, natural Hindi (Devanagari script). "
            "Output ONLY these labeled lines:\n"
            "NAME: <patient name>\n"
            "AGE: <age>\n"
            "GENDER: <gender>\n"
            "SUMMARY: <2-3 short Hindi sentences summarizing overall health>\n"
            "METRIC: <English metric name> | <green or yellow or red> | <exact value + unit> | <1 short Hindi sentence>\n"
            "URGENT: <short Hindi title> | <1 short Hindi sentence>\n"
            "INSIGHT: <1 short Hindi sentence>\n"
            "FOCUS: <1 short Hindi sentence>"
        )
        local_user_prompt = (
            f"Include a METRIC line for every lab value found in the report. "
            f"Write SUMMARY, metric descriptions, URGENT, INSIGHT, and FOCUS in Hindi.\n\n"
            f"Report:\n{report_text[:LOCAL_MAX_INPUT_CHARS]}"
        )
        local_text, _ = _generate_with_local_qwen(
            hi_sys,
            local_user_prompt,
            max_tokens=700,
            json_mode=False,
        )
        if local_text:
            return _cache_and_return(local_text, "local_qwen_summary", "qwen2.5-3b-instruct-q4_k_m")
    else:
        local_user_prompt = (
            f"Language: {lang_instr}\n"
            f"Output ONLY valid JSON matching the schema. Keep narrative_summary to 2 short sentences "
            f"and include every lab biomarker in clinical_metrics with exact value+unit and 1 short sentence each. {lang_rule}\n\n"
            f"Report:\n{report_text[:LOCAL_MAX_INPUT_CHARS]}"
        )
        local_text, _ = _generate_with_local_qwen(
            effective_system,
            local_user_prompt,
            max_tokens=900,
            json_mode=True,
        )
        if local_text:
            return _cache_and_return(_clean_json_string(local_text), "local_qwen_summary", "qwen2.5-3b-instruct-q4_k_m")

    # Deterministic parser fallback (used in local_only OR when all cloud/local LLMs are unavailable)
    from utils.privacy_helper import build_deterministic_local_summary
    det = build_deterministic_local_summary(report_text, BIOMARKERS_KB, language=language)
    return _cache_and_return(json.dumps(det, ensure_ascii=False), "local_deterministic", "biomarkers-kb")


def _safe_extract_json(raw_text: str) -> dict:
    """Extract a JSON object from LLM text even if wrapped in prose or slightly truncated."""
    cleaned = _clean_json_string(raw_text or "")
    if not cleaned:
        return {}
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        pass
    brace_match = re.search(r"(\{.*\})", cleaned, re.DOTALL)
    if brace_match:
        try:
            parsed = json.loads(brace_match.group(1))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            pass
    start = cleaned.find("{")
    if start != -1:
        fragment = cleaned[start:]
        last_comma = fragment.rfind(",")
        if last_comma > 0:
            candidate = fragment[:last_comma]
            repaired = (
                candidate
                + ("]" * max(0, candidate.count("[") - candidate.count("]")))
                + ("}" * max(0, candidate.count("{") - candidate.count("}")))
            )
            try:
                parsed = json.loads(repaired)
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                pass
    return {}


def translate_summary_payload(summary_data: dict, target_language: str, local_only: bool = False) -> dict:
    """
    Translate an already-analyzed summary_data dict into target_language ('en' or 'hi')
    while preserving numeric values, statuses, and PDF verification metadata.
    """
    if not isinstance(summary_data, dict):
        return summary_data
    lang = target_language if target_language in Config.LANGUAGE_CONFIG else "en"
    lang_name = _get_lang_meta(lang)["name"]
    is_hi = lang == "hi"

    compact_in = {
        "narrative_summary": summary_data.get("narrative_summary", ""),
        "clinical_metrics": [
            {"label": m.get("label", ""), "description": m.get("description", "")}
            for m in (summary_data.get("clinical_metrics") or [])
        ],
        "imaging_findings": summary_data.get("imaging_findings"),
        "urgent_action": summary_data.get("urgent_action") or {},
        "aiInsight": summary_data.get("aiInsight", ""),
        "keyFocus": summary_data.get("keyFocus", ""),
    }

    trans_prompt = (
        f"Translate ALL human-readable text values in this JSON into simple, natural {lang_name}"
        + (" (Devanagari script / हिंदी)" if is_hi else "")
        + ". Translate narrative_summary, every clinical_metrics[].description, imaging_findings (modality, body_part, scan_quality, observations, questions_for_doctor, safety_note) if present, urgent_action.title, "
        + "urgent_action.description, aiInsight, and keyFocus. Keep metric labels, JSON keys, and numeric values unchanged. "
        + "Return ONLY valid JSON.\n\n"
        + json.dumps(compact_in, ensure_ascii=False)
    )

    translated = {}
    if not local_only:
        text, _ = _generate_with_gemini(trans_prompt, max_tokens=2800)
        if text:
            translated = _safe_extract_json(text)

        if not translated and client:
            for model in SUMMARY_MODELS:
                if not is_model_available(model):
                    continue
                try:
                    allowed, _ = acquire_api_slot("openrouter")
                    if not allowed:
                        break
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": trans_prompt}],
                        timeout=8,
                    )
                    ans = _extract_text_from_response(resp)
                    if ans:
                        cand = _safe_extract_json(ans)
                        if cand:
                            record_model_success(model)
                            translated = cand
                            break
                except Exception:
                    record_model_failure(model)
                    continue

    if not translated:
        local_text, _ = _generate_with_local_qwen(
            f"Translate all JSON text values to {lang_name}. Return ONLY valid JSON.",
            json.dumps(compact_in, ensure_ascii=False),
            max_tokens=850,
            json_mode=True,
        )
        if local_text:
            translated = _safe_extract_json(local_text)

    gender = str((summary_data.get("patient_info") or {}).get("gender") or "")
    trans_metrics = translated.get("clinical_metrics") if isinstance(translated.get("clinical_metrics"), list) else []
    updated_metrics = []
    for idx, orig in enumerate(summary_data.get("clinical_metrics") or []):
        new_desc = orig.get("description", "")
        if idx < len(trans_metrics) and isinstance(trans_metrics[idx], dict):
            new_desc = trans_metrics[idx].get("description") or new_desc
        re_evaluated = _evaluate_biomarker_signal(
            {**orig, "description": new_desc},
            gender=gender,
            language=lang,
        )
        updated_metrics.append(re_evaluated)

    default_insight = "रिपोर्ट विश्लेषण पूरा हुआ।" if is_hi else "Report analysis complete."
    default_focus = "मुख्य मापदंडों की जांच करें।" if is_hi else "Review flagged metrics below."
    orig_insight = summary_data.get("aiInsight", "")
    orig_focus = summary_data.get("keyFocus", "")

    updated_imaging = summary_data.get("imaging_findings")
    if isinstance(updated_imaging, dict) and isinstance(translated.get("imaging_findings"), dict):
        t_img = translated["imaging_findings"]
        updated_imaging = {
            **updated_imaging,
            "modality": t_img.get("modality") or updated_imaging.get("modality"),
            "body_part": t_img.get("body_part") or updated_imaging.get("body_part"),
            "scan_quality": t_img.get("scan_quality") or updated_imaging.get("scan_quality"),
            "observations": t_img.get("observations") or updated_imaging.get("observations"),
            "questions_for_doctor": t_img.get("questions_for_doctor") or updated_imaging.get("questions_for_doctor"),
            "safety_note": t_img.get("safety_note") or updated_imaging.get("safety_note"),
        }

    return {
        **summary_data,
        "narrative_summary": translated.get("narrative_summary") or summary_data.get("narrative_summary", ""),
        "clinical_metrics": updated_metrics,
        "critical_triage": build_critical_triage(updated_metrics, summary_data, language=lang),
        **({"imaging_findings": updated_imaging} if updated_imaging else {}),
        "urgent_action": translated.get("urgent_action") or summary_data.get("urgent_action"),
        "aiInsight": translated.get("aiInsight") or (default_insight if is_hi and orig_insight == "Report analysis complete." else orig_insight),
        "keyFocus": translated.get("keyFocus") or (default_focus if is_hi and orig_focus == "Review flagged metrics below." else orig_focus),
    }

def _format_verified_metrics_context(summary_data: dict | None) -> str:
    """Build a compact block of source-verified metrics from the analyzed report."""
    if not isinstance(summary_data, dict):
        return ""
    metrics = summary_data.get("clinical_metrics") or []
    verified_lines = []
    for m in metrics:
        if not isinstance(m, dict):
            continue
        if m.get("verified") is False:
            continue
        label = m.get("label")
        val = m.get("value_badge")
        status = m.get("status")
        page = m.get("source_page")
        if label and val:
            page_tag = f" (Page {page})" if page else ""
            verified_lines.append(f"- {label}: {val} [{status}]{page_tag}")
    if not verified_lines:
        return ""
    return "[VERIFIED REPORT METRICS]\n" + "\n".join(verified_lines[:20])


def _try_pageindex_qa(
    report_id: str,
    question: str,
    language: str,
    pi_doc_id: str,
    system_prompt: str,
    evidence: dict | None = None,
) -> str:
    """Query PageIndex Cloud RAG and cache successful responses."""
    if not pi_doc_id:
        return ""
    try:
        logger.info(f"Attempting PageIndex Q&A for {report_id}")
        API_USAGE["pageindex_calls"] += 1
        result = chat_with_report(pi_doc_id, question, system_prompt=system_prompt)
        if result and not result.startswith("Error"):
            try:
                from utils.session_store import cache_response
                cache_response(report_id, question, language, result,
                               api_source="pageindex", model_used=pi_doc_id,
                               cache_type="qa", evidence=evidence)
            except Exception:
                pass
            return result
    except Exception as e:
        logger.error(f"PageIndex Q&A Failure: {e}")
    return ""

def get_clinical_recommendations(language='en', pi_doc_id=None, kb_data=None):
    """Hybrid clinical insights."""
    lang_instr = _get_lang_meta(language)["name"]
    prompt = f"""Provide a 2-sentence medical summary:
1. AI Insight: Important finding about patient's results.
2. Key Focus: Next step or suggestion.
Output format: JSON {{"ai_insight": "...", "key_focus": "..."}}
Language: {lang_instr}"""
    
    if pi_doc_id:
        try:
            result = chat_with_report(pi_doc_id, prompt)
            if result and not result.startswith("Error"):
                return json.loads(_clean_json_string(result))
        except: pass
    
    if language == 'hi':
        return {"ai_insight": "रिपोर्ट विश्लेषण पूरा हुआ।", "key_focus": "मुख्य मापदंडों की जांच करें।"}
    return {"ai_insight": "Report analysis complete.", "key_focus": "Focus on flagged metrics."}

def answer_followup_question(
    report_id,
    question,
    language='en',
    pi_doc_id=None,
    kb_data=None,
    raw_text="",
    summary_data=None,
    return_evidence: bool = False,
    local_only: bool = False,
):
    """
    Resilient multi-layered Q&A system with page-aware chunked retrieval,
    verified metric grounding, PageIndex Cloud routing, and SQLite caching.
    """
    global API_USAGE

    def _pack(ans_text: str, ev: dict | None = None):
        if return_evidence:
            return ans_text, (ev or {"source_type": "general_knowledge", "sources": [], "verified_metrics": []})
        return ans_text

    # --- CHECK CACHE FIRST ---
    try:
        from utils.session_store import get_cached_response
        cached = get_cached_response(report_id, question, language, cache_type="qa")
        if cached:
            API_USAGE["cache_hits"] += 1
            print(f"DEBUG: CACHE HIT for Q: '{question[:50]}...' (hits: {cached.get('hit_count', 1)})")
            cached_ev = cached.get("evidence") or {
                "source_type": cached.get("source") or "cache",
                "sources": [],
                "verified_metrics": [],
            }
            return _pack(cached["text"], cached_ev)
    except ImportError:
        pass
    except Exception as e:
        print(f"DEBUG: Cache lookup error: {e}")
    # --- END CACHE CHECK ---
    
    instr = _get_lang_meta(language)["name"]
    kb_context = lookup_kb(question, kb_data or []) if kb_data else ""
    verified_block = _format_verified_metrics_context(summary_data)
    verified_metric_lines = [
        ln[2:] for ln in verified_block.splitlines()[1:] if ln.startswith("- ")
    ] if verified_block else []

    system_parts = [FOLLOW_UP_SYSTEM_PROMPT, f"Language Requested: {instr}"]
    if verified_block:
        system_parts.append(verified_block)
    if kb_context:
        system_parts.append(kb_context)
    system_prompt = "\n\n".join(system_parts)

    clean_raw = (raw_text or "").strip()
    has_valid_raw_text = len(clean_raw) > 15 and not clean_raw.startswith("Error:")
    prefer_pageindex = (not local_only) and bool(pi_doc_id) and (
        not has_valid_raw_text
        or Config.RAG_PRIMARY_MODE == "pageindex"
        or len(clean_raw) > MAX_INPUT_CHARS
    )

    # --- OPTIONAL PRIMARY ROUTE: PageIndex Cloud (long/scanned reports or pageindex mode) ---
    if prefer_pageindex:
        pi_ev = {
            "source_type": "pageindex",
            "sources": [],
            "verified_metrics": verified_metric_lines[:6],
        }
        pi_ans = _try_pageindex_qa(report_id, question, language, pi_doc_id, system_prompt, evidence=pi_ev)
        if pi_ans:
            return _pack(pi_ans, pi_ev)

    # --- LEVEL 1: Page-Aware Chunked Raw-Text RAG (Gemini -> Local Qwen -> OpenRouter) ---
    if has_valid_raw_text:
        try:
            logger.info(f"Attempting chunked raw-text Q&A for {report_id} (local_only={local_only})")
            cloud_context, cloud_sources = retrieve_relevant_chunks_with_sources(
                clean_raw, question, kb_data=kb_data, max_chars=MAX_INPUT_CHARS
            )
            local_context, local_sources = retrieve_relevant_chunks_with_sources(
                clean_raw, question, kb_data=kb_data, max_chars=LOCAL_MAX_INPUT_CHARS
            )
            cloud_ev = {
                "source_type": "chunked_rag",
                "sources": cloud_sources,
                "verified_metrics": verified_metric_lines[:6],
            }
            local_ev = {
                "source_type": "chunked_rag",
                "sources": local_sources,
                "verified_metrics": verified_metric_lines[:6],
            }
            lang_tail = (
                "\nIMPORTANT: Reply ONLY in natural, simple Hindi (Devanagari script / हिंदी) in 1-2 short sentences."
                if language == "hi"
                else f"\nIMPORTANT: Reply ONLY in simple {instr} in 1-2 short sentences."
            )
            context_prompt = f"REPORT CONTEXT FROM PDF:\n{cloud_context}\n\nQUESTION FROM PATIENT: {question}{lang_tail}"
            local_context_prompt = f"REPORT CONTEXT FROM PDF:\n{local_context}\n\nQUESTION FROM PATIENT: {question}{lang_tail}"
            full_p = f"{system_prompt}\n\n{context_prompt}"

            if not local_only:
                # 1a. Gemini Direct (fastest cloud path ~1s)
                text, err = _generate_with_gemini(full_p, max_tokens=250)
                if text:
                    logger.info("Fast Q&A Success (Gemini).")
                    try:
                        from utils.session_store import cache_response
                        cache_response(report_id, question, language, text,
                                       api_source="gemini_direct", model_used="gemini-2.0-flash",
                                       cache_type="qa", evidence=cloud_ev)
                    except Exception:
                        pass
                    return _pack(text, cloud_ev)

                # 1b. Fast Cloud Failover to OpenRouter BEFORE slow CPU Local Qwen
                if client:
                    for model in FOLLOW_UP_MODELS:
                        if not is_model_available(model):
                            continue
                        try:
                            allowed, retry_after = acquire_api_slot("openrouter")
                            if not allowed:
                                logger.warning(f"OpenRouter rate limit reached; retry after {retry_after}s.")
                                break
                            API_USAGE["openrouter_calls"] += 1
                            resp = client.chat.completions.create(
                                model=model,
                                messages=[{"role": "user", "content": full_p}],
                                timeout=7,
                            )
                            ans = _extract_text_from_response(resp)
                            if ans:
                                logger.info(f"Fast Q&A Success (OpenRouter - {model}).")
                                record_model_success(model)
                                try:
                                    from utils.session_store import cache_response
                                    cache_response(report_id, question, language, ans,
                                                   api_source="openrouter", model_used=model,
                                                   cache_type="qa", evidence=cloud_ev)
                                except Exception:
                                    pass
                                return _pack(ans, cloud_ev)
                        except TimeoutError:
                            record_model_failure(model)
                            continue
                        except Exception as e:
                            logger.error(f"OpenRouter error: {e}")
                            record_model_failure(model)
                            continue

            # 1c. Offline Local Fallback: Qwen2.5-3B GGUF
            local_text, local_err = _generate_with_local_qwen(system_prompt, local_context_prompt, max_tokens=160)
            if local_text:
                logger.info("Fast Q&A Success (Local Qwen2.5-3B GGUF).")
                try:
                    from utils.session_store import cache_response
                    cache_response(report_id, question, language, local_text,
                                   api_source="local_qwen", model_used="qwen2.5-3b-instruct-q4_k_m",
                                   cache_type="qa", evidence=local_ev)
                except Exception:
                    pass
                return _pack(local_text, local_ev)

            if local_only:
                q_lower = question.lower()
                matched_metrics = [
                    m for m in (summary_data or {}).get("clinical_metrics", [])
                    if str(m.get("label", "")).lower() in q_lower
                    or any(tok in q_lower for tok in str(m.get("label", "")).lower().split() if len(tok) > 2)
                ]
                if not matched_metrics:
                    matched_metrics = [
                        m for m in (summary_data or {}).get("clinical_metrics", [])
                        if str(m.get("status", "")).lower() in ("red", "yellow", "orange")
                    ][:2] or (summary_data or {}).get("clinical_metrics", [])[:2]
                if matched_metrics:
                    bits = [f"{m.get('label')}: {m.get('value_badge')} ({m.get('description', '')})" for m in matched_metrics[:2]]
                    det_ans = (
                        ("स्थानीय रिपोर्ट के आधार पर: " if language == "hi" else "Based on your local report: ")
                        + " ".join(bits)
                    )
                    return _pack(det_ans, local_ev)
                if local_sources:
                    first_src = local_sources[0]
                    det_ans = (
                        f"पेज {first_src.get('page', 1)} पर मिला विवरण: {first_src.get('snippet', '')}"
                        if language == "hi"
                        else f"From Page {first_src.get('page', 1)} of your report: {first_src.get('snippet', '')}"
                    )
                    return _pack(det_ans, local_ev)
        except Exception as e:
            logger.error(f"Fast direct Q&A failure: {e}")

    # --- LEVEL 2: PageIndex Cloud RAG Fallback ---
    if (not local_only) and pi_doc_id and not prefer_pageindex:
        pi_ev = {
            "source_type": "pageindex",
            "sources": [],
            "verified_metrics": verified_metric_lines[:6],
        }
        pi_ans = _try_pageindex_qa(report_id, question, language, pi_doc_id, system_prompt, evidence=pi_ev)
        if pi_ans:
            return _pack(pi_ans, pi_ev)

    # --- LEVEL 3: General Knowledge / Emergency Fallback (not cached when report context existed) ---
    logger.info(f"Attempting LEVEL 3 Q&A (General Knowledge) for {report_id}")
    gen_ev = {
        "source_type": "general_knowledge",
        "sources": [],
        "verified_metrics": [],
    }
    prompt = f"[CRITICAL: No specific report context available. Answer as a general medical assistant.]\n{system_prompt}\n\nQuestion: {question}"
    
    if not local_only:
        text, err = _generate_with_gemini(prompt)
        if text:
            if not has_valid_raw_text and not pi_doc_id:
                try:
                    from utils.session_store import cache_response
                    cache_response(report_id, question, language, text,
                                   api_source="gemini_fallback", model_used="gemini-general",
                                   cache_type="qa", evidence=gen_ev)
                except Exception:
                    pass
            return _pack(text, gen_ev)

    # Hybrid Local Fallback: Qwen2.5-3B GGUF for general knowledge
    local_text, _ = _generate_with_local_qwen(system_prompt, f"Question: {question}", max_tokens=250)
    if local_text:
        if not has_valid_raw_text and not pi_doc_id:
            try:
                from utils.session_store import cache_response
                cache_response(report_id, question, language, local_text,
                               api_source="local_qwen_fallback", model_used="qwen2.5-3b-instruct-q4_k_m",
                               cache_type="qa", evidence=gen_ev)
            except Exception:
                pass
        return _pack(local_text, gen_ev)
    
    if language == 'hi':
        return _pack("मुझे खेद है, मैं अभी आपकी रिपोर्ट के विवरण तक नहीं पहुंच पा रहा हूं। कृपया बाद में प्रयास करें या अपने डॉक्टर से परामर्श करें।", gen_ev)
    return _pack("I'm sorry, I'm having trouble accessing your report context right now. Please try again later or consult your doctor.", gen_ev)


# ============ API USAGE AND MONITORING ============

def get_api_usage_stats() -> dict:
    """
    Get current API usage statistics for monitoring.
    """
    global API_USAGE
    stats = API_USAGE.copy()
    
    # Add cache stats from session store
    try:
        from utils.session_store import get_cache_stats
        cache_stats = get_cache_stats()
        stats["cache"] = cache_stats
        
        # Calculate cache hit rate
        total_cache_requests = stats["cache_hits"] + stats.get("cache", {}).get("qa_cache", 0)
        if total_cache_requests > 0:
            stats["cache_hit_rate"] = round((stats["cache_hits"] / total_cache_requests) * 100, 2)
        else:
            stats["cache_hit_rate"] = 0
    except Exception as e:
        stats["cache_error"] = str(e)
    
    # Add circuit breaker status
    stats["circuit_breakers"] = {}
    for model, cb in CIRCUIT_BREAKER.items():
        stats["circuit_breakers"][model] = {
            "failures": cb["failures"],
            "available": is_model_available(model),
            "cooldown_remaining": max(0, CIRCUIT_BREAKER_COOLDOWN - (time.time() - cb["last_failure"])) 
                                  if cb["failures"] >= CIRCUIT_BREAKER_THRESHOLD else 0
        }
    
    stats["rate_limits"] = get_rate_limit_status()
    return stats


def reset_api_usage():
    """Reset API usage counters (for testing/new day)."""
    global API_USAGE
    API_USAGE = {
        "openrouter_calls": 0,
        "gemini_calls": 0,
        "local_qwen_calls": 0,
        "pageindex_calls": 0,
        "murf_calls": 0,
        "cache_hits": 0,
        "requests_today": 0
    }
    # Reset circuit breakers
    for model in CIRCUIT_BREAKER:
        CIRCUIT_BREAKER[model] = {"failures": 0, "last_failure": 0, "skip_until": 0}
    reset_rate_limits()
    print("DEBUG: API usage counters reset")
