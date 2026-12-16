<div align="center">

![Medilo Banner](assets/medilo-banner.svg)

<h3>🩺 Turn confusing medical lab PDFs into calm, plain-language health stories — with natural voice guidance in English &amp; Hindi.</h3>

<p>
  <a href="https://medilo-d4ez.onrender.com/" target="_blank" rel="noopener noreferrer">
    <img src="https://img.shields.io/badge/Live_Demo-medilo--d4ez.onrender.com-1F2DE6?style=for-the-badge&logo=render&logoColor=white" alt="Live Demo on Render" />
  </a>
</p>

<p>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black" alt="React 19" />
  <img src="https://img.shields.io/badge/TypeScript-7.x-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Tailwind_CSS-v4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white" alt="Tailwind CSS v4" />
  <img src="https://img.shields.io/badge/Three.js-3D_Core-000000?style=for-the-badge&logo=threedotjs&logoColor=white" alt="Three.js" />
</p>

<p>
  <img src="https://img.shields.io/badge/Voice-Murf_AI_(EN_%2F_HI)-7C3AED?style=flat-square&logo=audioboom&logoColor=white" alt="Murf AI" />
  <img src="https://img.shields.io/badge/Cloud_AI-Gemini_%2B_PageIndex_RAG-4285F4?style=flat-square&logo=googlegemini&logoColor=white" alt="Gemini + PageIndex" />
  <img src="https://img.shields.io/badge/Offline_Fallback-Qwen2.5--3B_GGUF-10B981?style=flat-square&logo=llama&logoColor=white" alt="Local Qwen2.5-3B" />
  <img src="https://img.shields.io/badge/Storage-SQLite_Cache-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/Accessibility-Senior--Friendly-F59E0B?style=flat-square" alt="Senior Friendly" />
</p>

<p>
  <a href="https://medilo-d4ez.onrender.com/" target="_blank" rel="noopener noreferrer"><strong>🚀 Live App</strong></a> •
  <a href="#-what-is-medilo-in-plain-english">What is Medilo?</a> •
  <a href="#-key-features">Features</a> •
  <a href="#-how-it-works-diagrams">Diagrams</a> •
  <a href="#-tech-stack">Tech Stack</a> •
  <a href="#-quick-start">Quick Start</a> •
  <a href="#-api-reference">API Reference</a>
</p>

</div>

---

## 💡 What is Medilo? (In Plain English)

Reading a medical lab report can feel like trying to read another language—full of acronyms like *LDL*, *HbA1c*, or *SGOT*, dense tables, and scary numbers. For **senior citizens and their families**, that confusion often causes unnecessary stress.

**Medilo** is a senior-friendly **Clinical Intelligence Observatory** that acts like a patient, knowledgeable companion:

| ❌ Before (Raw Lab PDF) | ✅ After (With Medilo) |
|---|---|
| Tiny text, medical jargon, and scattered tables | **Large, high-contrast cards** (≥18px text) in plain English or Hindi |
| Hard to know what needs urgent attention | **Color-coded alerts** (urgent items stand out in warm amber) |
| Static paper you can't ask questions to | **🎙️ Voice narration** + **"Talk to Report"** Q&A via text or mic |
| Breaks if one cloud AI service goes down | **🛡️ Hybrid AI failover** (Cloud RAG → Gemini → Local Offline AI → OpenRouter) |

---

## ✨ Key Features

- **🎨 Obsidian Clinical Observatory UI (`frontend/`)**
  - **Interactive 3D Bioluminescent Core**: Built with Three.js (`@react-three/fiber` + `@react-three/drei`) and Framer Motion. The 3D core responds to your cursor, animates through the 5-stage analysis pipeline, pulses in sync with Murf AI speech, and shifts to **amber** when urgent biomarkers are found.
  - **Senior-First Accessibility**: High-contrast dark theme, ≥18px body text, ≥48px touch/click targets, clear keyboard focus rings, and `prefers-reduced-motion` support.
  - **Interactive Biomarker Cards**: Click any health metric card to hear a calm, plain-language **Murf AI** voice explanation of that exact number.
  - **💬 Talk to Report (Q&A Co-Pilot)**: Ask follow-up questions by typing or speaking into your microphone (Web Speech API) and get grounded answers read aloud automatically.
  - **🖨️ Share Card Modal**: Print or save a clean, one-page health snapshot to share with family members or your doctor.

- **🧠 Hybrid AI & 3-Layer RAG Pipeline**
  - **PageIndex Cloud RAG**: Turns your PDF into a structured reasoning tree so answers stay grounded in *your* actual report.
  - **Automatic Failover Chain**: Uses **Google Gemini** when available, and seamlessly falls back to a local **`qwen2.5-3b-instruct-q4_k_m.gguf`** model (via `llama-cpp-python`) if `GEMINI_API_KEY` is missing or rate-limited—with **OpenRouter** as an extra cloud backup.
  - **Biomarker Normalization (`knowledge_base/biomarkers.json`)**: Maps different lab spellings (e.g., *"Low-Density Lipoprotein"*, *"Bad Cholesterol"*, *"LDL"*) to one clean name.

- **🎙️ Natural Voice Synthesis (English & Hindi)**
  - Powered by **Murf AI** using natural regional voices (`en-IN-rohan` for English, `hi-IN-rahul` for Hindi).
  - Generated audio URLs are cached in SQLite (`.session_store.db`) so replaying costs zero extra credits, with automatic browser `window.speechSynthesis` fallback for short snippets or offline use.

- **🛡️ Built-in Rate Limiting & Circuit Breakers**
  - Thread-safe sliding-window RPM/RPD caps (`utils/rate_limiter.py`) protect all API keys (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `MURF_API_KEY`, `PAGEINDEX_API_KEY`) alongside endpoint throttling on `/upload`, `/generate-voice`, and `/ask-followup`.

---

## 🗺️ How It Works (Diagrams)

### 1. User Journey (From PDF to Voice & Answers)

```mermaid
flowchart LR
    A["📄 Upload Lab PDF<br/>(English or Hindi)"] --> B["🔍 Extract & Index<br/>(PyMuPDF + PageIndex)"]
    B --> C["🧠 Simplify & Structure<br/>(Summary + Biomarkers + Alerts)"]
    C --> D["🎙️ Generate Voice<br/>(Murf AI EN / HI)"]
    D --> E["📊 Observatory Dashboard<br/>(3D Core + Clickable Cards)"]
    E --> F["💬 Talk to Report<br/>(Text or Mic Q&A)"]

    style A fill:#0F172A,stroke:#38BDF8,color:#F8FAFC
    style B fill:#0F172A,stroke:#22D3EE,color:#F8FAFC
    style C fill:#0F172A,stroke:#10B981,color:#F8FAFC
    style D fill:#0F172A,stroke:#A855F7,color:#F8FAFC
    style E fill:#0F172A,stroke:#22D3EE,color:#F8FAFC
    style F fill:#0F172A,stroke:#F59E0B,color:#F8FAFC
```

### 2. System Architecture & Hybrid AI Failover

```mermaid
flowchart TD
    subgraph UI["🖥️ Frontend — React 19 + Three.js (:5185)"]
        Upload["UploadView"]
        Analyzing["AnalyzingView (5-Stage Live Status)"]
        Report["ReportView (3D Core + Bento Cards + Q&A)"]
        Audio["useMurfAudio (Web Audio + Speech Fallback)"]
    end

    subgraph API["⚡ Backend — FastAPI (:5055)"]
        Routes["REST Endpoints + BackgroundTasks"]
        Limiter["Rate Limiter & Circuit Breaker"]
        KB["Biomarker KB (biomarkers.json)"]
        DB[("SQLite Cache (.session_store.db)")]
    end

    subgraph AI["🧠 Hybrid AI & Voice Providers"]
        PI["1️⃣ PageIndex Cloud RAG"]
        Gem["2️⃣ Google Gemini"]
        Local["3️⃣ Local Qwen2.5-3B (GGUF)"]
        OR["4️⃣ OpenRouter Backup"]
        Murf["🎙️ Murf AI TTS"]
    end

    UI <-->|"JSON over /api/*"| Routes
    Routes --> Limiter
    Routes <--> DB
    Routes --> KB
    Limiter --> PI
    PI -.->|"Fallback"| Gem
    Gem -.->|"Offline / Rate-Limited"| Local
    Local -.->|"Backup"| OR
    Limiter --> Murf
```

### 3. Request Lifecycle (Why the UI Never Freezes)

```mermaid
sequenceDiagram
    actor User
    participant FE as React Frontend
    participant BE as FastAPI Backend
    participant AI as PageIndex / Gemini / Local LLM
    participant TTS as Murf AI

    User->>FE: Drop PDF & choose English/Hindi
    FE->>BE: POST /upload
    BE-->>FE: 200 OK { reportId } (starts BackgroundTask)

    loop Poll every ~1-2s
        FE->>BE: GET /status/{reportId}
        BE-->>FE: { stage, ready: false }
    end

    BE->>AI: Extract text, index tree & build JSON summary
    AI-->>BE: Structured metrics + plain-language narrative
    BE->>TTS: Synthesize summary MP3
    TTS-->>BE: Audio URL (cached in SQLite)

    FE->>BE: GET /status/{reportId}
    BE-->>FE: { ready: true }
    FE->>BE: GET /report/{reportId}
    BE-->>FE: Full report JSON + Audio URL
    FE-->>User: Show 3D Observatory & play voice summary

    User->>FE: Ask a follow-up question (text or mic)
    FE->>BE: POST /ask-followup
    BE->>AI: Chunked RAG (Gemini -> Local Qwen -> OpenRouter) <-> PageIndex Cloud
    BE->>TTS: Synthesize answer voice
    BE-->>FE: Grounded answer + audio URL
```

---

## 🛠️ Tech Stack

| Layer | Technology | Role in Medilo |
|---|---|---|
| **Frontend** | ![React](https://img.shields.io/badge/React_19-20232A?style=flat-square&logo=react&logoColor=61DAFB) ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white) ![Vite](https://img.shields.io/badge/Vite-646CFF?style=flat-square&logo=vite&logoColor=white) | Fast, type-safe Single Page App |
| **3D & Motion** | ![Three.js](https://img.shields.io/badge/Three.js-000000?style=flat-square&logo=threedotjs&logoColor=white) ![Tailwind](https://img.shields.io/badge/Tailwind_v4-06B6D4?style=flat-square&logo=tailwindcss&logoColor=white) | 3D bioluminescent core, GSAP/Framer Motion, senior-friendly styling |
| **Backend API** | ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white) ![Uvicorn](https://img.shields.io/badge/Uvicorn-499848?style=flat-square) | Async API server, background PDF pipeline, CORS |
| **PDF Parsing** | ![PyMuPDF](https://img.shields.io/badge/PyMuPDF-fitz-blue?style=flat-square) | High-speed clinical PDF text extraction |
| **AI & RAG** | ![Gemini](https://img.shields.io/badge/Google_Gemini-4285F4?style=flat-square&logo=googlegemini&logoColor=white) ![Local LLM](https://img.shields.io/badge/Qwen2.5--3B-GGUF-10B981?style=flat-square) | PageIndex Tree RAG + Gemini + Local `llama-cpp-python` + OpenRouter |
| **Voice** | ![Murf AI](https://img.shields.io/badge/Murf_AI-TTS-7C3AED?style=flat-square) | Natural Indian English (`en-IN-rohan`) & Hindi (`hi-IN-rahul`) speech |
| **Database** | ![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white) | Session persistence, Q&A cache, and TTS audio URL cache |

---

## 📁 Project Structure

```text
Medilo/
├── app.py                          # FastAPI API + unified static frontend server (:5055)
├── config.py                       # Environment variables, paths & rate-limit defaults
├── setup.ps1 / setup.sh            # Fast one-command setup scripts (Windows / macOS / Linux)
├── start_medilo.bat / start.sh     # One-click unified launchers (Windows / macOS / Linux)
├── requirements.txt                # Python dependencies (incl. RapidOCR & pydicom)
├── Procfile                        # Production Uvicorn command
├── .env.example                    # Template for API keys, models & rate limits
├── qwen2.5-3b-instruct-q4_k_m.gguf # Local hybrid GGUF model (optional offline fallback)
├── assets/
│   └── medilo-banner.svg           # Project banner & logo
├── knowledge_base/
│   └── biomarkers.json             # Canonical clinical biomarker reference dictionary
├── sample_test_reports/            # Ready-to-test digital PDF, scanned PDF, X-ray PNG & DICOM
├── utils/
│   ├── ai_helper.py                # Gemini (httpx), local Qwen2.5-3B, OpenRouter & guardrails
│   ├── auth_helper.py              # Local PBKDF2-HMAC-SHA256 auth & bearer tokens
│   ├── imaging_helper.py           # DICOM (.dcm) conversion & non-diagnostic imaging analysis
│   ├── murf_helper.py              # Murf AI GEN3 TTS synthesis + SQLite audio caching
│   ├── pageindex_store.py          # PageIndex Cloud client wrapper & weighted KB lookup
│   ├── pdf_reader.py               # Layout-aware PyMuPDF + Gemini Vision + RapidOCR fallback
│   ├── rag_retriever.py            # Page- & table-aware chunked retriever + source citations
│   ├── rate_limiter.py             # Thread-safe RPM/RPD API key rate limiter
│   └── session_store.py            # SQLite user storage, history sheet & response cache
├── tests/                          # Pytest verification suite (35 tests)
└── frontend/
    ├── package.json
    ├── dist/                       # Pre-built React bundle (served directly by FastAPI on :5055)
    ├── vite.config.ts              # Dev server on :5185 (proxies /api/* to FastAPI on :5055)
    └── src/
        ├── api/medilo.ts           # Typed FastAPI client + auth token headers
        ├── components/             # BioAcousticStage (3D), HistorySheet, ImagingScanPanel, ShareCardModal, TiltMetricCard
        ├── hooks/                  # useMurfAudio (Murf GEN3 + speechSynthesis fallback)
        ├── i18n/                   # Bilingual EN / HI UI translations
        └── views/                  # AuthView, UploadView, AnalyzingView, ReportView
```

---

## 🚀 Quick Start (Install & Run on Any Device)

### Prerequisites

- **Python 3.10+** (tested on Python 3.13)
- **Node.js 18+** & **npm** *(only needed if `frontend/dist` is not pre-built or you want Vite dev mode)*
- **Optional API Keys** (in `.env` — copied automatically from `.env.example` during setup):
  - `GEMINI_API_KEY` — fast cloud analysis & Vision OCR *(falls back to local `qwen2.5-3b-instruct-q4_k_m.gguf` + RapidOCR if omitted)*
  - `MURF_API_KEY` — natural Murf `GEN3` Indian voices (`en-IN-rohan` / `hi-IN-rahul`) *(falls back to browser speech if omitted)*
  - `PAGEINDEX_API_KEY` — PageIndex Tree RAG for long PDFs
  - `OPENROUTER_API_KEY` — secondary cloud fallback

---

### Option 1: Fast One-Command Setup & Launch (Recommended)

#### Windows (PowerShell / CMD)
```powershell
.\setup.ps1
.\start_medilo.bat
```
*(Or simply double-click **`start_medilo.bat`** — it runs `setup.ps1` automatically on first launch and opens `http://127.0.0.1:5055`.)*

#### macOS / Linux
```bash
chmod +x setup.sh start.sh
./setup.sh
./start.sh
```
Open **`http://127.0.0.1:5055`** in your browser. FastAPI serves both the built React 3D UI and `/api/*` from one server.

---

### Option 2: Manual Installation

1. **Create a virtual environment & install Python dependencies:**
   ```powershell
   # Windows
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
   ```bash
   # macOS / Linux
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```
   > **💡 Tip:** If [`uv`](https://docs.astral.sh/uv/) is installed, `setup.ps1` / `setup.sh` uses `uv` automatically for ~10x faster installs.

2. **Configure `.env`:**
   ```powershell
   copy .env.example .env   # (macOS/Linux: cp .env.example .env)
   ```
   Add your `GEMINI_API_KEY` and `MURF_API_KEY` to `.env` (leave optional keys as-is).

3. **Build the frontend (only if `frontend/dist/index.html` is missing):**
   ```powershell
   cd frontend
   npm install
   npm run build
   cd ..
   ```

4. **Start the unified server:**
   ```powershell
   .venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5055
   ```
   Then open **`http://127.0.0.1:5055`**.

---

### Option 3: Developer Mode (Hot Reload)

Run **`.\start_medilo.bat --dev`** (Windows) or start both servers manually:
- **Backend:** `.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 5055 --reload`
- **Frontend:** `cd frontend && npm run dev` → opens **`http://localhost:5185`**

### Testing & Sample Reports
- **Run full verification suite (35 tests):**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest tests/ -v
  ```
- **Try sample files:** Drag any file from `sample_test_reports/` (digital lab PDF, scanned lab PDF, radiology report PDF, chest X-ray PNG, or `.dcm` DICOM scan) into the upload box.

---

## 📡 API Reference

| Method | Endpoint | What It Does |
|---|---|---|
| `GET` | `/` | Serves `frontend/dist/index.html` for browsers, or JSON health status for API clients |
| `GET` | `/health` | Health check (`{"status": "ok", "service": "Medilo API"}`) |
| `POST` | `/auth/register` | Create a local user account (`PBKDF2-HMAC-SHA256`) and issue bearer token |
| `POST` | `/auth/login` | Sign in to a local user account |
| `POST` | `/auth/logout` | Revoke active bearer token |
| `GET` | `/auth/me` | Return current authenticated user |
| `GET` | `/history` | List reports saved exclusively in the signed-in user's history sheet |
| `POST` | `/upload` | Upload a PDF, PNG, JPG, WEBP, or DICOM (`.dcm`) file and start analysis |
| `GET` | `/status/{report_id}` | Poll background processing stage & readiness |
| `GET` | `/report/{report_id}` | Fetch structured report/imaging JSON, cards, and audio URL |
| `POST` | `/demo-report` | Seed a verified multi-page sample report for instant exploration |
| `POST` | `/translate-report` | Translate an analyzed report or imaging findings between `EN` and `HI` |
| `POST` | `/ask-followup` | Ask a follow-up question with grounded RAG + source `[Page N]` citations |
| `POST` | `/generate-voice` | Synthesize speech via Murf `GEN3` (`en-IN-rohan` / `hi-IN-rahul`) |
| `DELETE` | `/report/{report_id}` | Permanently delete a report session, cache entries, and uploaded file |
| `POST` | `/check-rate-limit` | Check per-report (10/min) and global (30/min) Q&A rate-limit budget |
| `GET` | `/api-usage-stats` | Inspect API call counts, cache hits, and provider RPM/RPD status |
| `POST` | `/api-reset-usage` | Reset usage counters, circuit breakers, and rate limits |

---

## ⚕️ Medical Safety & Disclaimer

Medilo is designed to **help patients and families understand** lab reports in plain, compassionate language. It is **not** a substitute for professional medical advice, diagnosis, or treatment. Always consult a qualified physician regarding any medical condition or urgent lab findings.
