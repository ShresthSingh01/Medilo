import os
from dotenv import load_dotenv

load_dotenv(override=True)

class Config:
    """Central configuration for Medilo."""
    
    # App Security Settings
    SECRET_KEY = os.getenv("SECRET_KEY")
    if not SECRET_KEY:
        # Critical security warning if missing in production
        print("WARNING: SECRET_KEY not set in environment. Using insecure fallback.")
        SECRET_KEY = "medi-speak-dev-only-secret"
    
    # API Keys
    MURF_API_KEY = os.getenv("MURF_API_KEY")
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
    PAGEINDEX_API_KEY = os.getenv("PAGEINDEX_API_KEY")
    
    # Paths
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    UPLOAD_FOLDER = os.getenv("MEDILO_UPLOAD_DIR") or os.path.join(BASE_DIR, 'uploads')
    KB_PATH = os.path.join(BASE_DIR, "knowledge_base", "biomarkers.json")
    DB_PATH = os.getenv("MEDILO_DB_PATH") or os.path.join(BASE_DIR, ".session_store.db")
    LOCAL_MODEL_PATH = os.getenv("LOCAL_MODEL_PATH", os.path.join(BASE_DIR, "qwen2.5-3b-instruct-q4_k_m.gguf"))
    LOCAL_MODEL_N_CTX = int(os.getenv("LOCAL_MODEL_N_CTX", "4096"))
    
    # App Settings
    ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'webp', 'dcm'}
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB limit
    ALLOWED_ORIGINS = [
        o.strip()
        for o in os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:5185,http://127.0.0.1:5185,http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if o.strip()
    ]
    _render_url = (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if _render_url and _render_url not in ALLOWED_ORIGINS:
        ALLOWED_ORIGINS.append(_render_url)
    _railway_domain = (os.getenv("RAILWAY_PUBLIC_DOMAIN") or "").strip()
    if _railway_domain:
        _railway_url = f"https://{_railway_domain}".rstrip("/")
        if _railway_url not in ALLOWED_ORIGINS:
            ALLOWED_ORIGINS.append(_railway_url)
    KEEP_UPLOADS = os.getenv("KEEP_UPLOADS", "false").lower() == "true"

    # Centralized Language & Voice Mapping
    LANGUAGE_CONFIG = {
        "en": {
            "name": "English",
            "speech_locale": "en-IN",
            "murf_voice": os.getenv("MURF_VOICE_EN", "en-IN-rohan"),
            "prompt_rule": "Write all human-readable values in simple, clear English.",
        },
        "hi": {
            "name": "Hindi",
            "speech_locale": "hi-IN",
            "murf_voice": os.getenv("MURF_VOICE_HI", "hi-IN-rahul"),
            "prompt_rule": (
                "CRITICAL LANGUAGE RULE: Write ALL human-readable values (narrative_summary, "
                "clinical_metrics[].description, urgent_action.title, urgent_action.description, "
                "ai_insight, key_focus) in natural, simple Hindi using Devanagari script (हिंदी). "
                "Keep ONLY the JSON keys, patient_info values, value_badge units, and status ('red'|'orange'|'green') in English."
            ),
        },
        "ta": {
            "name": "Tamil",
            "speech_locale": "ta-IN",
            "murf_voice": os.getenv("MURF_VOICE_TA", ""),
            "prompt_rule": (
                "CRITICAL LANGUAGE RULE: Write ALL human-readable values (narrative_summary, "
                "clinical_metrics[].description, urgent_action.title, urgent_action.description, "
                "ai_insight, key_focus) in natural, simple Tamil using Tamil script (தமிழ்). "
                "Keep ONLY the JSON keys, patient_info values, value_badge units, and status ('red'|'orange'|'green') in English."
            ),
        },
        "mr": {
            "name": "Marathi",
            "speech_locale": "mr-IN",
            "murf_voice": os.getenv("MURF_VOICE_MR", ""),
            "prompt_rule": (
                "CRITICAL LANGUAGE RULE: Write ALL human-readable values (narrative_summary, "
                "clinical_metrics[].description, urgent_action.title, urgent_action.description, "
                "ai_insight, key_focus) in natural, simple Marathi using Devanagari script (मराठी). "
                "Keep ONLY the JSON keys, patient_info values, value_badge units, and status ('red'|'orange'|'green') in English."
            ),
        },
    }
    
    # AI Config
    RAG_PRIMARY_MODE = os.getenv("RAG_PRIMARY_MODE", "hybrid").strip().lower()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest").strip()
    GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-flash-latest").strip()
    OPENROUTER_SUMMARY_MODELS = [m.strip() for m in os.getenv("OPENROUTER_SUMMARY_MODELS", "google/gemini-2.0-flash-lite:free,google/gemini-2.0-flash:free,openrouter/auto").split(",")]
    OPENROUTER_FOLLOWUP_MODELS = [m.strip() for m in os.getenv("OPENROUTER_FOLLOWUP_MODELS", "google/gemini-2.0-flash-lite:free,meta-llama/llama-3.1-8b-instruct:free,openrouter/auto").split(",")]
    
    # TTS Config
    MURF_MODEL_VERSION = os.getenv("MURF_MODEL_VERSION", "GEN3").strip() or "GEN3"
    MIN_TTS_LENGTH = int(os.getenv("MIN_TTS_LENGTH", "12"))
    CACHE_TTL_DAYS = 7

    # Safe API Key Rate Limits (Requests Per Minute / Requests Per Day)
    GEMINI_RPM = int(os.getenv("GEMINI_RPM", "10"))
    GEMINI_RPD = int(os.getenv("GEMINI_RPD", "200"))
    OPENROUTER_RPM = int(os.getenv("OPENROUTER_RPM", "12"))
    OPENROUTER_RPD = int(os.getenv("OPENROUTER_RPD", "200"))
    MURF_RPM = int(os.getenv("MURF_RPM", "30"))
    MURF_RPD = int(os.getenv("MURF_RPD", "300"))
    PAGEINDEX_RPM = int(os.getenv("PAGEINDEX_RPM", "10"))
    PAGEINDEX_RPD = int(os.getenv("PAGEINDEX_RPD", "150"))

def validate_config():
    """Verify that essential API keys are present."""
    missing = []
    if not Config.MURF_API_KEY: missing.append("MURF_API_KEY")
    if not Config.PAGEINDEX_API_KEY: missing.append("PAGEINDEX_API_KEY")
    
    if missing:
        print(f"CRITICAL: Missing required environment variables: {', '.join(missing)}")
        return False
    return True
