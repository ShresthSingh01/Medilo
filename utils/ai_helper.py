import logging
import os
import re
import threading
import time
import json
import traceback
import hashlib
from openai import OpenAI
from functools import wraps

# PageIndex RAG Import
from config import Config
from utils.pageindex_store import chat_with_report, lookup_kb
from utils.rate_limiter import acquire_api_slot, get_rate_limit_status, reset_rate_limits

logger = logging.getLogger("Medilo.AI")

# Configure OpenRouter Client
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=Config.OPENROUTER_API_KEY,
) if Config.OPENROUTER_API_KEY else None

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

JSON Structure:
{
  "patient_info": {"name": "...", "age": "...", "gender": "...", "centre": "...", "date": "...", "report_no": "..."},
  "narrative_summary": "Friendly explanation of overall health. Mention abnormal findings clearly.",
  "clinical_metrics": [
    {"label": "...", "status": "red|orange|green", "value_badge": "Value + Range", "description": "Simple explanation"}
  ],
  "urgent_action": {"title": "...", "description": "..."},
  "ai_insight": "1 concise sentence on the most important finding.",
  "key_focus": "1 concise sentence on the recommended next step."
}"""

# Hybrid (Report + Web) Knowledge Prompt
FOLLOW_UP_SYSTEM_PROMPT = """You are Medilo, a personal medical librarian for seniors.
RULES:
1. Patient Data: For specific questions about the patient's results, ONLY use the Provided Context. Mention exact values.
2. Medical Terms: For general medical definitions (e.g., 'What is LDL?'), use your internal medical knowledge (the web) to explain simply.
3. Tone: Compassionate, non-alarming, and senior-friendly.
4. Conciseness: BE EXTREMELY CONCISE. Respond in 1-2 SHORT sentences maximum. We want to avoid overwhelming the user with long audio responses.
5. If information is missing from BOTH the report and your knowledge, advise consulting a doctor.
6. Language: Response MUST be in the requested language."""

MAX_INPUT_CHARS = 10000
LOCAL_MAX_INPUT_CHARS = 2200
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


def _generate_with_gemini(prompt_text, model_name="gemini-2.0-flash", max_tokens=1000):
    """Generate content using Google Gemini with usage tracking and safe rate limiting."""
    global API_USAGE, _GEMINI_SKIP_UNTIL
    if time.time() < _GEMINI_SKIP_UNTIL:
        return "", "Gemini temporarily bypassed after transport error"

    client = _get_gemini_client()
    if not client: return "", "Missing Credentials"

    allowed, retry_after = acquire_api_slot("gemini")
    if not allowed:
        logger.warning(f"Gemini rate limit reached; retry after {retry_after}s. Falling back.")
        return "", f"Rate limit exceeded (retry after {retry_after}s)"
    
    try:
        API_USAGE["gemini_calls"] += 1
        response = client.models.generate_content(
            model=model_name,
            contents=prompt_text,
            config={"max_output_tokens": max_tokens, "temperature": 0.2}
        )
        return (response.text or "").strip(), None
    except Exception as e:
        logger.error(f"Gemini Generation Error: {e}")
        if "SSL" in str(e) or "Max retries exceeded" in str(e):
            _GEMINI_SKIP_UNTIL = time.time() + 120
        return "", str(e)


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

def _canonical_metric_key(label):
    lowered = (label or "").lower()
    for b in BIOMARKERS_KB:
        if lowered == b["marker"].lower() or any(a.lower() in lowered for a in b.get("aliases", [])):
            return b["marker"]
    return label

def _display_metric_label(label):
    canonical = _canonical_metric_key(label)
    return canonical.title() if canonical else label

def normalize_summary_payload(summary_data, report_text="", language="en"):
    """Ensures AI output matches expected UI schema and fills missing gaps."""
    payload = summary_data if isinstance(summary_data, dict) else {}
    metrics = []
    
    for item in payload.get("clinical_metrics", []):
        raw_label = item.get("label", "Health Marker")
        raw_status = (item.get("status", "green") or "green").strip().lower()
        if raw_status in ("लाल", "high", "critical", "urgent"):
            raw_status = "red"
        elif raw_status in ("पीला", "नारंगी", "orange", "amber", "borderline", "medium"):
            raw_status = "yellow"
        elif raw_status in ("हरा", "normal", "ok"):
            raw_status = "green"
        metrics.append({
            "label": _display_metric_label(raw_label),
            "status": raw_status,
            "value_badge": item.get("value_badge") or item.get("value", "N/A"),
            "description": item.get("description", "Analyzed value.")
        })

    default_insight = "रिपोर्ट विश्लेषण पूरा हुआ।" if language == "hi" else "Report analysis complete."
    default_focus = "मुख्य मापदंडों की जांच करें।" if language == "hi" else "Review flagged metrics below."

    patient_info = payload.get("patient_info", {})
    return {
        "patient_info": {
            "name": patient_info.get("name", "Valued Patient"),
            "age": patient_info.get("age", "N/A"),
            "gender": patient_info.get("gender", "N/A"),
            "centre": patient_info.get("centre", "Diagnostic Center"),
            "date": patient_info.get("date", "Today"),
            "report_no": patient_info.get("report_no", "NEW"),
        },
        "narrative_summary": payload.get("narrative_summary", "Report processed."),
        "clinical_metrics": metrics,
        "urgent_action": payload.get("urgent_action", {"title": "Advice", "description": "Review with doctor."}),
        "aiInsight": payload.get("ai_insight") or payload.get("aiInsight") or default_insight,
        "keyFocus": payload.get("key_focus") or payload.get("keyFocus") or default_focus,
    }

def simplify_medical_report(report_text, language='en'):
    """Initial report simplification using raw text with caching and optimizations."""
    global API_USAGE
    
    if not report_text: return "Error: No text provided."
    
    lang_instr = "Hindi" if language == 'hi' else "English"
    lang_rule = (
        "CRITICAL LANGUAGE RULE: Write ALL human-readable values (narrative_summary, "
        "clinical_metrics[].description, urgent_action.title, urgent_action.description, "
        "ai_insight, key_focus) in natural, simple Hindi using Devanagari script (हिंदी). "
        "Keep ONLY the JSON keys, patient_info values, value_badge units, and status ('red'|'orange'|'green') in English."
        if language == "hi"
        else "Write all human-readable values in simple, clear English."
    )
    effective_system = f"{SYSTEM_PROMPT}\n\n{lang_rule}"
    prompt = f"{effective_system}\n\nLanguage: {lang_instr}\n\nReport:\n{report_text[:MAX_INPUT_CHARS]}"
    
    # Try bare Gemini first
    text, err = _generate_with_gemini(prompt)
    if text: return _clean_json_string(text)

    # Hybrid Local Fallback: Qwen2.5-3B GGUF when Gemini key is unavailable or fails
    logger.info("Gemini unavailable/failed; falling back to local Qwen2.5-3B GGUF model.")
    if language == "hi":
        hi_sys = (
            "You are Medilo, a compassionate medical report assistant for seniors. "
            "Write all explanations in simple, natural Hindi (Devanagari script). "
            "Output ONLY these labeled lines:\n"
            "NAME: <patient name>\n"
            "AGE: <age>\n"
            "GENDER: <gender>\n"
            "SUMMARY: <2-3 short Hindi sentences summarizing overall health>\n"
            "METRIC: <English metric name> | <green or yellow or red> | <value> | <1 short Hindi sentence>\n"
            "URGENT: <short Hindi title> | <1 short Hindi sentence>\n"
            "INSIGHT: <1 short Hindi sentence>\n"
            "FOCUS: <1 short Hindi sentence>"
        )
        local_user_prompt = (
            f"Include 3-4 METRIC lines for the most important lab values. "
            f"Write SUMMARY, metric descriptions, URGENT, INSIGHT, and FOCUS in Hindi.\n\n"
            f"Report:\n{report_text[:LOCAL_MAX_INPUT_CHARS]}"
        )
        local_text, local_err = _generate_with_local_qwen(
            hi_sys,
            local_user_prompt,
            max_tokens=380,
            json_mode=False,
        )
        if local_text:
            return local_text
    else:
        local_user_prompt = (
            f"Language: {lang_instr}\n"
            f"Output ONLY valid JSON matching the schema. Keep narrative_summary to 2 short sentences "
            f"and include the top 3-4 most important clinical_metrics with 1 very short sentence each. {lang_rule}\n\n"
            f"Report:\n{report_text[:LOCAL_MAX_INPUT_CHARS]}"
        )
        local_text, local_err = _generate_with_local_qwen(
            effective_system,
            local_user_prompt,
            max_tokens=550,
            json_mode=False,
        )
        if local_text:
            return _clean_json_string(local_text)
    
    # Fallback to OpenRouter with circuit breaker and timeout
    if client:
        last_error = ""
        for model in SUMMARY_MODELS:
            # Skip unavailable models (circuit breaker)
            if not is_model_available(model):
                print(f"DEBUG: Skipping {model} (circuit breaker active)")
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
                    timeout=REQUEST_TIMEOUT
                )
                res_text = _extract_text_from_response(resp)
                if res_text:
                    record_model_success(model)
                    return _clean_json_string(res_text)
            except TimeoutError:
                logger.info(f"Timeout for {model}, trying next...")
                record_model_failure(model)
                continue
            except Exception as e:
                last_error = str(e)
                record_model_failure(model)
                continue
        return f"Error: {last_error}" if last_error else "Error: All models failed."
    return "Error: Analysis failed."

def simplify_medical_report_with_pageindex(pi_doc_id, language='en'):
    """Uses PageIndex Cloud for reasoning-based JSON summary."""
    lang_instr = "Hindi" if language == 'hi' else "English"
    prompt = f"Analyze the following indexed medical report context. Generate a clinical JSON summary report in {lang_instr} language as requested."
    text = chat_with_report(pi_doc_id, prompt, system_prompt=SYSTEM_PROMPT)
    if text.startswith("Error"): return text
    return _clean_json_string(text)

def get_clinical_recommendations(language='en', pi_doc_id=None, kb_data=None):
    """Hybrid clinical insights."""
    lang_instr = "Hindi" if language == 'hi' else "English"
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

def answer_followup_question(report_id, question, language='en', pi_doc_id=None, kb_data=None, raw_text=""):
    """
    Resilient multi-layered Q&A system with caching optimization.
    Checks cache before making API calls to reduce rate limit usage.
    """
    global API_USAGE
    
    # --- CHECK CACHE FIRST ---
    try:
        from utils.session_store import get_cached_response
        cached = get_cached_response(report_id, question, language, cache_type="qa")
        if cached:
            API_USAGE["cache_hits"] += 1
            print(f"DEBUG: CACHE HIT for Q: '{question[:50]}...' (hits: {cached.get('hit_count', 1)})")
            return cached["text"]
    except ImportError:
        pass
    except Exception as e:
        print(f"DEBUG: Cache lookup error: {e}")
    # --- END CACHE CHECK ---
    
    instr = "Hindi" if language == 'hi' else "English"
    kb_context = lookup_kb(question, kb_data or []) if kb_data else ""
    system_prompt = f"{FOLLOW_UP_SYSTEM_PROMPT}\nLanguage Requested: {instr}\n{kb_context}"

    # --- LEVEL 1: Fast Direct Raw-Text RAG (Gemini -> Local Qwen -> OpenRouter) ---
    if raw_text and len(raw_text.strip()) > 50:
        try:
            logger.info(f"Attempting fast direct Q&A for {report_id}")
            context_prompt = f"REPORT CONTEXT FROM PDF:\n{raw_text[:MAX_INPUT_CHARS]}\n\nQUESTION FROM PATIENT: {question}"
            local_context_prompt = f"REPORT CONTEXT FROM PDF:\n{raw_text[:LOCAL_MAX_INPUT_CHARS]}\n\nQUESTION FROM PATIENT: {question}"
            full_p = f"{system_prompt}\n\n{context_prompt}"

            # 1a. Gemini Direct (fastest cloud path ~1s)
            text, err = _generate_with_gemini(full_p, max_tokens=250)
            if text:
                logger.info("Fast Q&A Success (Gemini).")
                try:
                    from utils.session_store import cache_response
                    cache_response(report_id, question, language, text,
                                   api_source="gemini_direct", model_used="gemini-2.0-flash", cache_type="qa")
                except: pass
                return text

            # 1b. Hybrid Local Qwen2.5-3B GGUF when Gemini is unavailable/rate-limited
            local_text, local_err = _generate_with_local_qwen(system_prompt, local_context_prompt, max_tokens=220)
            if local_text:
                logger.info("Fast Q&A Success (Local Qwen2.5-3B GGUF).")
                try:
                    from utils.session_store import cache_response
                    cache_response(report_id, question, language, local_text,
                                   api_source="local_qwen", model_used="qwen2.5-3b-instruct-q4_k_m", cache_type="qa")
                except: pass
                return local_text

            # 1c. Failover to OpenRouter with circuit breaker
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
                            timeout=REQUEST_TIMEOUT
                        )
                        ans = _extract_text_from_response(resp)
                        if ans:
                            logger.info(f"Fast Q&A Success (OpenRouter - {model}).")
                            record_model_success(model)
                            try:
                                from utils.session_store import cache_response
                                cache_response(report_id, question, language, ans,
                                               api_source="openrouter", model_used=model, cache_type="qa")
                            except: pass
                            return ans
                    except TimeoutError:
                        record_model_failure(model)
                        continue
                    except Exception as e:
                        logger.error(f"OpenRouter error: {e}")
                        record_model_failure(model)
                        continue
        except Exception as e:
            logger.error(f"Fast direct Q&A failure: {e}")

    # --- LEVEL 2: PageIndex Cloud RAG Fallback ---
    if pi_doc_id:
        try:
            logger.info(f"Attempting PageIndex Q&A fallback for {report_id}")
            API_USAGE["pageindex_calls"] += 1
            result = chat_with_report(pi_doc_id, question, system_prompt=system_prompt)
            if result and not result.startswith("Error"):
                try:
                    from utils.session_store import cache_response
                    cache_response(report_id, question, language, result,
                                   api_source="pageindex", model_used=pi_doc_id, cache_type="qa")
                except: pass
                return result
        except Exception as e:
            logger.error(f"PageIndex Q&A Failure: {e}")

    # --- LEVEL 3: General Knowledge / Emergency Fallback ---
    logger.info(f"Attempting LEVEL 3 Q&A (General Knowledge) for {report_id}")
    prompt = f"[CRITICAL: No specific report context available. Answer as a general medical assistant.]\n{system_prompt}\n\nQuestion: {question}"
    
    text, err = _generate_with_gemini(prompt)
    if text:
        # Cache even the fallback response
        try:
            from utils.session_store import cache_response
            cache_response(report_id, question, language, text,
                           api_source="gemini_fallback", model_used="gemini-general", cache_type="qa")
        except: pass
        return text

    # Hybrid Local Fallback: Qwen2.5-3B GGUF for general knowledge
    local_text, _ = _generate_with_local_qwen(system_prompt, f"Question: {question}", max_tokens=250)
    if local_text:
        try:
            from utils.session_store import cache_response
            cache_response(report_id, question, language, local_text,
                           api_source="local_qwen_fallback", model_used="qwen2.5-3b-instruct-q4_k_m", cache_type="qa")
        except: pass
        return local_text
    
    if language == 'hi':
        return "मुझे खेद है, मैं अभी आपकी रिपोर्ट के विवरण तक नहीं पहुंच पा रहा हूं। कृपया बाद में प्रयास करें या अपने डॉक्टर से परामर्श करें।"
    return "I'm sorry, I'm having trouble accessing your report context right now. Please try again later or consult your doctor."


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
