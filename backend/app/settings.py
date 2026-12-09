"""Everything configurable, in one place. Secrets and URLs come from the environment (.env)."""
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# A minimal .env reader: KEY=value lines, no quoting rules. Real environment variables win.
_env = ROOT / ".env"
if _env.exists():
    for line in _env.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://localhost:5432/musillion")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")  # empty: the admin API refuses every request


@dataclass(frozen=True)
class Edition:
    """One daily game: its own days, day boundary and size. Adding India = one more entry."""
    id: str
    timezone: str
    questions_per_day: int = 7
    seconds_per_question: int = 25


EDITIONS = {"pk": Edition("pk", "Asia/Karachi")}
DEFAULT_EDITION = "pk"

GRACE_SECONDS = 3  # allowed past the limit for network lag before an answer counts as late

# Points by fame: rank = share of the question's answers more famous than this one (0 = the most famous).
# The frontend shows tier names and colours by these point values (web/config/tiers.ts).
TIERS = [(0.3, 10), (0.6, 30), (0.8, 60), (0.95, 85), (1.0, 100)]
NO_ARTICLE_POINTS = 100  # an answer without a Wikipedia article is as rare as it gets

MAX_ANSWER_LENGTH = 120
