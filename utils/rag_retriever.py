"""
Lightweight, page- and table-aware chunked retriever for Medilo.

Replaces blind prefix truncation (raw_text[:MAX_INPUT_CHARS]) with
section-preserving chunking and lexical + biomarker-alias scoring so
multi-page lab reports remain searchable even under tight local LLM
context limits.
"""
import math
import re
from collections import Counter

_PAGE_SPLIT_RE = re.compile(r"(?=\[Page\s+\d+\])", re.IGNORECASE)
_PAGE_HEADER_RE = re.compile(r"^\[Page\s+(\d+)\]\s*", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F]+(?:\.[0-9]+)?")

_STOPWORDS = frozenset({
    "the", "is", "are", "was", "were", "am", "be", "been", "being",
    "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "as", "it", "its", "this", "that",
    "what", "which", "who", "how", "why", "when", "where", "can",
    "could", "should", "would", "do", "does", "did", "have", "has",
    "had", "my", "me", "i", "you", "your", "about", "tell", "explain",
    "mean", "means", "report", "result", "results", "value", "values",
    "level", "levels", "normal", "high", "low", "please", "doctor",
})


def tokenize(text: str) -> list[str]:
    """Extract lowercase alphanumeric/Devanagari tokens, filtering common stopwords."""
    if not text:
        return []
    return [
        tok.lower()
        for tok in _TOKEN_RE.findall(text)
        if len(tok) > 1 and tok.lower() not in _STOPWORDS
    ]


def _split_into_page_sections(raw_text: str) -> list[tuple[int, str]]:
    """Split raw_text into (page_num, body) tuples using [Page N] markers."""
    text = (raw_text or "").strip()
    if not text:
        return []

    parts = [p.strip() for p in _PAGE_SPLIT_RE.split(text) if p.strip()]
    sections: list[tuple[int, str]] = []
    for idx, part in enumerate(parts, start=1):
        match = _PAGE_HEADER_RE.match(part)
        if match:
            page_num = int(match.group(1))
            body = part[match.end():].strip()
        else:
            page_num = idx
            body = part
        if body:
            sections.append((page_num, body))
    return sections


def chunk_report_text(
    raw_text: str,
    chunk_size: int = 700,
    overlap_lines: int = 2,
) -> list[dict]:
    """
    Split a medical report into line-aligned, page-aware chunks.
    Keeps individual lab rows intact so metric names stay paired with values.
    """
    sections = _split_into_page_sections(raw_text)
    chunks: list[dict] = []

    for page_num, body in sections:
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        if not lines:
            continue

        start = 0
        while start < len(lines):
            buf: list[str] = []
            buf_len = 0
            end = start

            while end < len(lines):
                line = lines[end]
                # Always take at least one line even if it exceeds chunk_size
                if buf and buf_len + len(line) + 1 > chunk_size:
                    break
                buf.append(line)
                buf_len += len(line) + 1
                end += 1

            chunk_body = "\n".join(buf)
            chunks.append({
                "page": page_num,
                "index": len(chunks),
                "text": f"[Page {page_num}]\n{chunk_body}",
            })

            if end >= len(lines):
                break
            next_start = max(start + 1, end - overlap_lines)
            start = next_start

    return chunks


def _expand_query_tokens(question: str, kb_data: list | None) -> tuple[list[str], set[str]]:
    """
    Tokenize the user question and expand with matched biomarker names/aliases
    so queries like 'bad cholesterol' also match 'LDL' in the lab table.
    """
    base_tokens = tokenize(question)
    boost_terms: set[str] = set()
    q_lower = (question or "").lower()

    if kb_data:
        for entry in kb_data:
            marker = (entry.get("marker") or "").lower()
            aliases = [a.lower() for a in entry.get("aliases", []) if a]
            emb_tokens = set(tokenize(entry.get("embedding_text", "")))
            plain_tokens = set(tokenize(entry.get("plain_english", "")))

            direct_hit = (marker and marker in q_lower) or any(a in q_lower for a in aliases)
            semantic_overlap = len(set(base_tokens) & (emb_tokens | plain_tokens)) >= 2

            if direct_hit or semantic_overlap:
                if marker:
                    boost_terms.update(tokenize(marker))
                for alias in aliases:
                    boost_terms.update(tokenize(alias))

    return base_tokens, boost_terms


def retrieve_relevant_chunks_with_sources(
    raw_text: str,
    question: str,
    kb_data: list | None = None,
    max_chars: int = 10000,
    chunk_size: int = 700,
) -> tuple[str, list[dict]]:
    """
    Retrieve the most relevant report chunks for a question up to max_chars,
    returning both the packed context string and structured page/snippet sources.
    """
    text = (raw_text or "").strip()
    if not text:
        return "", []

    chunks = chunk_report_text(text, chunk_size=chunk_size)
    if not chunks:
        snippet = text[:140] + ("..." if len(text) > 140 else "")
        return text[:max_chars], [{"page": 1, "snippet": snippet, "score": 1.0}]

    if len(text) <= max_chars:
        sources = []
        for ch in chunks[:4]:
            body = _PAGE_HEADER_RE.sub("", ch["text"]).strip()
            first_line = body.splitlines()[0] if body else ""
            snippet = (first_line[:137] + "...") if len(first_line) > 140 else first_line
            if snippet:
                sources.append({"page": ch["page"], "snippet": snippet, "score": 1.0})
        return text, sources

    base_tokens, boost_terms = _expand_query_tokens(question, kb_data)
    query_terms = set(base_tokens) | boost_terms

    # Document frequency across chunks for IDF weighting
    doc_freq: Counter[str] = Counter()
    chunk_tokens_list: list[Counter[str]] = []
    for ch in chunks:
        toks = Counter(tokenize(ch["text"]))
        chunk_tokens_list.append(toks)
        for term in toks:
            doc_freq[term] += 1

    n_docs = len(chunks)
    scored: list[tuple[float, int]] = []
    for idx, ch in enumerate(chunks):
        tok_counts = chunk_tokens_list[idx]
        score = 0.0
        for term in query_terms:
            tf = tok_counts.get(term, 0)
            if tf > 0:
                idf = math.log((n_docs + 1) / (doc_freq[term] + 0.5)) + 1.0
                weight = 2.0 if term in base_tokens else 1.3
                score += weight * (1.0 + math.log(tf)) * idf

        # Slight bonus for chunks containing numeric lab values/units
        if re.search(r"\d+(?:\.\d+)?\s*(?:mg/dL|g/dL|%|U/L|IU/L|mmol/L|mIU/L|ng/mL|pg/mL)", ch["text"], re.IGNORECASE):
            score += 0.35

        scored.append((score, idx))

    # Always reserve Chunk 0 (Page 1 header/patient info) if it fits
    selected_indices: set[int] = {0}
    used_chars = len(chunks[0]["text"])
    score_map: dict[int, float] = {idx: s for s, idx in scored}

    for score, idx in sorted(scored, key=lambda x: (-x[0], x[1])):
        if idx in selected_indices:
            continue
        chunk_len = len(chunks[idx]["text"]) + 2
        if used_chars + chunk_len <= max_chars:
            selected_indices.add(idx)
            used_chars += chunk_len

    ordered_indices = sorted(selected_indices)
    ordered = [chunks[i]["text"] for i in ordered_indices]
    joined = "\n\n".join(ordered)[:max_chars]

    evidence_indices = sorted(ordered_indices, key=lambda i: (-score_map.get(i, 0.0), i))[:3]
    sources = []
    for i in evidence_indices:
        ch = chunks[i]
        body = _PAGE_HEADER_RE.sub("", ch["text"]).strip()
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        best_line = lines[0] if lines else ""
        if query_terms and lines:
            best_line = max(
                lines,
                key=lambda ln: len(set(tokenize(ln)) & query_terms),
            )
        snippet = (best_line[:137] + "...") if len(best_line) > 140 else best_line
        if snippet:
            sources.append({
                "page": ch["page"],
                "snippet": snippet,
                "score": round(score_map.get(i, 0.0), 2),
            })

    return joined, sources


def retrieve_relevant_chunks(
    raw_text: str,
    question: str,
    kb_data: list | None = None,
    max_chars: int = 10000,
    chunk_size: int = 700,
) -> str:
    """Backward-compatible wrapper returning only the packed context string."""
    context, _ = retrieve_relevant_chunks_with_sources(
        raw_text, question, kb_data=kb_data, max_chars=max_chars, chunk_size=chunk_size
    )
    return context
