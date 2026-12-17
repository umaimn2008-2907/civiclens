import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

IS_VERCEL = bool(os.getenv("VERCEL"))
_DEFAULT_DATA_DIR = Path("/tmp/civiclens_data") if IS_VERCEL else BASE_DIR

DB_PATH = Path(os.getenv("CIVICLENS_DB_PATH", str(_DEFAULT_DATA_DIR / "civiclens.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = Path(os.getenv("CIVICLENS_UPLOAD_DIR", str(_DEFAULT_DATA_DIR / "uploads")))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

JWT_SECRET = os.getenv("JWT_SECRET", "civiclens-local-dev-secret-change-in-prod")
JWT_ALGORITHM = "HS256"
JWT_EXP_HOURS = 24

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://gmqmqiguhsiokmhtfkzk.supabase.co")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
