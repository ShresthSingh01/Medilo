from contextlib import asynccontextmanager
import hashlib
import json
import logging
import os
import re
import threading
from time import time
from typing import Optional
import uuid

from fastapi import BackgroundTasks, Body, FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import uvicorn

# Import utilities
from config import Config, validate_config
from utils.pdf_reader import extract_text_from_pdf
from utils.ai_helper import (
    simplify_medical_report,
    answer_followup_question,
    normalize_summary_payload,
    get_api_usage_stats,
    reset_api_usage,
    prewarm_local_llm_async,
)
from utils.murf_helper import generate_voice_summary, generate_voice_audio

# PageIndex RAG Imports
from utils.pageindex_store import init_kb, index_report
from utils.session_store import (
    init_db,
    save_session,
    load_all_sessions,
    get_session,
    cleanup_expired_cache,
)

# --- Initial Logging Setup ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("Medilo")

# --- Shared Application State ---
kb_data: dict = {}
REPORT_CONTEXTS: dict = {}

RATE_LIMIT_LOCK = threading.Lock()

RATE_LIMIT_STATE = {
    "report_asks": {},  # report_id -> [(timestamp, question_hash)]
    "global_asks": [],  # [(timestamp, question_hash)]
    "uploads": [],      # [timestamp]
    "voice": [],        # [timestamp]
}

RATE_LIMIT_CONFIG = {
    "per_report": {"max": 10, "window": 60},  # 10 questions per report per minute
    "global": {"max": 30, "window": 60},      # 30 questions per minute globally
    "uploads": {"max": 5, "window": 60},      # 5 PDF uploads per minute globally
    "voice": {"max": 15, "window": 60},       # 15 TTS requests per minute globally
}


def _consume_sliding_window(bucket: list, limit_cfg: dict) -> tuple[bool, int]:
    now = time()
    window = limit_cfg["window"]
    bucket[:] = [t for t in bucket if now - t < window]
    if len(bucket) >= limit_cfg["max"]:
        retry_after = max(1, int(window - (now - bucket[0])))
        return False, retry_after
    bucket.append(now)
    return True, 0


# --- Request Schemas ---
class FollowupRequest(BaseModel):
    reportId: Optional[str] = None
    question: str = ""
    language: str = "en"


class VoiceRequest(BaseModel):
    text: Optional[str] = None
    language: str = "en"


class RateLimitRequest(BaseModel):
    reportId: str = "global"
    question: str = ""


# --- Lifespan ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    global kb_data, REPORT_CONTEXTS

    if not validate_config():
        logger.critical("MEDILO PRODUCTION ERROR: Required API keys are missing from the environment.")

    kb_data = init_kb(Config.KB_PATH)
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)

    init_db()
    REPORT_CONTEXTS = load_all_sessions()

    logger.info("Cleaning up expired cache entries...")
    cleaned = cleanup_expired_cache()
    logger.info(f"Removed {cleaned} expired cache entries.")

    prewarm_local_llm_async()

    yield


app = FastAPI(title="Medilo API", lifespan=lifespan)

# Enable CORS for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Helpers ---
def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def secure_filename(filename: str) -> str:
    """Sanitize uploaded filename without relying on Werkzeug."""
    base = os.path.basename(filename)
    sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return sanitized or "upload.pdf"


# --- Health & Status Routes ---
@app.get("/")
def health_check():
    return JSONResponse({"status": "ok", "service": "Medilo API"}, status_code=200)


# --- API Endpoints ---
@app.post("/upload")
async def upload_file(
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    language: str = Form("en"),
):
    if file is None:
        return JSONResponse({"error": "No file part"}, status_code=400)

    if not file.filename:
        return JSONResponse({"error": "No selected file"}, status_code=400)

    if not allowed_file(file.filename):
        return JSONResponse({"error": "Allowed file types: PDF"}, status_code=400)

    contents = await file.read()
    if len(contents) > Config.MAX_CONTENT_LENGTH:
        return JSONResponse({"error": "File exceeds 16MB limit"}, status_code=413)

    with RATE_LIMIT_LOCK:
        allowed, retry_after = _consume_sliding_window(
            RATE_LIMIT_STATE["uploads"], RATE_LIMIT_CONFIG["uploads"]
        )
    if not allowed:
        return JSONResponse(
            {"error": f"Too many uploads. Please wait {retry_after}s.", "retry_after": retry_after},
            status_code=429,
        )

    report_id = str(uuid.uuid4())
    filename = secure_filename(f"{report_id}_{file.filename}")
    filepath = os.path.join(Config.UPLOAD_FOLDER, filename)

    with open(filepath, "wb") as f:
        f.write(contents)

    REPORT_CONTEXTS[report_id] = {"ready": False, "status": "Initializing..."}

    logger.info(f"Starting background processing for report {report_id}")
    background_tasks.add_task(process_report_async, report_id, filepath, language)

    return JSONResponse(
        {
            "reportId": report_id,
            "status": "Initializing...",
        },
        status_code=200,
    )


@app.get("/status/{report_id}")
def get_status(report_id: str):
    if report_id not in REPORT_CONTEXTS:
        session_data = get_session(report_id)
        if session_data:
            REPORT_CONTEXTS[report_id] = session_data
        else:
            return JSONResponse({"error": "Not found"}, status_code=404)

    context = REPORT_CONTEXTS[report_id]
    return JSONResponse(
        {
            "ready": context.get("ready", False),
            "status": context.get("status", "Processing..."),
        },
        status_code=200,
    )


@app.get("/report/{report_id}")
def get_report(report_id: str):
    if report_id not in REPORT_CONTEXTS:
        session_data = get_session(report_id)
        if session_data:
            REPORT_CONTEXTS[report_id] = session_data
        else:
            return JSONResponse({"error": "Not found"}, status_code=404)

    context = REPORT_CONTEXTS[report_id]
    if not context.get("ready"):
        return JSONResponse(
            {
                "reportId": report_id,
                "ready": False,
                "status": context.get("status", "Processing..."),
            },
            status_code=202,
        )

    return JSONResponse(
        {
            "reportId": report_id,
            "ready": True,
            "data": context["summary_data"],
            "audioUrl": context.get("audio_url"),
            "language": context.get("language", "en"),
        },
        status_code=200,
    )


def _index_report_background(report_id: str, filepath: str):
    """Index PDF in PageIndex asynchronously without blocking report readiness."""
    try:
        pi_doc_id = index_report(filepath)
        if pi_doc_id and report_id in REPORT_CONTEXTS:
            REPORT_CONTEXTS[report_id]["pi_doc_id"] = pi_doc_id
            ctx = REPORT_CONTEXTS[report_id]
            if ctx.get("ready") and ctx.get("summary_data"):
                save_session(
                    report_id,
                    ctx["summary_data"],
                    ctx.get("language", "en"),
                    pi_doc_id=pi_doc_id,
                    audio_url=ctx.get("audio_url"),
                    raw_text=ctx.get("raw_text", ""),
                )
            logger.info(f"Background PageIndex complete for {report_id}: {pi_doc_id}")
    except Exception as e:
        logger.error(f"Background PageIndex error for {report_id}: {e}")


def _safe_parse_summary_json(summary_raw: str) -> dict:
    """Parse LLM JSON or labeled-line summary output resiliently."""
    cleaned = (summary_raw or "").strip()
    if "```json" in cleaned:
        match = re.search(r"```json\s*(.*?)\s*```", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(1).strip()
    elif "```" in cleaned:
        match = re.search(r"```\s*(.*?)\s*```", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(1).strip()

    try:
        return json.loads(cleaned)
    except Exception:
        pass

    # Parse labeled-line format (used by fast local Hindi summary)
    if "SUMMARY:" in cleaned or "METRIC:" in cleaned:
        parsed: dict = {
            "patient_info": {},
            "clinical_metrics": [],
        }
        for line in cleaned.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("NAME:"):
                parsed["patient_info"]["name"] = line.split(":", 1)[1].strip()
            elif line.startswith("AGE:"):
                parsed["patient_info"]["age"] = line.split(":", 1)[1].strip()
            elif line.startswith("GENDER:"):
                parsed["patient_info"]["gender"] = line.split(":", 1)[1].strip()
            elif line.startswith("SUMMARY:"):
                parsed["narrative_summary"] = line.split(":", 1)[1].strip()
            elif line.startswith("METRIC:"):
                parts = [p.strip() for p in line.split(":", 1)[1].split("|")]
                if len(parts) >= 4:
                    parsed["clinical_metrics"].append(
                        {
                            "label": parts[0],
                            "status": parts[1].lower(),
                            "value_badge": parts[2],
                            "description": parts[3],
                        }
                    )
            elif line.startswith("URGENT:"):
                parts = [p.strip() for p in line.split(":", 1)[1].split("|")]
                if len(parts) >= 2:
                    parsed["urgent_action"] = {"title": parts[0], "description": parts[1]}
            elif line.startswith("INSIGHT:"):
                parsed["ai_insight"] = line.split(":", 1)[1].strip()
            elif line.startswith("FOCUS:"):
                parsed["key_focus"] = line.split(":", 1)[1].strip()
        if parsed.get("narrative_summary") or parsed["clinical_metrics"]:
            return parsed

    # Try extracting outermost {...}
    brace_match = re.search(r"(\{.*\})", cleaned, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(1))
        except Exception:
            pass

    # Recover truncated JSON by closing open brackets/braces
    start = cleaned.find("{")
    if start != -1:
        fragment = cleaned[start:]
        last_comma = fragment.rfind(",")
        if last_comma > 0:
            candidate = fragment[:last_comma]
            open_braces = candidate.count("{") - candidate.count("}")
            open_brackets = candidate.count("[") - candidate.count("]")
            repaired = candidate + ("]" * max(0, open_brackets)) + ("}" * max(0, open_braces))
            try:
                return json.loads(repaired)
            except Exception:
                pass

    # Last-resort plain-text fallback so report never fails
    return {"narrative_summary": cleaned[:600] if cleaned else "Report processed."}


def process_report_async(report_id: str, filepath: str, language: str):
    try:
        REPORT_CONTEXTS[report_id]["status"] = "Extracting text..."
        raw_text = extract_text_from_pdf(filepath)

        # Start PageIndex indexing in parallel so it never blocks the fast summary path
        REPORT_CONTEXTS[report_id]["status"] = "Indexing report..."
        threading.Thread(
            target=_index_report_background,
            args=(report_id, filepath),
            daemon=True,
        ).start()

        REPORT_CONTEXTS[report_id]["status"] = "Analyzing biomarkers..."
        summary_raw = simplify_medical_report(raw_text, language=language)
        summary_data = _safe_parse_summary_json(summary_raw)

        summary_data = normalize_summary_payload(summary_data, raw_text, language=language)

        REPORT_CONTEXTS[report_id]["status"] = "Synthesizing voice..."
        voice_text = summary_data.get("narrative_summary", "Summary processing complete.")
        voice_result = generate_voice_summary(voice_text, language=language)
        audio_url = voice_result.get("audioUrl")

        pi_doc_id = REPORT_CONTEXTS[report_id].get("pi_doc_id")

        # Update Context and DB
        REPORT_CONTEXTS[report_id].update(
            {
                "ready": True,
                "raw_text": raw_text,
                "summary_data": summary_data,
                "language": language,
                "pi_doc_id": pi_doc_id,
                "audio_url": audio_url,
            }
        )
        save_session(
            report_id,
            summary_data,
            language,
            pi_doc_id=pi_doc_id,
            audio_url=audio_url,
            raw_text=raw_text,
        )
        logger.info(f"Background process complete for {report_id}")

    except Exception as e:
        logger.error(f"Background process failed for {report_id}: {e}")
        REPORT_CONTEXTS[report_id]["status"] = f"Error: {e}"


@app.post("/ask-followup")
def ask_followup(payload: FollowupRequest = Body(default_factory=FollowupRequest)):
    try:
        report_id = payload.reportId
        question = (payload.question or "").strip()
        language = payload.language or "en"

        if not report_id:
            return JSONResponse({"error": "Report ID required"}, status_code=400)

        if report_id not in REPORT_CONTEXTS:
            session_data = get_session(report_id)
            if session_data:
                REPORT_CONTEXTS[report_id] = session_data
            else:
                return JSONResponse({"error": "Context not found. Re-upload."}, status_code=404)

        report_context = REPORT_CONTEXTS[report_id]
        pi_doc_id = report_context.get("pi_doc_id")
        raw_text = report_context.get("raw_text", "")

        answer_text = answer_followup_question(
            report_id=report_id,
            question=question,
            language=language,
            pi_doc_id=pi_doc_id,
            kb_data=kb_data,
            raw_text=raw_text,
        )
        voice_result = generate_voice_audio(answer_text, language=language)

        return JSONResponse(
            {
                "answer": answer_text,
                "audioUrl": voice_result.get("audioUrl"),
                "voiceError": voice_result.get("error"),
            },
            status_code=200,
        )
    except Exception as e:
        logger.error(f"Error in /ask-followup: {e}")
        return JSONResponse(
            {"error": "Assistant is temporarily unavailable. Please try again."},
            status_code=200,
        )


@app.post("/generate-voice")
def generate_voice(payload: VoiceRequest = Body(default_factory=VoiceRequest)):
    try:
        text = payload.text
        language = payload.language or "en"
        if not text:
            return JSONResponse({"error": "No text"}, status_code=400)

        with RATE_LIMIT_LOCK:
            allowed, retry_after = _consume_sliding_window(
                RATE_LIMIT_STATE["voice"], RATE_LIMIT_CONFIG["voice"]
            )
        if not allowed:
            return JSONResponse(
                {
                    "audioUrl": None,
                    "error": f"Voice rate limit reached (retry in {retry_after}s). Using browser speech fallback.",
                },
                status_code=429,
            )

        voice_result = generate_voice_audio(text, language=language)
        return JSONResponse(
            {
                "audioUrl": voice_result.get("audioUrl"),
                "error": voice_result.get("error"),
            },
            status_code=200,
        )
    except Exception as e:
        logger.error(f"Error in /generate-voice: {e}")
        return JSONResponse(
            {"error": "Voice synthesis failed. Using browser speech fallback."},
            status_code=200,
        )


@app.get("/api-usage-stats")
def api_usage_stats():
    """Get current API usage statistics for monitoring."""
    stats = get_api_usage_stats()
    return JSONResponse({"success": True, "stats": stats}, status_code=200)


@app.post("/api-reset-usage")
def api_reset_usage():
    """Reset API usage counters (admin endpoint)."""
    reset_api_usage()
    return JSONResponse({"success": True, "message": "Usage counters reset"}, status_code=200)


@app.post("/check-rate-limit")
def check_rate_limit(payload: RateLimitRequest = Body(default_factory=RateLimitRequest)):
    """Check if a question can be asked without rate limiting."""
    report_id = payload.reportId or "global"
    question = payload.question or ""

    current_time = time()
    q_hash = hashlib.md5(f"{report_id}:{question}".encode()).hexdigest()[:8]

    window = RATE_LIMIT_CONFIG["per_report"]["window"]
    RATE_LIMIT_STATE["report_asks"][report_id] = [
        (t, h)
        for t, h in RATE_LIMIT_STATE["report_asks"].get(report_id, [])
        if current_time - t < window
    ]
    RATE_LIMIT_STATE["global_asks"] = [
        (t, h)
        for t, h in RATE_LIMIT_STATE["global_asks"]
        if current_time - t < window
    ]

    report_count = len(RATE_LIMIT_STATE["report_asks"].get(report_id, []))
    global_count = len(RATE_LIMIT_STATE["global_asks"])

    can_ask_report = report_count < RATE_LIMIT_CONFIG["per_report"]["max"]
    can_ask_global = global_count < RATE_LIMIT_CONFIG["global"]["max"]

    if can_ask_report and can_ask_global:
        if report_id not in RATE_LIMIT_STATE["report_asks"]:
            RATE_LIMIT_STATE["report_asks"][report_id] = []
        RATE_LIMIT_STATE["report_asks"][report_id].append((current_time, q_hash))
        RATE_LIMIT_STATE["global_asks"].append((current_time, q_hash))

        return JSONResponse(
            {
                "allowed": True,
                "remaining_report": RATE_LIMIT_CONFIG["per_report"]["max"] - report_count - 1,
                "remaining_global": RATE_LIMIT_CONFIG["global"]["max"] - global_count - 1,
            },
            status_code=200,
        )

    report_requests = RATE_LIMIT_STATE["report_asks"].get(report_id, [])
    first_request_time = report_requests[0][0] if report_requests else current_time
    retry_after = max(1, int(window - (current_time - first_request_time)))

    return JSONResponse(
        {
            "allowed": False,
            "reason": "rate_limited",
            "report_remaining": 0,
            "global_remaining": max(0, RATE_LIMIT_CONFIG["global"]["max"] - global_count),
            "retry_after": retry_after,
        },
        status_code=429,
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    logger.info(f"Medilo Aurora FastAPI Server Starting on Port {port}...")
    logger.info("API Rate Limiting enabled - 10 questions/minute per report")
    uvicorn.run("app:app", host="127.0.0.1", port=port, reload=True)
