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
# The cricket tables (cricket/) stay on the laptop, also when lists are built into the live database.
CRICKET_DATABASE_URL = os.environ.get("CRICKET_DATABASE_URL", "postgresql://localhost:5432/musillion")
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

# Points by an answer's POSITION among the question's answers, most famous first. Only the handful
# everyone thinks of is Mamooli, however long the list; past that, tiers widen by share of the list.
# The frontend shows tier names and colours by these point values (web/config/tiers.ts).
MAMOOLI_TOP = 5  # positions 1-5: Mamooli (10)
TIERS = [(0.15, 30), (0.40, 60), (0.75, 85)]  # up to this share of the list -> points; beyond: 100
MAMOOLI_POINTS, RAREST_POINTS = 10, 100

MAX_ANSWER_LENGTH = 120
