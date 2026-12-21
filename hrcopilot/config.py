from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv(path: Path) -> None:
    """Read KEY=value lines from the project's .env (git-ignored) without overriding the real environment.

    Keeping ANTHROPIC_API_KEY here, not in the Windows user environment, means only this project uses it.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:  # an empty "ANTHROPIC_API_KEY=" would otherwise hide an `ant auth login` profile
            os.environ.setdefault(key.strip(), value)


_load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://hrcopilot:hrcopilot@localhost:5433/hrcopilot")
# Must match the vector(...) size in db/schema.sql.
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
EMBEDDING_DIM = 384
# Downloaded model files live in the project, not in %TEMP% (which Windows may clean).
MODEL_CACHE = ROOT / ".cache" / "models"
RERANKER_MODEL = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3-int8")
ANSWER_MODEL = os.getenv("ANSWER_MODEL", "claude-opus-5-5")
ANSWER_EFFORT = os.getenv("ANSWER_EFFORT", "medium")
