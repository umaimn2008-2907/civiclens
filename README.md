# CIVICLENS — Smart Civic Issue Reporting, Intelligence and Resolution Platform

**Core Product Philosophy:** `REPORT → VERIFY → PRIORITISE → ASSIGN → RESOLVE → REVIEW`

## Design & Cloud Connectors Used
- **Logo (Canva):** Grey & road-themed CIVICLENS road-aperture logo created in Canva (`frontend/public/civiclens-logo.png`).
- **UI/UX Design System (Figma):** 3-page design system & portal screens (`01 · Design System & Brand`, `02 · Citizen Portal`, `03 · Inspector & Admin Portal`).
- **Database & Auth Schema (Supabase):** Cloud PostgreSQL + PostGIS project (`civiclens`, ref `gmqmqiguhsiokmhtfkzk`) with all 13+ core tables, spatial GIST indexes, foreign key indexes, and Row-Level Security policies deployed.

## Project Structure
- `backend/`: Python FastAPI API, OpenCV + Pillow EXIF/pHash evidence engine, Gemini 4 Hydrogen AI analyzer (`google-genai`) with offline CV/NLP fallback, PostGIS-compatible 50m duplicate grouping, weighted priority engine (`P = 0.40S + 0.35R + 0.25D`), SLA monitor, and isolated Demo Sandbox.
- `frontend/`: React + TypeScript + Vite + Tailwind CSS + Leaflet/OpenStreetMap responsive Citizen & Inspector portals in English, Tamil, and Hindi.

## Running Locally

### 1. Backend (FastAPI on port 8000)
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend (Vite on port 5173)
```powershell
cd frontend
npm run dev
```

### 3. Automated End-to-End Verification
```powershell
cd backend
.\.venv\Scripts\python.exe tests_e2e.py
```

## Pre-Seeded Test Accounts
- **Citizen Demo Sandbox:** Click **Try Demo Mode** on the login page (isolated `is_demo = true` records).
- **Citizen Account:** `+919840012345` / `Citizen@123` (or register a new citizen account).
- **Inspector Account:** Badge `INSP-101` (or `+919000000002`) / `Inspector@123`.
- **Administrator Account:** `+919000000001` / `Admin@123`.

## Documented Fallbacks & External Dependencies
- **AI Engine (`GEMINI_API_KEY`):** Uses `gemini-4-hydrogen` via `google-genai` when `GEMINI_API_KEY` is set in `backend/.env`. When omitted, uses a deterministic OpenCV + multilingual (EN/TA/HI) NLP fallback and tags responses with `"ai_provider": "local-cv-nlp-fallback"`.
- **Live Camera Capture:** Enforces `navigator.mediaDevices.getUserMedia` with no gallery `<input type="file">`. If a desktop/headless browser lacks hardware camera access or denies permission, provides an explicit timestamped viewport capture fallback for testing.
- **Database Runtime:** Cloud Supabase schema is deployed on `gmqmqiguhsiokmhtfkzk`; local backend runs persistently out-of-the-box on SQLite (`backend/civiclens.db`) when `DATABASE_URL` is not configured in `backend/.env`.
