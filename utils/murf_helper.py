import logging
import hashlib
import re
from murf import Murf
from config import Config
from utils.rate_limiter import acquire_api_slot

logger = logging.getLogger("Medilo.Murf")

def _clean_text_for_tts(text, language='en'):
    """Clean text for natural doctor-style TTS pronunciation in English and Hindi."""
    clean_text = text.replace("[ATTENTION NEEDED]", "Attention needed.")
    clean_text = clean_text.replace("[ध्यान दें]", "ध्यान दें.")
    clean_text = clean_text.replace("**", "").replace("*", "")
    clean_text = clean_text.replace("#", "")

    if language == 'hi':
        clean_text = re.sub(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", r"\1 से \2", clean_text)
        clean_text = re.sub(r"<\s*(\d+(?:\.\d+)?)", r"\1 से कम", clean_text)
        clean_text = re.sub(r">\s*(\d+(?:\.\d+)?)", r"\1 से अधिक", clean_text)
        clean_text = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1 प्रतिशत", clean_text)
        clean_text = re.sub(r"\blakhs?\s*/\s*cu\.?\s*mm\b", "लाख प्रति क्यूबिक मिलीमीटर", clean_text, flags=re.IGNORECASE)
        clean_text = (
            clean_text.replace("mg/dL", " मिलीग्राम प्रति डेसीलीटर ")
            .replace("g/dL", " ग्राम प्रति डेसीलीटर ")
            .replace("mIU/L", " मिली इंटरनेशनल यूनिट ")
            .replace("ng/mL", " नैनोग्राम प्रति मिलीलीटर ")
            .replace("U/L", " यूनिट प्रति लीटर ")
        )
    else:
        clean_text = re.sub(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", r"\1 to \2", clean_text)
        clean_text = re.sub(r"<\s*(\d+(?:\.\d+)?)", r"under \1", clean_text)
        clean_text = re.sub(r">\s*(\d+(?:\.\d+)?)", r"above \1", clean_text)
        clean_text = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1 percent", clean_text)
        clean_text = re.sub(r"\blakhs?\s*/\s*cu\.?\s*mm\b", "lakhs per cubic millimeter", clean_text, flags=re.IGNORECASE)
        clean_text = (
            clean_text.replace("mg/dL", " milligrams per deciliter ")
            .replace("g/dL", " grams per deciliter ")
            .replace("mIU/L", " milli-international units per liter ")
            .replace("ng/mL", " nanograms per milliliter ")
            .replace("U/L", " units per liter ")
        )

    return " ".join(clean_text.split()).strip()

def _get_text_hash(text: str, language: str = "en", voice_id: str = "") -> str:
    """Generate language-, voice-, and model-scoped hash for text cache key."""
    payload = f"{Config.MURF_MODEL_VERSION}:{language}:{voice_id}:{text}"
    return hashlib.md5(payload.encode('utf-8')).hexdigest()[:16]

def generate_voice_audio(text, language='en'):
    """
    Generates voice audio using Murf AI Python SDK.
    Optimized: Skips TTS for short text and uses audio caching.
    
    Returns:
        dict with 'audioUrl' (or None for short text), 'cached' (bool), 'skipped' (bool)
    """
    # Skip TTS for very short answers - use browser Web Speech API instead
    if len(text.strip()) < Config.MIN_TTS_LENGTH:
        logger.info(f"Skipping TTS for short text ({len(text)} chars). Use browser TTS.")
        return {
            "audioUrl": None, 
            "cached": False, 
            "skipped": True,
            "skipReason": f"text_too_short ({len(text)} < {Config.MIN_TTS_LENGTH})"
        }
    
    lang_meta = Config.LANGUAGE_CONFIG.get(language, Config.LANGUAGE_CONFIG["en"])
    voice_id = lang_meta.get("murf_voice", "")
    locale = lang_meta.get("speech_locale", "en-IN")

    # Check audio cache first (scoped by language & voice_id)
    text_hash = _get_text_hash(text, language=language, voice_id=voice_id)
    try:
        from utils.session_store import get_cached_audio, cache_audio
        cached_url = get_cached_audio(text_hash)
        if cached_url:
            logger.info(f"Using cached TTS audio for hash {text_hash}")
            return {
                "audioUrl": cached_url, 
                "cached": True, 
                "skipped": False
            }
    except ImportError:
        pass  # Cache not available, proceed with API call
    except Exception as e:
        logger.error(f"Audio cache lookup error: {e}")
    
    if not Config.MURF_API_KEY:
        return {"error": "MURF_API_KEY not found in environment", "cached": False, "skipped": False}

    allowed, retry_after = acquire_api_slot("murf")
    if not allowed:
        logger.warning(f"Murf API rate limit reached; retry after {retry_after}s.")
        return {
            "audioUrl": None,
            "error": f"Murf API rate limit reached (retry in {retry_after}s). Using browser speech fallback.",
            "rateLimited": True,
            "cached": False,
            "skipped": False,
        }

    if not voice_id:
        return {
            "audioUrl": None,
            "cached": False,
            "skipped": True,
            "skipReason": f"browser_tts_locale ({locale})",
        }

    try:
        client = Murf(api_key=Config.MURF_API_KEY)
        clean_text = _clean_text_for_tts(text, language=language)

        logger.info(f"Calling Murf AI for TTS (Voice: {voice_id}, Locale: {locale}, Model: {Config.MURF_MODEL_VERSION})")
        response = client.text_to_speech.generate(
            text=clean_text,
            voice_id=voice_id,
            locale=locale,
            model_version=Config.MURF_MODEL_VERSION,
            format="MP3",
            rate=0,
            pitch=0,
            sample_rate=24000
        )

        if hasattr(response, 'audio_file') and response.audio_file:
            # Cache the successful audio URL
            try:
                from utils.session_store import cache_audio
                cache_audio(text_hash, response.audio_file)
            except Exception as cache_error:
                logger.error(f"Failed to cache audio: {cache_error}")
            
            return {"audioUrl": response.audio_file, "cached": False, "skipped": False}

        logger.error(f"Murf API response missing audio_file: {response}")
        return {"error": "No audio URL in Murf response", "cached": False, "skipped": False}

    except Exception as e:
        logger.error(f"Murf SDK Exception: {str(e)}")
        return {"error": f"Error calling Murf AI: {str(e)}", "cached": False, "skipped": False}

def generate_voice_summary(text, language='en'):
    """
    Generate voice summary. Delegates to generate_voice_audio.
    """
    return generate_voice_audio(text, language=language)
