# ScholarTrace

ScholarTrace is a full-stack research paper integrity, ESL-safe AI style-drift, and universal citation auditing application built with **FastAPI** and **Next.js (App Router)**.

## Core Capabilities

- **Document-Element Segmentation & Safe-Masking:** Separates body prose from headings, tables, figures/architecture diagrams, equations, and references—excluding non-prose elements and properly quoted spans from plagiarism and AI penalties.
- **Turnitin-Style Word-Ratio Originality:** Computes originality strictly over unmasked body prose (`100 - unique_flagged_words / total_prose_words`), supports multi-source scholarly/encyclopedia matching with local SQLite caching, and provides 1-click self-match exclusion.
- **ESL-Safe AI Style-Drift Detection:** Combines token perplexity, sentence-length burstiness, and neural classification with intra-paper drift analysis and multi-section consistency dampening to reduce false positives on non-native English authors.
- **Universal Citation & Style Auditing:** Auto-detects referencing style (**APA 7th** / **IEEE**), verifies DOIs and DOI-less references across scholarly indexes and official venues, handles legal cases, standards, and software/datasets without false ghost flags, and flags orphan citations and unused references.

## Tech Stack

- **Backend:** Python 3.11, FastAPI, Pydantic v2, PyMuPDF, RapidOCR, SentenceTransformers (`BAAI/bge-base-en-v1.5`), Transformers (`gpt2`, `Hello-SimpleAI/chatgpt-detector-roberta`), SQLite
- **Frontend:** Next.js 15 (App Router), TypeScript, Tailwind CSS, Chart.js

## Local Setup (Windows PowerShell)

### 1. Backend (`backend/`)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
```
Optionally edit `backend/.env` to add `GEMINI_API_KEY` or `GROQ_API_KEY` for semantic edge-case citation adjudication (if left blank, the deterministic pipeline runs without it).

Start the FastAPI server:
```powershell
.\.venv\Scripts\uvicorn.exe main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend (`frontend/`)
```powershell
cd frontend
npm install
npm run dev -- -p 3000
```

Open `http://localhost:3000` in your browser.
