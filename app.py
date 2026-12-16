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

from fastapi import BackgroundTasks, Body, FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn

# Import utilities
from config import Config, validate_config
from utils.pdf_reader import extract_text_from_pdf, _extract_text_via_rapidocr
from utils.imaging_helper import (
    analyze_medical_imaging,
    classify_image_input,
    convert_dicom_series,
    convert_dicom_to_png,
)
from utils.privacy_helper import redact_medical_pii
from utils.trends_helper import build_user_trends, compare_reports
from utils.ai_helper import (
    simplify_medical_report,
    answer_followup_question,
    normalize_summary_payload,
    translate_summary_payload,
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
    delete_session,
    cleanup_expired_cache,
    list_user_history,
    list_user_sessions_full,
)
from utils.auth_helper import (
    register_user as auth_register_user,
    login_user as auth_login_user,
    get_user_by_token,
    revoke_token,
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
    "voice": {"max": 30, "window": 60},       # 30 TTS requests per minute globally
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
    includeVoice: bool = True
    localOnly: Optional[bool] = None


class VoiceRequest(BaseModel):
    text: Optional[str] = None
    language: str = "en"


class RateLimitRequest(BaseModel):
    reportId: str = "global"
    question: str = ""


class AuthRegisterRequest(BaseModel):
    username: str
    password: str
    displayName: str = ""


class AuthLoginRequest(BaseModel):
    username: str
    password: str


def _extract_token(request: Request) -> Optional[str]:
    auth_header = (request.headers.get("authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    return None


def _get_optional_user(request: Request) -> Optional[dict]:
    return get_user_by_token(_extract_token(request))


def _can_access_report(context: dict, user: Optional[dict]) -> bool:
    owner_id = context.get("user_id")
    if not owner_id:
        return True
    return bool(user and user.get("id") == owner_id)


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

FRONTEND_DIST_DIR = os.path.join(Config.BASE_DIR, "frontend", "dist")
FRONTEND_INDEX_FILE = os.path.join(FRONTEND_DIST_DIR, "index.html")
FRONTEND_ASSETS_DIR = os.path.join(FRONTEND_DIST_DIR, "assets")


class _ApiPrefixStripMiddleware:
    """Allow built frontend (/api/*) to hit FastAPI directly without a Vite proxy."""

    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path", "")
            if path == "/api":
                scope = {**scope, "path": "/"}
            elif path.startswith("/api/"):
                scope = {**scope, "path": path[4:]}
        await self.asgi_app(scope, receive, send)


# Enable CORS for React frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=Config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(_ApiPrefixStripMiddleware)

if os.path.isdir(FRONTEND_ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS_DIR), name="frontend-assets")


# --- Helpers ---
def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def secure_filename(filename: str) -> str:
    """Sanitize uploaded filename without relying on Werkzeug."""
    base = os.path.basename(filename)
    sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return sanitized or "upload.pdf"


# --- Health & Status Routes ---
@app.get("/health")
def health_endpoint():
    return JSONResponse({"status": "ok", "service": "Medilo API"}, status_code=200)


@app.get("/manifest.webmanifest")
def pwa_manifest():
    path = os.path.join(FRONTEND_DIST_DIR, "manifest.webmanifest")
    if os.path.isfile(path):
        return FileResponse(path, media_type="application/manifest+json")
    return JSONResponse({"error": "Not found"}, status_code=404)


@app.get("/sw.js")
def pwa_service_worker():
    path = os.path.join(FRONTEND_DIST_DIR, "sw.js")
    if os.path.isfile(path):
        return FileResponse(path, media_type="application/javascript")
    return JSONResponse({"error": "Not found"}, status_code=404)


@app.get("/favicon.svg")
def pwa_favicon():
    path = os.path.join(FRONTEND_DIST_DIR, "favicon.svg")
    if os.path.isfile(path):
        return FileResponse(path, media_type="image/svg+xml")
    return JSONResponse({"error": "Not found"}, status_code=404)


@app.get("/icons.svg")
def pwa_icons():
    path = os.path.join(FRONTEND_DIST_DIR, "icons.svg")
    if os.path.isfile(path):
        return FileResponse(path, media_type="image/svg+xml")
    return JSONResponse({"error": "Not found"}, status_code=404)


@app.get("/")
def health_check(request: Request):
    accept = (request.headers.get("accept") or "").lower()
    if "text/html" in accept and os.path.isfile(FRONTEND_INDEX_FILE):
        return FileResponse(FRONTEND_INDEX_FILE, media_type="text/html")
    return JSONResponse({"status": "ok", "service": "Medilo API"}, status_code=200)


# --- Local Auth & User History Routes ---
@app.post("/auth/register")
def register_endpoint(payload: AuthRegisterRequest = Body(...)):
    res, err = auth_register_user(payload.username, payload.password, payload.displayName)
    if err or not res:
        return JSONResponse({"error": err or "Registration failed"}, status_code=400)
    return JSONResponse(res, status_code=200)


@app.post("/auth/login")
def login_endpoint(payload: AuthLoginRequest = Body(...)):
    res, err = auth_login_user(payload.username, payload.password)
    if err or not res:
        return JSONResponse({"error": err or "Invalid credentials"}, status_code=401)
    return JSONResponse(res, status_code=200)


@app.post("/auth/logout")
def logout_endpoint(request: Request):
    revoke_token(_extract_token(request))
    return JSONResponse({"status": "logged_out"}, status_code=200)


@app.get("/auth/me")
def me_endpoint(request: Request):
    user = _get_optional_user(request)
    if not user:
        return JSONResponse({"error": "Not authenticated"}, status_code=401)
    return JSONResponse({"user": user}, status_code=200)


@app.get("/history")
def user_history_endpoint(request: Request):
    user = _get_optional_user(request)
    if not user:
        return JSONResponse({"error": "Authentication required"}, status_code=401)
    items = list_user_history(user["id"])
    return JSONResponse({"items": items, "user": user}, status_code=200)


@app.get("/trends")
def user_trends_endpoint(request: Request):
    user = _get_optional_user(request)
    if not user:
        return JSONResponse({"error": "Authentication required"}, status_code=401)
    rows = list_user_sessions_full(user["id"])
    return JSONResponse(build_user_trends(rows), status_code=200)


@app.get("/compare-reports")
def compare_reports_endpoint(
    request: Request,
    currentId: str,
    previousId: str,
    language: str = "en",
):
    user = _get_optional_user(request)
    cur_ctx = REPORT_CONTEXTS.get(currentId) or get_session(currentId)
    prev_ctx = REPORT_CONTEXTS.get(previousId) or get_session(previousId)
    if not cur_ctx or not prev_ctx:
        return JSONResponse({"error": "One or both reports were not found"}, status_code=404)
    if not _can_access_report(cur_ctx, user) or not _can_access_report(prev_ctx, user):
        return JSONResponse({"error": "Access denied"}, status_code=403)
    cur_payload = {**cur_ctx, "report_id": currentId}
    prev_payload = {**prev_ctx, "report_id": previousId}
    return JSONResponse(compare_reports(cur_payload, prev_payload, language=language), status_code=200)


def _parse_raw_text_pages(raw_text: str) -> list[dict]:
    """Split raw_text with [Page N] markers into structured page objects for SourceDrawer."""
    if not raw_text:
        return []
    pages: dict[int, list[str]] = {}
    current_page = 1
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^\[Page\s+(\d+)\]$", line, re.IGNORECASE)
        if m:
            current_page = int(m.group(1))
            pages.setdefault(current_page, [])
            continue
        pages.setdefault(current_page, []).append(line)
    return [{"page": p, "lines": pages[p]} for p in sorted(pages) if pages[p]]


@app.get("/report/{report_id}/sources")
def get_report_sources(report_id: str, request: Request):
    if report_id not in REPORT_CONTEXTS:
        session_data = get_session(report_id)
        if session_data:
            REPORT_CONTEXTS[report_id] = session_data
        else:
            return JSONResponse({"error": "Not found"}, status_code=404)

    context = REPORT_CONTEXTS[report_id]
    if not _can_access_report(context, _get_optional_user(request)):
        return JSONResponse({"error": "Access denied"}, status_code=403)

    pages = _parse_raw_text_pages(context.get("raw_text") or "")
    return JSONResponse(
        {
            "reportId": report_id,
            "filename": context.get("filename") or "Medical Report",
            "pages": pages,
        },
        status_code=200,
    )


# --- API Endpoints ---
@app.post("/upload")
async def upload_file(
    request: Request,
    background_tasks: BackgroundTasks,
    file: Optional[UploadFile] = File(None),
    language: str = Form("en"),
    redactPii: bool = Form(False),
    localOnly: bool = Form(False),
):
    user = _get_optional_user(request)
    user_id = user["id"] if user else None
    if file is None:
        return JSONResponse({"error": "No file part"}, status_code=400)

    if not file.filename:
        return JSONResponse({"error": "No selected file"}, status_code=400)

    if not allowed_file(file.filename):
        return JSONResponse({"error": "Allowed file types: PDF, PNG, JPG, WEBP, DCM"}, status_code=400)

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
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    filepath = os.path.join(Config.UPLOAD_FOLDER, filename)

    with open(filepath, "wb") as f:
        f.write(contents)

    privacy_mode = "local_only" if localOnly else ("redacted" if redactPii else "standard")

    REPORT_CONTEXTS[report_id] = {
        "ready": False,
        "status": "Initializing...",
        "user_id": user_id,
        "filename": file.filename,
        "privacy_mode": privacy_mode,
    }

    logger.info(f"Starting background processing for report {report_id} (privacy={privacy_mode})")
    background_tasks.add_task(
        process_report_async,
        report_id,
        filepath,
        language,
        redact_pii=redactPii,
        local_only=localOnly,
    )

    return JSONResponse(
        {
            "reportId": report_id,
            "status": "Initializing...",
        },
        status_code=200,
    )


@app.get("/status/{report_id}")
def get_status(report_id: str, request: Request):
    if report_id not in REPORT_CONTEXTS:
        session_data = get_session(report_id)
        if session_data:
            REPORT_CONTEXTS[report_id] = session_data
        else:
            return JSONResponse({"error": "Not found"}, status_code=404)

    context = REPORT_CONTEXTS[report_id]
    if not _can_access_report(context, _get_optional_user(request)):
        return JSONResponse({"error": "Access denied"}, status_code=403)
    return JSONResponse(
        {
            "ready": context.get("ready", False),
            "status": context.get("status", "Processing..."),
        },
        status_code=200,
    )


@app.get("/report/{report_id}")
def get_report(report_id: str, request: Request):
    if report_id not in REPORT_CONTEXTS:
        session_data = get_session(report_id)
        if session_data:
            REPORT_CONTEXTS[report_id] = session_data
        else:
            return JSONResponse({"error": "Not found"}, status_code=404)

    context = REPORT_CONTEXTS[report_id]
    if not _can_access_report(context, _get_optional_user(request)):
        return JSONResponse({"error": "Access denied"}, status_code=403)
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
            "privacyMode": context.get("privacy_mode", "standard"),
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
                    user_id=ctx.get("user_id"),
                    filename=ctx.get("filename"),
                )
            logger.info(f"Background PageIndex complete for {report_id}: {pi_doc_id}")
    except Exception as e:
        logger.error(f"Background PageIndex error for {report_id}: {e}")
    finally:
        if not Config.KEEP_UPLOADS and filepath and os.path.exists(filepath):
            try:
                os.remove(filepath)
                logger.info(f"Auto-purged temporary upload for {report_id}")
            except OSError as rm_err:
                logger.warning(f"Failed to remove temporary upload {filepath}: {rm_err}")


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

    # Recover truncated JSON by closing open strings/brackets or stepping back to last valid boundary
    start = cleaned.find("{")
    if start != -1:
        fragment = cleaned[start:]
        # First try closing an unclosed string + open brackets/braces directly
        for suffix in ('"', ''):
            candidate = fragment + suffix
            open_brackets = candidate.count("[") - candidate.count("]")
            open_braces = candidate.count("{") - candidate.count("}")
            repaired = candidate + ("]" * max(0, open_brackets)) + ("}" * max(0, open_braces))
            try:
                parsed = json.loads(repaired)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass

        # Step backwards across commas/braces to salvage complete fields
        pos = len(fragment)
        for _ in range(12):
            cut = max(fragment.rfind("},", 0, pos), fragment.rfind(",", 0, pos))
            if cut <= 0:
                break
            candidate = fragment[: cut + (1 if fragment[cut : cut + 2] == "}," else 0)]
            open_brackets = candidate.count("[") - candidate.count("]")
            open_braces = candidate.count("{") - candidate.count("}")
            repaired = candidate + ("]" * max(0, open_brackets)) + ("}" * max(0, open_braces))
            try:
                parsed = json.loads(repaired)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pos = cut

        # Regex salvage so raw JSON never leaks into narrative_summary
        salvaged: dict = {}
        ns_match = re.search(r'"narrative_summary"\s*:\s*"([^"]*)', fragment)
        if ns_match and ns_match.group(1).strip():
            salvaged["narrative_summary"] = ns_match.group(1).strip()
        metrics = []
        for m_obj in re.finditer(r'\{[^{}]*"label"\s*:[^{}]*\}', fragment):
            try:
                item = json.loads(m_obj.group(0))
                if isinstance(item, dict) and item.get("label"):
                    metrics.append(item)
            except Exception:
                pass
        if metrics:
            salvaged["clinical_metrics"] = metrics
        if salvaged:
            return salvaged

    # Last-resort plain-text fallback so report never fails
    return {"narrative_summary": cleaned[:600] if cleaned else "Report processed."}


def process_report_async(
    report_id: str,
    filepath: str,
    language: str,
    redact_pii: bool = False,
    local_only: bool = False,
):
    try:
        ext = os.path.splitext(filepath)[1].lower()
        summary_data = None
        raw_text = ""
        privacy_mode = "local_only" if local_only else ("redacted" if redact_pii else "standard")

        if ext == ".dcm":
            REPORT_CONTEXTS[report_id]["status"] = "Reading DICOM scan..."
            png_bytes, slice_urls, dicom_meta = convert_dicom_series(filepath)
            if slice_urls:
                dicom_meta["slices"] = slice_urls
            REPORT_CONTEXTS[report_id]["status"] = "Analyzing medical imaging..."
            summary_data, raw_text = analyze_medical_imaging(
                png_bytes,
                mime_type="image/png",
                language=language,
                dicom_meta=dicom_meta,
                local_only=local_only,
                redact_pii=redact_pii,
            )
            if not Config.KEEP_UPLOADS and os.path.exists(filepath):
                try:
                    os.remove(filepath)
                except OSError:
                    pass
        elif ext in (".png", ".jpg", ".jpeg", ".webp"):
            REPORT_CONTEXTS[report_id]["status"] = "Scanning uploaded image..."
            with open(filepath, "rb") as f:
                img_bytes = f.read()
            mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
            quick_ocr = _extract_text_via_rapidocr([(1, img_bytes, mime)])
            if classify_image_input(quick_ocr) == "imaging_scan":
                REPORT_CONTEXTS[report_id]["status"] = "Analyzing medical imaging..."
                summary_data, raw_text = analyze_medical_imaging(
                    img_bytes,
                    mime_type=mime,
                    language=language,
                    local_only=local_only,
                    redact_pii=redact_pii,
                )
                if not Config.KEEP_UPLOADS and os.path.exists(filepath):
                    try:
                        os.remove(filepath)
                    except OSError:
                        pass

        if summary_data is None:
            REPORT_CONTEXTS[report_id]["status"] = "Extracting text..."
            raw_text = extract_text_from_pdf(filepath, local_only=local_only)
            if redact_pii or local_only:
                raw_text, _ = redact_medical_pii(raw_text) if redact_pii else (raw_text, {})

            # Start PageIndex indexing in parallel ONLY when cloud indexing is allowed
            if ext == ".pdf" and not local_only and not redact_pii:
                REPORT_CONTEXTS[report_id]["status"] = "Indexing report..."
                threading.Thread(
                    target=_index_report_background,
                    args=(report_id, filepath),
                    daemon=True,
                ).start()
            elif not Config.KEEP_UPLOADS and os.path.exists(filepath):
                try:
                    os.remove(filepath)
                except OSError:
                    pass

            REPORT_CONTEXTS[report_id]["status"] = "Analyzing biomarkers..."
            summary_raw = simplify_medical_report(raw_text, language=language, local_only=local_only)
            summary_data = _safe_parse_summary_json(summary_raw)
            summary_data = normalize_summary_payload(
                summary_data,
                raw_text,
                language=language,
                redact_pii=redact_pii,
            )

        pi_doc_id = REPORT_CONTEXTS[report_id].get("pi_doc_id")
        owner_id = REPORT_CONTEXTS[report_id].get("user_id")
        orig_filename = REPORT_CONTEXTS[report_id].get("filename")

        # Mark ready immediately so dashboard opens without waiting for TTS
        REPORT_CONTEXTS[report_id].update(
            {
                "ready": True,
                "status": "Complete",
                "raw_text": raw_text,
                "summary_data": summary_data,
                "language": language,
                "pi_doc_id": pi_doc_id,
                "audio_url": None,
                "user_id": owner_id,
                "filename": orig_filename,
                "privacy_mode": privacy_mode,
                "translations": {language: summary_data},
            }
        )
        save_session(
            report_id,
            summary_data,
            language,
            pi_doc_id=pi_doc_id,
            audio_url=None,
            raw_text=raw_text,
            user_id=owner_id,
            filename=orig_filename,
            privacy_mode=privacy_mode,
        )

        # Synthesize Murf summary voice asynchronously (skip in local_only privacy mode)
        def _bg_summary_voice():
            if local_only:
                return
            try:
                voice_text = summary_data.get("narrative_summary", "")
                if not voice_text:
                    return
                voice_result = generate_voice_summary(voice_text, language=language)
                bg_audio_url = voice_result.get("audioUrl")
                if bg_audio_url and report_id in REPORT_CONTEXTS:
                    REPORT_CONTEXTS[report_id]["audio_url"] = bg_audio_url
                    save_session(
                        report_id,
                        summary_data,
                        language,
                        pi_doc_id=REPORT_CONTEXTS[report_id].get("pi_doc_id"),
                        audio_url=bg_audio_url,
                        raw_text=raw_text,
                        user_id=owner_id,
                        filename=orig_filename,
                        privacy_mode=privacy_mode,
                    )
            except Exception as voice_err:
                logger.warning(f"Background summary voice skipped for {report_id}: {voice_err}")

        threading.Thread(target=_bg_summary_voice, daemon=True).start()
        logger.info(f"Background process complete for {report_id}")

    except Exception as e:
        logger.error(f"Background process failed for {report_id}: {e}")
        REPORT_CONTEXTS[report_id]["status"] = f"Error: {e}"


@app.delete("/report/{report_id}")
def delete_report(report_id: str, request: Request):
    """Permanently delete a report session, cached entries, and any uploaded PDF."""
    existing_ctx = REPORT_CONTEXTS.get(report_id) or get_session(report_id)
    if existing_ctx and not _can_access_report(existing_ctx, _get_optional_user(request)):
        return JSONResponse({"error": "Access denied"}, status_code=403)
    removed_ctx = REPORT_CONTEXTS.pop(report_id, None)
    db_deleted = delete_session(report_id)

    # Clean up any matching PDF in uploads/
    if os.path.isdir(Config.UPLOAD_FOLDER):
        for fname in os.listdir(Config.UPLOAD_FOLDER):
            if fname.startswith(f"{report_id}_"):
                try:
                    os.remove(os.path.join(Config.UPLOAD_FOLDER, fname))
                except OSError:
                    pass

    if not removed_ctx and not db_deleted:
        return JSONResponse({"error": "Report not found"}, status_code=404)

    return {"status": "deleted", "reportId": report_id}


def _consume_ask_rate_limit(report_id: str, question: str) -> tuple[bool, dict]:
    """Thread-safe sliding-window rate check for follow-up Q&A endpoints."""
    current_time = time()
    q_hash = hashlib.md5(f"{report_id}:{question}".encode()).hexdigest()[:8]
    window = RATE_LIMIT_CONFIG["per_report"]["window"]

    with RATE_LIMIT_LOCK:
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

        if report_count < RATE_LIMIT_CONFIG["per_report"]["max"] and global_count < RATE_LIMIT_CONFIG["global"]["max"]:
            RATE_LIMIT_STATE["report_asks"].setdefault(report_id, []).append((current_time, q_hash))
            RATE_LIMIT_STATE["global_asks"].append((current_time, q_hash))
            return True, {
                "allowed": True,
                "remaining_report": RATE_LIMIT_CONFIG["per_report"]["max"] - report_count - 1,
                "remaining_global": RATE_LIMIT_CONFIG["global"]["max"] - global_count - 1,
            }

        report_requests = RATE_LIMIT_STATE["report_asks"].get(report_id, [])
        first_request_time = report_requests[0][0] if report_requests else current_time
        retry_after = max(1, int(window - (current_time - first_request_time)))
        return False, {
            "allowed": False,
            "reason": "rate_limited",
            "report_remaining": 0,
            "global_remaining": max(0, RATE_LIMIT_CONFIG["global"]["max"] - global_count),
            "retry_after": retry_after,
            "error": f"Rate limit reached. Please wait {retry_after}s before asking again.",
        }


@app.post("/ask-followup")
def ask_followup(request: Request, payload: FollowupRequest = Body(default_factory=FollowupRequest)):
    try:
        report_id = payload.reportId
        question = (payload.question or "").strip()
        language = payload.language or "en"

        if not report_id:
            return JSONResponse({"error": "Report ID required"}, status_code=400)

        allowed, limit_info = _consume_ask_rate_limit(report_id, question)
        if not allowed:
            return JSONResponse(limit_info, status_code=429)

        if report_id not in REPORT_CONTEXTS:
            session_data = get_session(report_id)
            if session_data:
                REPORT_CONTEXTS[report_id] = session_data
            else:
                return JSONResponse({"error": "Context not found. Re-upload."}, status_code=404)

        report_context = REPORT_CONTEXTS[report_id]
        if not _can_access_report(report_context, _get_optional_user(request)):
            return JSONResponse({"error": "Access denied"}, status_code=403)
        pi_doc_id = report_context.get("pi_doc_id")
        raw_text = report_context.get("raw_text", "")
        session_local_only = report_context.get("privacy_mode") == "local_only"
        use_local_only = bool(payload.localOnly) if payload.localOnly is not None else session_local_only

        answer_text, evidence = answer_followup_question(
            report_id=report_id,
            question=question,
            language=language,
            pi_doc_id=pi_doc_id,
            kb_data=kb_data,
            raw_text=raw_text,
            summary_data=report_context.get("summary_data"),
            return_evidence=True,
            local_only=use_local_only,
        )
        voice_result = (
            generate_voice_audio(answer_text, language=language)
            if payload.includeVoice and not use_local_only
            else {"audioUrl": None, "error": None}
        )

        return JSONResponse(
            {
                "answer": answer_text,
                "audioUrl": voice_result.get("audioUrl"),
                "voiceError": voice_result.get("error"),
                "evidence": evidence,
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

    allowed, info = _consume_ask_rate_limit(report_id, question)
    return JSONResponse(info, status_code=200 if allowed else 429)


class DemoReportRequest(BaseModel):
    language: str = "en"


class TranslateReportRequest(BaseModel):
    reportId: str
    language: str = "en"


def _build_demo_raw_text() -> str:
    return (
        "[Page 1]\n"
        "Medilo Diagnostics Centre | Lab Report #MDL-2026-418 | Date: 11 Dec 2026\n"
        "Patient Name: Ramesh Sharma | Age: 67 Yrs | Gender: Male\n"
        "HbA1c (Glycated Hemoglobin) | 7.2 % | Normal: 4.0 - 5.6 % | Diabetic: > 6.5%\n"
        "Fasting Blood Sugar (FBS) | 118 mg/dL | Normal: 70 - 100 mg/dL\n"
        "Hemoglobin (Hb) | 14.2 g/dL | Normal: 13.5 - 17.5 g/dL\n\n"
        "[Page 2]\n"
        "Lipid Profile & Thyroid Panel\n"
        "LDL Cholesterol | 146 mg/dL | Optimal: < 100 mg/dL\n"
        "HDL Cholesterol | 48 mg/dL | Desirable: > 40 mg/dL\n"
        "TSH (Thyroid Stimulating Hormone) | 2.8 mIU/L | Normal: 0.4 - 4.0 mIU/L\n"
        "Vitamin D (25-OH) | 22 ng/mL | Sufficient: 30 - 100 ng/mL\n"
    )


def _build_demo_summary(language: str, sample_raw_text: str) -> dict:
    is_hi = language == "hi"
    raw_summary = {
        "patient_info": {
            "name": "Ramesh Sharma",
            "age": "67 Yrs",
            "gender": "Male",
            "centre": "Medilo Diagnostics Centre",
            "date": "11 Dec 2026",
            "report_no": "MDL-2026-418",
        },
        "narrative_summary": (
            "रमेश जी, आपकी रिपोर्ट में हीमोग्लोबिन और थायरॉइड (TSH) बिल्कुल सामान्य हैं। "
            "HbA1c (7.2%) और LDL कोलेस्ट्रॉल (146 mg/dL) थोड़े बढ़े हुए हैं, जिन पर डॉक्टर से सलाह लेना उपयोगी रहेगा।"
            if is_hi
            else "Ramesh, your Hemoglobin (14.2 g/dL) and Thyroid TSH (2.8 mIU/L) are healthy and within range. "
            "Your 3-month blood sugar (HbA1c at 7.2%) and LDL cholesterol (146 mg/dL) are elevated and deserve a calm follow-up with your doctor."
        ),
        "clinical_metrics": [
            {
                "label": "HbA1c",
                "status": "red",
                "value_badge": "7.2 %",
                "description": (
                    "पिछले 3 महीनों की औसत शुगर थोड़ी अधिक है।"
                    if is_hi
                    else "Your 3-month average blood sugar is above the normal 4.0–5.6% range."
                ),
            },
            {
                "label": "LDL Cholesterol",
                "status": "yellow",
                "value_badge": "146 mg/dL",
                "description": (
                    "बैड कोलेस्ट्रॉल सीमा से ऊपर है; हरी सब्जियां और हल्की सैर मदद करेगी।"
                    if is_hi
                    else "Borderline-elevated cholesterol; adding leafy greens and daily walks helps lower it."
                ),
            },
            {
                "label": "Fasting Blood Sugar",
                "status": "yellow",
                "value_badge": "118 mg/dL",
                "description": (
                    "खाली पेट शुगर हल्की बढ़ी हुई (प्री-डायबिटिक सीमा) है।"
                    if is_hi
                    else "Slightly above the 70–100 mg/dL fasting baseline."
                ),
            },
            {
                "label": "Hemoglobin",
                "status": "green",
                "value_badge": "14.2 g/dL",
                "description": (
                    "खून की ताकत और ऑक्सीजन क्षमता बिल्कुल सामान्य है।"
                    if is_hi
                    else "Healthy oxygen-carrying blood strength for your age."
                ),
            },
            {
                "label": "TSH",
                "status": "green",
                "value_badge": "2.8 mIU/L",
                "description": (
                    "थायरॉइड स्तर सामान्य और संतुलित है।"
                    if is_hi
                    else "Thyroid hormone balance is steady and normal."
                ),
            },
            {
                "label": "Vitamin D",
                "status": "yellow",
                "value_badge": "22 ng/mL",
                "description": (
                    "विटामिन डी थोड़ा कम है; सुबह की हल्की धूप फायदेमंद रहेगी।"
                    if is_hi
                    else "Mildly insufficient; morning sunlight or a doctor-guided supplement can help."
                ),
            },
        ],
        "urgent_action": {
            "title": "डॉक्टर से शुगर और कोलेस्ट्रॉल पर बात करें" if is_hi else "Review HbA1c & LDL with your doctor",
            "description": (
                "अपनी अगली विजिट में HbA1c (7.2%) और LDL (146 mg/dL) साझा करें।"
                if is_hi
                else "Share your HbA1c (7.2%) and LDL (146 mg/dL) at your next routine checkup for tailored diet or medication guidance."
            ),
        },
        "ai_insight": (
            "HbA1c (7.2%) मुख्य बिंदु है जिस पर ध्यान देना चाहिए।"
            if is_hi
            else "HbA1c at 7.2% is the primary marker to address alongside borderline LDL cholesterol."
        ),
        "key_focus": (
            "भोजन के बाद 15 मिनट की सैर शुरू करें और डॉक्टर से मिलें।"
            if is_hi
            else "Schedule a routine doctor review and aim for a gentle 15-minute walk after meals."
        ),
    }
    return normalize_summary_payload(raw_summary, sample_raw_text, language=language)


@app.post("/demo-report")
def create_demo_report(request: Request, payload: DemoReportRequest = Body(default_factory=DemoReportRequest)):
    """Seed a realistic multi-page sample lab report for instant live exploration."""
    user = _get_optional_user(request)
    user_id = user["id"] if user else None
    language = payload.language if payload.language in Config.LANGUAGE_CONFIG else "en"
    report_id = f"demo-{uuid.uuid4().hex[:8]}"
    sample_raw_text = _build_demo_raw_text()
    summary_data = _build_demo_summary(language, sample_raw_text)

    REPORT_CONTEXTS[report_id] = {
        "ready": True,
        "status": "Complete",
        "raw_text": sample_raw_text,
        "summary_data": summary_data,
        "language": language,
        "pi_doc_id": None,
        "audio_url": None,
        "user_id": user_id,
        "filename": "Sample_Clinical_Report.pdf",
        "translations": {language: summary_data},
    }
    save_session(
        report_id,
        summary_data,
        language,
        pi_doc_id=None,
        audio_url=None,
        raw_text=sample_raw_text,
        user_id=user_id,
        filename="Sample_Clinical_Report.pdf",
    )

    return JSONResponse(
        {
            "reportId": report_id,
            "ready": True,
            "status": "Complete",
            "data": summary_data,
            "audioUrl": None,
            "language": language,
        },
        status_code=200,
    )


@app.post("/translate-report")
def translate_report(request: Request, payload: TranslateReportRequest = Body(...)):
    """Translate an existing report summary between English and Hindi with caching."""
    report_id = payload.reportId
    target_lang = payload.language if payload.language in Config.LANGUAGE_CONFIG else "en"

    if report_id not in REPORT_CONTEXTS:
        session_data = get_session(report_id)
        if session_data:
            REPORT_CONTEXTS[report_id] = session_data
        else:
            return JSONResponse({"error": "Report not found"}, status_code=404)

    ctx = REPORT_CONTEXTS[report_id]
    if not _can_access_report(ctx, _get_optional_user(request)):
        return JSONResponse({"error": "Access denied"}, status_code=403)
    orig_summary = ctx.get("summary_data") or {}
    orig_lang = ctx.get("language", "en")
    translations = ctx.setdefault("translations", {})

    if target_lang in translations:
        translated_data = translations[target_lang]
    elif report_id.startswith("demo-"):
        translated_data = _build_demo_summary(target_lang, ctx.get("raw_text") or _build_demo_raw_text())
        translations[target_lang] = translated_data
    else:
        use_local_only = ctx.get("privacy_mode") == "local_only"
        translated_data = translate_summary_payload(orig_summary, target_lang, local_only=use_local_only)
        # Only cache if translation actually changed the narrative when switching languages
        if target_lang == orig_lang or translated_data.get("narrative_summary") != orig_summary.get("narrative_summary"):
            translations[target_lang] = translated_data

    return JSONResponse(
        {
            "reportId": report_id,
            "ready": True,
            "data": translated_data,
            "audioUrl": None,
            "language": target_lang,
            "privacyMode": ctx.get("privacy_mode", "standard"),
        },
        status_code=200,
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5055))
    logger.info(f"Medilo Aurora FastAPI Server Starting on Port {port}...")
    logger.info("API Rate Limiting enabled - 10 questions/minute per report")
    uvicorn.run("app:app", host="127.0.0.1", port=port, reload=True)
