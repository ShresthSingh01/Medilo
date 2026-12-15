# Medilo: Comprehensive System Documentation

## 1. Introduction & Overview

Medilo (also configured as MediSpeak in the frontend) is a compassionate medical report analysis platform designed specifically with senior citizens in mind. The primary goal of the system is to take complex, clinical medical reports (PDF format), extract the data, and transform it into an easy-to-understand narrative. The system combines Advanced Reasoning RAG, multi-layered Large Language Model failovers, and intelligent Voice Synthesis to deliver a clear, accessible, and interactive experience for elderly patients.

---

## 2. Complete System Working (User Journey)

The application follows a streamlined end-to-end event-driven architecture starting from the user's browser down to backend AI pipelines.

1. **Upload Phase**: The user uploads a medical PDF report via the web interface and selects a preferred language (English or Hindi).
2. **Background Processing**: The FastAPI server creates a unique session UUID for the report and immediately schedules the heavy AI process via `BackgroundTasks`, returning a "Processing" status to the client, which enters an `analyzing.html` loading loop.
3. **Information Extraction**: `PyMuPDF` parses the raw textual data from the document.
4. **Cognitive Indexing**: The document file is submitted to the **PageIndex Cloud API**, which builds an intelligent tree structure of the clinical data.
5. **AI Summarization & Structuring**: 
   - A language model generates a structured JSON output mapped to a senior-friendly schema (Narrative Summary, Clinical Metrics, Urgent Actions) using the extracted report text, followed by source verification against `[Page N]` snippets.
   - Runs **Google Gemini** first, with automatic failover to the local **Qwen2.5-3B GGUF** model and **OpenRouter** backup models.
6. **Voice Synthesis Execution**: The extracted narrative summary is passed to the **Murf AI** Text-To-Speech (TTS) SDK to generate an MP3 audio file with local region accents (e.g., `hi-IN-rahul` or `en-IN-rohan`).
7. **Session Storage**: The entire context (JSON, extracted text, Document ID, Audio URL) is cached securely in a local SQLite database (`.session_store.db`).
8. **Interactive Dashboard View**: The patient is seamlessly redirected to the dashboard view where dynamic metric cards and Murf AI-generated audio explain the results in plain English or Hindi.
9. **Interactive Follow-up (Q&A)**: Users can ask questions about the report. In `hybrid` mode (default), the backend uses page-aware chunked retrieval + verified metrics + `biomarkers.json` over Gemini/Local Qwen/OpenRouter, automatically routing long/scanned reports or fallbacks to PageIndex Cloud (`RAG_PRIMARY_MODE=pageindex` makes PageIndex primary).

---

## 3. Core Techniques & Technical Features

### A. Multi-Layered RAG (Retrieval-Augmented Generation)
Medilo doesn't rely on a single point of failure for reading medical reports. The Question-Answering (Q&A) pipeline uses a configurable hybrid architecture (`RAG_PRIMARY_MODE=hybrid` by default, or `pageindex`):
- **Page-Aware Chunked Retrieval (`utils/rag_retriever.py`)**: Splits multi-page reports by `[Page N]` markers, preserves table rows and Page 1 patient metadata, expands queries using `biomarkers.json` aliases, and selects the top-scoring chunks within the active model's context budget (Gemini → Local Qwen2.5-3B → OpenRouter), alongside verified dashboard metrics.
- **PageIndex Tree RAG (`utils/pageindex_store.py`)**: Indexes the PDF asynchronously into a hierarchical tree via the `pageindex` SDK. Automatically used first for long (`>10,000` chars) or scanned/failed-OCR reports (or all reports when `RAG_PRIMARY_MODE=pageindex`), and as a Level 2 fallback.
- **General Medical Knowledge Fallback (Level 3)**: Defaults to general medical AI knowledge with strict safety rules ("Consult a doctor") if no report context is available.

### B. Intelligent API Circuit Breaker
Since Medilo coordinates multiple Generative AI models (Gemini Flash, Llama 3 on OpenRouter), it implements a custom Circuit Breaker pattern. If an AI endpoint times out or fails 3 consecutive times, it is temporarily locked out (Cooldown: 5 minutes). Traffic is flawlessly routed to the next available OpenRouter/Gemini backup model seamlessly.

### C. Persistent Session Caching & Rate Limiting
To prevent abuse and minimize API costs (specifically Murf and LLMs):
- **Database Caching**: Every Q&A interaction's hash and TTS output URL is stored in SQLite. If a patient asks the same question or triggers the same summary, Medilo immediately returns the cached output.
- **Rate Limiting**: An in-memory queue restricts requests to protect the API perimeters (Max 10 questions per report/minute).
- **TTS Length Checks**: Extremely short TTS outputs bypass Murf AI logic and fallback to Browser-level Voice APIs to save audio generation credits.

### D. Medical Biomarker Normalization
Medilo uses a local `biomarkers.json` file as a deterministic Knowledge Base. Clinical variations of medical acronyms (e.g., "LDL", "Low-Density Lipoprotein", "Bad Cholesterol") are instantly mapped to a canonical key format, ensuring exact labeling and matching across the frontend UI.

### E. Background AI Handlers & Polling
To navigate HTTP timeouts common to AI applications, file ingestion runs on Python background daemon threads. The frontend `analyzing` screen uses HTTP Long Polling to query the backend route (`/status/<report_id>`) until processing dictates a `<Ready>` state map.

---

## Summary
By combining resilient LLM failovers, cognitive document indexing (PageIndex), human-like vocal rendering (Murf AI), and senior-specific constraints, Medilo guarantees an informative, empathetic, and reliable clinical understanding experience for elderly patients.
