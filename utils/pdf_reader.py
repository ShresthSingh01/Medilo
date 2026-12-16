import base64
import io
import logging
import os
import threading
import fitz  # PyMuPDF
import httpx

from config import Config

logger = logging.getLogger("Medilo.PDFReader")

MIN_SELECTABLE_ALNUM_CHARS = 80
MIN_PAGE_ALNUM_CHARS = 40
MAX_OCR_PAGES = 5
MAX_EXTRACTED_CHARS = 15000

_IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

_RAPID_OCR = None
_RAPID_OCR_LOCK = threading.Lock()


def _get_rapid_ocr():
    """Lazily initialize RapidOCR (ONNX Runtime) singleton for offline local OCR."""
    global _RAPID_OCR
    if _RAPID_OCR is not None:
        return _RAPID_OCR
    with _RAPID_OCR_LOCK:
        if _RAPID_OCR is not None:
            return _RAPID_OCR
        try:
            from rapidocr_onnxruntime import RapidOCR

            _RAPID_OCR = RapidOCR()
            return _RAPID_OCR
        except Exception as exc:
            logger.warning(f"RapidOCR unavailable: {exc}")
            return None


def _format_line_blocks(blocks: list) -> str:
    """Sort blocks left-to-right on a line and insert '|' for wide column gaps."""
    blocks.sort(key=lambda b: b[0])
    parts = []
    for idx, block in enumerate(blocks):
        text_part = block[4].strip()
        if idx > 0:
            gap = block[0] - blocks[idx - 1][2]
            if gap > 20:
                parts.append("|")
        parts.append(text_part)
    return " ".join(parts)


def _extract_page_text_blocks(page) -> str:
    """Extract layout-aware text lines from a single PyMuPDF page."""
    blocks = [list(b) for b in page.get_text("blocks") if b[4].strip()]
    if not blocks:
        return ""

    blocks.sort(key=lambda b: b[1])
    lines = []
    current_line = [blocks[0]]

    for block in blocks[1:]:
        if abs(block[1] - current_line[-1][1]) < 5:
            current_line.append(block)
        else:
            lines.append(_format_line_blocks(current_line))
            current_line = [block]

    lines.append(_format_line_blocks(current_line))
    return "\n".join(lines)


def _extract_text_via_gemini_vision(page_images: list[tuple[int, bytes, str]]) -> str:
    """Use Gemini Vision REST API via httpx to transcribe scanned lab report pages/images."""
    api_key = (Config.GEMINI_API_KEY or "").strip()
    if not api_key or api_key.startswith("your_"):
        return ""

    try:
        from utils.rate_limiter import acquire_api_slot

        allowed, _ = acquire_api_slot("gemini")
        if not allowed:
            logger.warning("Gemini rate limit reached during OCR fallback.")
            return ""
    except Exception:
        pass

    parts: list[dict] = [
        {
            "text": (
                "Transcribe all text, patient info, and lab biomarker tables from these scanned medical report pages. "
                "Prefix each page with [Page N] and separate table columns with ' | '. Return plain text only."
            )
        }
    ]
    for page_num, img_bytes, mime_type in page_images:
        parts.append({"text": f"Image for Page {page_num}:"})
        parts.append(
            {
                "inlineData": {
                    "mimeType": mime_type or "image/png",
                    "data": base64.b64encode(img_bytes).decode("ascii"),
                }
            }
        )

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"maxOutputTokens": 4096, "temperature": 0.1},
    }

    candidates = []
    for m in (Config.GEMINI_MODEL, Config.GEMINI_FALLBACK_MODEL):
        if m and m not in candidates:
            candidates.append(m)

    for candidate_model in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent?key={api_key}"
        try:
            resp = httpx.post(url, json=payload, timeout=25.0)
            if resp.status_code == 200:
                data = resp.json()
                out_parts = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [])
                )
                text = "".join(p.get("text", "") for p in out_parts if isinstance(p, dict)).strip()
                if text:
                    return text
            else:
                logger.warning(f"Gemini Vision OCR ({candidate_model}) returned HTTP {resp.status_code}")
        except Exception as exc:
            logger.warning(f"Gemini Vision OCR ({candidate_model}) failed: {exc}")

    return ""


def _extract_text_via_rapidocr(page_images: list[tuple[int, bytes, str]]) -> str:
    """Offline local OCR fallback using rapidocr-onnxruntime."""
    ocr = _get_rapid_ocr()
    if ocr is None:
        return ""

    pages_out = []
    for page_num, img_bytes, _ in page_images:
        try:
            result, _ = ocr(img_bytes)
            if not result:
                continue
            lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
            if lines:
                pages_out.append(f"[Page {page_num}]\n" + "\n".join(lines))
        except Exception as exc:
            logger.warning(f"RapidOCR failed on page {page_num}: {exc}")
    return "\n\n".join(pages_out).strip()


def _extract_text_via_pytesseract(page_images: list[tuple[int, bytes, str]]) -> str:
    """Local OCR fallback using pytesseract + Pillow if installed."""
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return ""

    pages_out = []
    for page_num, png_bytes, _ in page_images:
        try:
            img = Image.open(io.BytesIO(png_bytes))
            ocr_text = pytesseract.image_to_string(img).strip()
            if ocr_text:
                pages_out.append(f"[Page {page_num}]\n{ocr_text}")
        except Exception as exc:
            logger.warning(f"pytesseract failed on page {page_num}: {exc}")
    return "\n\n".join(pages_out).strip()


def _run_ocr_pipeline(page_images: list[tuple[int, bytes, str]], local_only: bool = False) -> str:
    """Run Gemini Vision OCR first (unless local_only=True), then local RapidOCR, then pytesseract."""
    if not page_images:
        return ""

    if not local_only:
        vision_text = _extract_text_via_gemini_vision(page_images)
        if vision_text:
            return vision_text

    rapid_text = _extract_text_via_rapidocr(page_images)
    if rapid_text:
        return rapid_text

    return _extract_text_via_pytesseract(page_images)


def _extract_text_via_ocr(doc, page_nums: list[int] | None = None, local_only: bool = False) -> str:
    """Render PDF pages to PNG and run Vision/Local OCR fallback for scanned PDFs."""
    page_images: list[tuple[int, bytes, str]] = []
    target_set = set(page_nums) if page_nums is not None else None
    for idx, page in enumerate(doc, start=1):
        if target_set is not None and idx not in target_set:
            continue
        if target_set is None and idx > MAX_OCR_PAGES:
            break
        if len(page_images) >= MAX_OCR_PAGES:
            break
        pix = page.get_pixmap(dpi=150)
        page_images.append((idx, pix.tobytes("png"), "image/png"))

    return _run_ocr_pipeline(page_images, local_only=local_only)


def extract_text_from_pdf(pdf_path: str, local_only: bool = False) -> str:
    """Extract layout-aware, page-marked text from a PDF or image, with Vision & local OCR."""
    if not os.path.exists(pdf_path):
        return f"Error: File {pdf_path} not found."

    ext = os.path.splitext(pdf_path)[1].lower()
    if ext in _IMAGE_MIME_TYPES:
        try:
            with open(pdf_path, "rb") as f:
                img_bytes = f.read()
            ocr_text = _run_ocr_pipeline([(1, img_bytes, _IMAGE_MIME_TYPES[ext])], local_only=local_only)
            if not ocr_text:
                return "Error: Image report detected, but OCR could not extract text."
            return ocr_text[:MAX_EXTRACTED_CHARS].strip()
        except Exception as exc:
            return f"Error extracting image text: {str(exc)}"

    try:
        doc = fitz.open(pdf_path)
        page_sections: dict[int, str] = {}
        sparse_pages: list[int] = []
        total_len = 0

        for idx, page in enumerate(doc, start=1):
            page_body = _extract_page_text_blocks(page)
            page_alnum = sum(1 for ch in page_body if ch.isalnum())
            if page_body and page_alnum >= MIN_PAGE_ALNUM_CHARS:
                section = f"[Page {idx}]\n{page_body}"
                page_sections[idx] = section
                total_len += len(section)
                if total_len >= MAX_EXTRACTED_CHARS:
                    break
            else:
                sparse_pages.append(idx)
                if page_body:
                    page_sections[idx] = f"[Page {idx}]\n{page_body}"

        text = "\n\n".join(page_sections[k] for k in sorted(page_sections)).strip()
        alnum_count = sum(1 for ch in text if ch.isalnum())

        if alnum_count < MIN_SELECTABLE_ALNUM_CHARS:
            logger.info("Low selectable text (%d alnum chars); running full OCR fallback.", alnum_count)
            ocr_text = _extract_text_via_ocr(doc, local_only=local_only)
            if ocr_text:
                text = ocr_text
            elif not text:
                doc.close()
                return "Error: Scanned or image-only PDF detected, but no OCR provider is available."
        elif sparse_pages:
            logger.info("Mixed PDF detected; running OCR on sparse pages: %s", sparse_pages[:MAX_OCR_PAGES])
            ocr_partial = _extract_text_via_ocr(doc, page_nums=sparse_pages[:MAX_OCR_PAGES], local_only=local_only)
            if ocr_partial:
                text = f"{text}\n\n{ocr_partial}".strip()

        doc.close()
        return text[:MAX_EXTRACTED_CHARS].strip()
    except Exception as exc:
        return f"Error extracting text: {str(exc)}"
