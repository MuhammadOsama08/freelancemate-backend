import os
from pathlib import Path


def _load_env_file() -> None:
    env = Path(__file__).parent / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env_file()

# ---- LLM providers (all spoken through the OpenAI-compatible chat/completions API) ----
# Order matters: the first configured provider is tried first, the next one is the automatic fallback.
LLM_PROVIDERS = [p.strip().lower() for p in os.getenv("LLM_PROVIDERS", "gemini,groq,openai").split(",") if p.strip()]

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Generic OpenAI-compatible slot (OpenAI, OpenRouter, Together, local Ollama ...). Kept for backward compatibility.
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

# Lower "thinking" effort keeps replies fast and cheap on reasoning models (Gemini 3, gpt-oss). low|medium|high|none
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "low").strip().lower()
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))

DB_PATH = os.getenv("DB_PATH", str(Path(__file__).parent / "freelancemate.db"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
MIN_JOB_CHARS = 40
MAX_JOB_CHARS = 20000

# CV upload limits
MAX_CV_BYTES = int(os.getenv("MAX_CV_BYTES", str(5 * 1024 * 1024)))
MAX_CV_CHARS = 30000
