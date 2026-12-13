"""Start the backend for the end-to-end tests on a fresh database."""

import os
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).parent.parent
DB = Path(__file__).parent / "test.db"

DB.unlink(missing_ok=True)
os.environ["UNDERCOVER_DB"] = str(DB)
os.environ["UNDERCOVER_AGENT"] = "http://127.0.0.1:8003"
os.environ["UNDERCOVER_COPILOT"] = "http://127.0.0.1:8007"
os.environ["VITE_SUPABASE_URL"] = "http://127.0.0.1:8004"
os.environ["JUDGE_URL"] = "http://127.0.0.1:8005"
os.environ["OPENROUTER_API_KEY"] = "e2e-judge"
os.environ.pop("MODEL_NAME", None)
os.environ.pop("DATABASE_URL", None)
os.environ.pop("UNDERCOVER_AGENT_RUNTIME", None)
os.environ.pop("UNDERCOVER_COPILOT_RUNTIME", None)
sys.path.insert(0, str(ROOT))
uvicorn.run("backend.main:app", port=8100)
