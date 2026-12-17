from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware

from app.config import DATABASE_URL, GEMINI_API_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL
from app.database import init_db, read_media_bytes
from app.routers import admin, auth, complaints, inspector

app = FastAPI(
    title="CIVICLENS Civic Intelligence API",
    version="1.0.0",
    description="Smart Civic Issue Reporting, Intelligence and Resolution Platform",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(complaints.router)
app.include_router(inspector.router)
app.include_router(admin.router)


@app.on_event("startup")
def on_startup():
    init_db()


# Ensure serverless cold starts (e.g. Vercel Functions) always initialize DB & uploads
init_db()


@app.get("/api/uploads/{filename}")
@app.get("/uploads/{filename}")
def serve_evidence_media(filename: str):
    media = read_media_bytes(filename)
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    content, media_type = media
    return Response(
        content=content,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "civiclens-api",
        "supabase_url": SUPABASE_URL,
        "db_backend": "supabase-postgres" if DATABASE_URL else "sqlite-local",
        "storage_backend": "supabase-storage" if SUPABASE_SERVICE_ROLE_KEY else "local-disk",
        "ai_mode": "gemini-4-hydrogen" if GEMINI_API_KEY else "local-cv-nlp-fallback",
    }
